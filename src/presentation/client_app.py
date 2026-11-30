"""Client Windows NoiseMonitoring : micro -> API Render.

Point d'entrée de l'exécutable (voir scripts/noise_client.py). Il n'utilise QUE le dépôt HTTP :
aucun identifiant Astra DB, aucun Secure Connect Bundle et aucun driver Cassandra dans le client.
"""
from __future__ import annotations

import argparse
import re
import sys
import threading
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from src.application.services.noise_collection_service import NoiseCollectionService
from src.application.use_cases.collect_noise import CollectNoise
from src.application.services.voice_note_service import VoiceNoteService
from src.capture.audio_hub import AudioHub
from src.capture.audio_processor import InvalidAudioError, analyze
from src.capture.transcriber import VoiceUnavailable, VoskTranscriber, default_model_dir, ensure_model
from src.capture.microphone import MicrophoneError, capture_window, device_default_rate, list_input_devices
from src.domain.entities.noise_measurement import NoiseMeasurement
from src.infrastructure.client_config import (
    ClientConfig, default_config_path, load_config, normalize_api_url, save_config, with_env_overrides)
from src.infrastructure.configuration.sensor_identity import build_local_sensor_info, machine_id
from src.infrastructure.http_noise_repository import (
    ApiAuthError, ApiHttpError, ApiUnreachableError, HttpNoiseRepository)
from src.infrastructure.http_voice_note_repository import HttpVoiceNoteRepository

CLIENT_VERSION = "1.1.0"
MIN_USEFUL_DBFS = -90.0  # en dessous : micro muet ou mauvais périphérique
PROBE_TIMEOUT_S = 6.0  # un micro qui ne répond pas dans ce délai est écarté (pilote bloqué)
SKIP_MARKERS = ("hands-free", "bthhfenum")  # casques Bluetooth mains libres : peuvent bloquer ou dégrader le casque
NON_INTERACTIVE_FLAGS = ("--version", "--selftest", "--list-devices", "--no-pause")


# ---- accès au matériel et au réseau (remplaçables dans les tests) -------------
@dataclass
class Services:
    list_devices: Callable[[], list[tuple[int, str]]]
    capture: Callable[[int | None, int, int], np.ndarray]  # (device, sample_rate_hz, window_ms)
    default_rate: Callable[[int | None], int]
    make_repository: Callable[[str, str], HttpNoiseRepository]
    make_audio_hub: Callable[[int | None, int], AudioHub] | None = None
    make_transcriber: Callable[[Callable[[str], None]], object] | None = None
    make_voice_repository: Callable[[str, str], HttpVoiceNoteRepository] | None = None

    @classmethod
    def real(cls) -> Services:
        return cls(
            list_devices=lambda: [parse_device_line(line) for line in list_input_devices()],
            capture=lambda device, rate, ms: capture_window(rate, ms, device),
            default_rate=device_default_rate,
            make_repository=lambda url, key: HttpNoiseRepository(url, key),
            make_audio_hub=lambda device, rate: AudioHub(device, rate),
            make_transcriber=lambda say: VoskTranscriber(ensure_model(default_model_dir(), say)),
            make_voice_repository=lambda url, key: HttpVoiceNoteRepository(url, key),
        )


@dataclass(frozen=True)
class Probe:
    index: int
    name: str
    level_dbfs: float | None
    error: str | None = None


def parse_device_line(line: str) -> tuple[int, str]:
    index, _, name = line.partition(":")
    return int(index), name.strip()


# ---- choix du micro --------------------------------------------------------
def _call_with_timeout(fn: Callable[[], object], timeout_s: float) -> object:
    """Exécute fn dans un thread ; si le pilote ne répond pas à temps, on abandonne ce micro."""
    box: dict[str, object] = {}

    def target() -> None:
        try:
            box["value"] = fn()
        except BaseException as exc:  # relancée dans le thread appelant
            box["error"] = exc

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(timeout_s)
    if worker.is_alive():
        raise MicrophoneError("ne répond pas")
    if "error" in box:
        raise box["error"]  # type: ignore[misc]
    return box["value"]


def is_skipped(name: str) -> bool:
    lowered = name.lower()
    return any(marker in lowered for marker in SKIP_MARKERS)


def probe_devices(
    devices: Sequence[tuple[int, str]],
    capture: Callable[[int | None, int, int], np.ndarray],
    rate_of: Callable[[int | None], int],
    window_ms: int = 1000,
    timeout_s: float = PROBE_TIMEOUT_S,
) -> list[Probe]:
    probes: list[Probe] = []
    for index, name in devices:
        if is_skipped(name):
            probes.append(Probe(index, name, None, "ignoré (Bluetooth mains libres)"))
            continue
        try:
            samples = _call_with_timeout(lambda i=index: capture(i, rate_of(i), window_ms), timeout_s)
            probes.append(Probe(index, name, analyze(samples).noise_level))
        except (MicrophoneError, InvalidAudioError, ValueError) as exc:
            probes.append(Probe(index, name, None, (str(exc).splitlines() or [""])[0][:60]))
    return probes


def usable_probes(probes: Sequence[Probe]) -> list[Probe]:
    """Micros qui captent du signal, du plus fort au plus faible, un seul par nom."""
    best: dict[str, Probe] = {}
    for probe in probes:
        if probe.level_dbfs is None or probe.level_dbfs <= MIN_USEFUL_DBFS:
            continue
        current = best.get(probe.name)
        if current is None or probe.level_dbfs > (current.level_dbfs or -1000.0):
            best[probe.name] = probe
    return sorted(best.values(), key=lambda p: p.level_dbfs or -1000.0, reverse=True)


def choose_microphone(
    probes: Sequence[Probe], ask: Callable[[str], str], say: Callable[[str], None]
) -> Probe | None:
    usable = usable_probes(probes)
    if not usable:
        say("Aucun micro ne capte de son (tous silencieux ou inutilisables).")
        say("Vérifiez Paramètres Windows > Confidentialité > Microphone, que votre micro n'est pas coupé,")
        say("et faites du bruit pendant le test. Puis relancez avec --select-mic.")
        say("Casque Bluetooth ? Les micros 'mains libres' sont ignorés : utilisez --mic NOM (voir --list-devices).")
        return None
    say("Micros qui captent du signal :")
    for number, probe in enumerate(usable, 1):
        say(f"  {number}. {probe.name}  ({probe.level_dbfs:.0f} dBFS)")
    answer = ask("Numéro du micro à utiliser [Entrée = 1] : ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(usable):
        return usable[int(answer) - 1]
    return usable[0]


def resolve_device(
    name: str,
    devices: Sequence[tuple[int, str]],
    capture: Callable[[int | None, int, int], np.ndarray],
    rate_of: Callable[[int | None], int],
) -> int | None:
    """Retrouve un micro par son nom (les numéros changent). Si plusieurs variantes portent le même
    nom (MME, DirectSound...), on garde celle qui capte du signal."""
    matches = [(index, label) for index, label in devices if name.lower() in label.lower()]
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0][0]
    usable = usable_probes(probe_devices(matches, capture, rate_of, window_ms=500))
    return usable[0].index if usable else matches[0][0]


# ---- affichage -------------------------------------------------------------
def level_bar(dbfs: float, width: int = 30, floor: float = -90.0) -> str:
    ratio = max(0.0, min(1.0, (dbfs - floor) / -floor))
    filled = round(ratio * width)
    return "#" * filled + "." * (width - filled)


def format_line(measurement: NoiseMeasurement, sent: int) -> str:
    when = measurement.measured_at.astimezone()
    return f"{when:%H:%M:%S}  {measurement.noise_level:6.1f} dBFS  {level_bar(measurement.noise_level)}  envoyé #{sent}"


def friendly_error(exc: Exception) -> str:
    if isinstance(exc, ApiAuthError):
        return "Clé d'accès refusée. Demandez la bonne clé à l'équipe, puis relancez NoiseMonitoring."
    if isinstance(exc, ApiUnreachableError):
        return "Pas de connexion au serveur (Internet coupé ou serveur en veille). Nouvel essai automatique..."
    if isinstance(exc, ApiHttpError):
        return f"Le serveur a répondu par une erreur (HTTP {exc.status_code}). Nouvel essai automatique..."
    if isinstance(exc, InvalidAudioError):
        return "Son illisible sur ce micro (pilote audio). Relancez avec --select-mic pour en choisir un autre."
    return str(exc)


def sensor_id_for(name: str) -> str | None:
    """Identifiant lisible "<nom>-<4 caractères>" ; les 4 caractères viennent du PC (deux "Salle B" restent distincts)."""
    clean = name.strip()
    if clean.lower() in ("", "auto"):
        return None
    ascii_name = unicodedata.normalize("NFKD", clean).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^A-Za-z0-9_-]+", "-", ascii_name).strip("-")[:40] or "pc"
    digest = uuid.uuid5(uuid.NAMESPACE_DNS, f"{slug}-{machine_id()}").hex[:4]
    return f"{slug}-{digest}"


VOICE_CONSENT_AUDIO = (
    "ATTENTION - notes vocales AVEC AUDIO : le micro détecte la parole autour de ce PC, la transcrit en texte\n"
    "sur ce PC, et envoie le texte ET un court enregistrement de la voix (12 s maximum) au serveur de l'équipe.\n"
    "Le texte est conservé 30 jours, l'enregistrement 7 jours. Les personnes présentes peuvent être concernées :\n"
    "prévenez-les avant d'activer."
)
VOICE_CONSENT = (
    "ATTENTION - notes vocales : le micro détecte la parole autour de ce PC, la transcrit en TEXTE sur ce PC,\n"
    "et envoie ce texte (jamais le son) au serveur de l'équipe, où il est conservé 30 jours.\n"
    "Les personnes présentes peuvent être concernées : prévenez-les avant d'activer."
)


def _setup_voice(args, ask, say, services: Services, effective, sensor, device, sample_rate, stop, state):
    """Prépare les notes vocales. Retourne (hub, thread, service) ou None si elles restent désactivées."""
    if not (services.make_audio_hub and services.make_transcriber and services.make_voice_repository):
        say("Notes vocales non disponibles dans cette version.")
        return None
    say(VOICE_CONSENT_AUDIO if args.voice_audio else VOICE_CONSENT)
    if _ask(ask, "Tapez OUI pour activer les notes vocales (Entrée = non) : ").strip().lower() not in ("oui", "o", "yes", "y"):
        say("Notes vocales désactivées : seules les mesures de niveau sont envoyées.")
        return None
    try:
        transcriber = services.make_transcriber(say)
    except VoiceUnavailable as exc:
        say(f"Notes vocales indisponibles : {exc}")
        say("Les mesures de niveau continuent normalement.")
        return None

    def on_note(note) -> None:
        state["voice_error"] = None
        when = note.measured_at.astimezone()
        suffix = "note + audio envoyés" if note.audio_wav else "note envoyée"
        say(f"[voix] {when:%H:%M:%S}  \"{note.text}\"  ({suffix})")

    def on_voice_error(exc: Exception) -> None:
        message = friendly_error(exc)
        if message != state["voice_error"]:
            say(f"  ! note vocale : {message}")
            state["voice_error"] = message
        if isinstance(exc, ApiAuthError):
            state["auth_failed"] = True
            stop.set()

    hub = services.make_audio_hub(device, sample_rate)
    voice_service = VoiceNoteService(
        services.make_voice_repository(effective.api_url, effective.api_key), transcriber, sensor,
        sample_rate, on_note=on_note, on_error=on_voice_error, store_audio=bool(args.voice_audio),
        on_debug=(lambda m: say(f"  [voix-debug] {m}")) if args.voice_debug else None)
    source = hub.subscribe()
    hub.start()
    thread = threading.Thread(target=voice_service.run, args=(source, stop), daemon=True)
    thread.start()
    say("Notes vocales ACTIVES : texte + extrait audio. Ctrl+C pour arrêter." if args.voice_audio
        else "Notes vocales ACTIVES : seul le texte est envoyé. Ctrl+C pour arrêter.")
    return hub, thread, voice_service


# ---- programme -------------------------------------------------------------
def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="NoiseMonitoring", description="Capteur sonore NoiseMonitoring (client).")
    parser.add_argument("--reset", action="store_true", help="oublier la clé, le micro et le nom enregistrés")
    parser.add_argument("--select-mic", action="store_true", help="choisir à nouveau le micro")
    parser.add_argument("--voice-notes", action="store_true",
                        help="transcrire la parole détectée EN TEXTE (local) et l'envoyer (désactivé par défaut)")
    parser.add_argument("--voice-audio", action="store_true",
                        help="avec les notes vocales : envoyer aussi un court extrait AUDIO (12 s max, conservé 7 jours)")
    parser.add_argument("--voice-debug", action="store_true",
                        help="afficher la détection de parole et la transcription (diagnostic)")
    parser.add_argument("--mic", default=None, metavar="NOM", help="utiliser ce micro (partie du nom), sans test")
    parser.add_argument("--list-devices", action="store_true", help="lister les micros et quitter")
    parser.add_argument("--api-url", default=None, help="adresse de l'API (défaut : serveur de l'équipe)")
    parser.add_argument("--sensor-name", default=None, help="nom du capteur (défaut : identifiant automatique)")
    parser.add_argument("--window-ms", type=int, default=1000, help="durée d'une mesure en millisecondes")
    parser.add_argument("--duration", type=float, default=None, help="durée en secondes (défaut : jusqu'à Ctrl+C)")
    parser.add_argument("--max-measurements", type=int, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--no-pause", action="store_true", help="ne pas attendre Entrée à la fin")
    parser.add_argument("--version", action="store_true")
    parser.add_argument("--selftest", action="store_true", help="vérifie que l'exécutable est complet")
    return parser.parse_args(argv)


def selftest(say: Callable[[str], None]) -> int:
    """Vérifie les dépendances embarquées ; ne nécessite ni micro ni Internet."""
    say(f"NoiseMonitoring client {CLIENT_VERSION}")
    say(f"numpy {np.__version__}")
    try:
        import sounddevice as sd
    except OSError as exc:  # bibliothèque PortAudio absente du paquet
        say(f"ECHEC : bibliothèque audio (PortAudio) absente de l'exécutable : {exc}")
        return 2
    except Exception as exc:
        say(f"Avertissement : sounddevice non initialisable sur cette machine ({exc}).")
        return 0
    try:
        import vosk  # noqa: F401  (notes vocales : doit être présent dans l'exécutable)
    except (ImportError, OSError) as exc:
        say(f"ECHEC : moteur de reconnaissance vocale (vosk) absent de l'exécutable : {exc}")
        return 2
    try:
        inputs = sum(1 for d in sd.query_devices() if d.get("max_input_channels", 0) > 0)
    except Exception as exc:
        say(f"Avertissement : périphériques audio illisibles ici ({exc}).")
        inputs = 0
    say(f"sounddevice {sd.__version__} : {inputs} entrée(s) audio détectée(s).")
    say("Auto-test réussi.")
    return 0


def main(
    argv: Sequence[str] | None = None,
    *,
    ask: Callable[[str], str] = input,
    say: Callable[[str], None] = print,
    services: Services | None = None,
    config_path: Path | str | None = None,
) -> int:
    args = parse_args(argv)
    if args.voice_audio or args.voice_debug:
        args.voice_notes = True
    if args.version:
        say(f"NoiseMonitoring client {CLIENT_VERSION}")
        return 0
    if args.selftest:
        return selftest(say)
    services = services or Services.real()
    try:
        return _run(args, ask, say, services, config_path)
    except MicrophoneError as exc:
        say(f"\nProblème de micro : {exc}")
        say("Fermez les applications qui utilisent le micro, puis relancez avec --select-mic.")
        return 1
    except KeyboardInterrupt:
        say("\nArrêt demandé.")
        return 0


def _ask(ask: Callable[[str], str], prompt: str) -> str:
    try:
        return ask(prompt)
    except EOFError:  # pas de console interactive
        return ""


def _run(args, ask, say, services: Services, config_path) -> int:
    if args.list_devices:
        for index, name in services.list_devices():
            say(f"{index}: {name}")
        return 0

    stored = load_config(config_path)
    if args.reset:
        stored = replace(stored, api_key="", device_name="", sensor_name="")
    if args.api_url:
        try:
            stored = replace(stored, api_url=normalize_api_url(args.api_url))
        except ValueError as exc:
            say(f"Adresse d'API invalide : {exc}")
            return 1
    if args.sensor_name is not None:
        stored = replace(stored, sensor_name=args.sensor_name.strip())
    try:
        effective = with_env_overrides(stored)
    except ValueError as exc:
        say(f"Variable NOISE_API_URL invalide : {exc}")
        return 1

    say(f"=== NoiseMonitoring {CLIENT_VERSION} ===")
    say(f"Serveur : {effective.api_url}")

    # 1/3 clé d'accès (saisie une seule fois, mémorisée dans le dossier de l'utilisateur)
    if not effective.api_key:
        key = _ask(ask, "1/3 Clé d'accès (donnée par l'équipe) : ").strip()
        if not key:
            say("Aucune clé saisie : impossible d'envoyer des mesures.")
            return 1
        stored = replace(stored, api_key=key)
        effective = replace(effective, api_key=key)
    if not effective.sensor_name:
        name = _ask(ask, "Nom de ce PC dans Grafana (ex : Gildas, Salle B) [Entrée = nom automatique] : ").strip()
        stored = replace(stored, sensor_name=name or "auto")
        effective = replace(effective, sensor_name=stored.sensor_name)
    save_config(stored, config_path)

    # 2/3 micro
    devices = services.list_devices()
    device: int | None = None
    if effective.device_name and not args.select_mic and not args.mic:
        device = resolve_device(effective.device_name, devices, services.capture, services.default_rate)
        if device is None:
            say(f"Le micro enregistré ({effective.device_name}) est introuvable : nouveau choix.")
    if args.mic:
        device = resolve_device(args.mic, [d for d in devices if not is_skipped(d[1])] or devices,
                                services.capture, services.default_rate)
        if device is None:
            say(f"Aucun micro ne contient « {args.mic} ». Voir --list-devices.")
            return 1
        label = next(name for index, name in devices if index == device)
        stored = replace(stored, device_name=label)
        save_config(stored, config_path)
        effective = replace(effective, device_name=label)
        say(f"Micro retenu : {label}")
    if device is None:
        _ask(ask, "2/3 Test des micros : appuyez sur Entrée, puis parlez ou tapez dans vos mains pendant ~15 s... ")
        chosen = choose_microphone(
            probe_devices(devices, services.capture, services.default_rate), lambda p: _ask(ask, p), say)
        if chosen is None:
            return 1
        device = chosen.index
        stored = replace(stored, device_name=chosen.name)
        save_config(stored, config_path)
        effective = replace(effective, device_name=chosen.name)
        say(f"Micro retenu : {chosen.name}")
    sample_rate = services.default_rate(device)

    # 3/3 serveur (le premier appel peut réveiller un serveur gratuit endormi)
    repository = services.make_repository(effective.api_url, effective.api_key)
    say("3/3 Connexion au serveur (jusqu'à 1 minute s'il dormait)...")

    def on_wait(attempt: int) -> None:
        if attempt == 1 or attempt % 5 == 0:
            say("  le serveur se réveille, patientez...")

    if not repository.wait_until_ready(max_wait_s=120.0, on_wait=on_wait):
        say("Serveur injoignable. Vérifiez votre connexion Internet, puis relancez.")
        return 1

    try:
        sensor = build_local_sensor_info({"SENSOR_ID": sensor_id_for(effective.sensor_name) or ""})
    except ValueError as exc:
        say(f"Nom de capteur invalide : {exc}")
        return 1

    stop = threading.Event()
    state = {"sent": 0, "last_error": None, "auth_failed": False, "voice_error": None}
    voice = None
    if args.voice_notes:
        voice = _setup_voice(args, ask, say, services, effective, sensor, device, sample_rate, stop, state)
    if voice:
        capture = lambda rate, ms: voice[0].capture(rate, ms)  # noqa: E731 (flux partagé avec les notes vocales)
    else:
        capture = lambda rate, ms: services.capture(device, rate, ms)  # noqa: E731
    service = NoiseCollectionService(repository, sensor, capture, sample_rate, args.window_ms)

    def on_measurement(measurement: NoiseMeasurement) -> None:
        if state["last_error"]:
            say("  Connexion rétablie.")
            state["last_error"] = None
        state["sent"] += 1
        say(format_line(measurement, state["sent"]))

    def on_error(exc: Exception) -> None:
        message = friendly_error(exc)
        if message != state["last_error"]:  # pas de répétition à chaque seconde
            say(f"  ! {message}")
            state["last_error"] = message
        if isinstance(exc, ApiAuthError):
            state["auth_failed"] = True
            stop.set()

    say(f"Capteur {sensor.sensor_id} ({sensor.hostname}) - collecte en cours, Ctrl+C pour arrêter.")
    try:
        CollectNoise(service).execute(
            duration_s=args.duration, max_measurements=args.max_measurements,
            stop_event=stop, on_measurement=on_measurement, on_error=on_error)
    except KeyboardInterrupt:
        say("\nArrêt demandé.")
    finally:
        if voice:
            stop.set()
            voice[0].close()
            voice[1].join(timeout=5)

    say(f"{state['sent']} mesure(s) envoyée(s).")
    if voice:
        say(f"{voice[2].sent} note(s) vocale(s) envoyée(s).")
    if state["auth_failed"]:
        if effective.api_key == stored.api_key:  # clé saisie ici : on l'oublie pour la redemander
            save_config(replace(stored, api_key=""), config_path)
        say("La clé a été refusée : relancez le programme pour en saisir une nouvelle.")
        return 1
    return 0


def should_pause(argv: Sequence[str]) -> bool:
    """Garde la fenêtre ouverte à la fin quand l'exe est lancé par double-clic."""
    interactive = bool(getattr(sys.stdin, "isatty", lambda: False)())
    return bool(getattr(sys, "frozen", False)) and interactive and not any(f in argv for f in NON_INTERACTIVE_FLAGS)


def entry() -> int:
    try:
        sys.stdout.reconfigure(errors="replace")  # une console ancienne ne doit pas faire planter l'affichage
    except (AttributeError, ValueError):
        pass
    code = main()
    if should_pause(sys.argv[1:]):
        try:
            input(f"\nAppuyez sur Entrée pour fermer cette fenêtre... (configuration : {default_config_path()})")
        except EOFError:
            pass
    return code
