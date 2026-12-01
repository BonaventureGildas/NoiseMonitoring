import json
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pytest

from src.capture.microphone import MicrophoneError
from src.infrastructure.client_config import load_config
from src.infrastructure.http_noise_repository import HttpNoiseRepository
from src.presentation import client_app as app
from tests.fake_api import FakeApi

ROOT = Path(__file__).resolve().parents[1]
DEVICES = [(0, "Mixage stéréo (Realtek)"), (3, "Microphone Array 1 (AMDAfdInstall Wave Microphone - 0)"),
           (7, "Microphone Array 1 (AMDAfdInstall Wave Microphone - 0)")]


@pytest.fixture(autouse=True)
def fast_sleep(monkeypatch):
    monkeypatch.setattr(time, "sleep", lambda s: None)


def loud(device, rate, ms):
    return (np.random.default_rng(1).standard_normal(int(rate * ms / 1000)) * 0.01).astype(np.float32)


def silent(device, rate, ms):
    return np.zeros(int(rate * ms / 1000), dtype=np.float32)


def capture_by_device(device, rate, ms):
    return silent(device, rate, ms) if device in (0, 7) else loud(device, rate, ms)


def make_services(url, capture=capture_by_device, devices=DEVICES):
    def make_repo(api_url, key):
        repo = HttpNoiseRepository(api_url, key, timeout=3, poll_interval_s=0)
        return repo
    return app.Services(list_devices=lambda: list(devices), capture=capture,
                        default_rate=lambda d: 16000, make_repository=make_repo)


class Console:
    def __init__(self, answers=()):
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.lines: list[str] = []

    def ask(self, prompt):
        self.prompts.append(prompt)
        return self.answers.pop(0) if self.answers else ""

    def say(self, text):
        self.lines.append(text)

    @property
    def text(self):
        return "\n".join(self.lines)


def run(argv, console, services, cfg):
    return app.main(["--no-pause", "--window-ms", "100", *argv], ask=console.ask, say=console.say,
                    services=services, config_path=cfg)


def test_first_run_prompts_key_picks_mic_and_sends(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        console = Console(["cle-test", "", ""])
        code = run(["--api-url", api.url, "--max-measurements", "3"], console, make_services(api.url), cfg)
        assert code == 0
        assert len(api.received) == 3
    saved = load_config(cfg)
    assert saved.api_key == "cle-test" and "AMDAfdInstall" in saved.device_name
    assert api.url in console.text and "3 mesure(s) envoyée(s)" in console.text
    assert "cle-test" not in console.text  # la clé n'est jamais affichée


def test_second_run_reuses_config_without_prompts(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        run(["--api-url", api.url, "--max-measurements", "1"], Console(["cle-test", "", ""]), make_services(api.url), cfg)
        console = Console()
        code = run(["--max-measurements", "2"], console, make_services(api.url), cfg)
    assert code == 0
    assert console.prompts == []


def test_wrong_key_stops_and_forgets_key(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        console = Console(["mauvaise", "", ""])
        code = run(["--api-url", api.url, "--max-measurements", "5"], console, make_services(api.url), cfg)
    assert code == 1 and "refusée" in console.text
    assert load_config(cfg).api_key == ""
    assert api.received == []


def test_transient_server_error_is_retried(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi(fail_posts=2) as api:
        console = Console(["cle-test", "", ""])
        code = run(["--api-url", api.url, "--max-measurements", "2"], console, make_services(api.url), cfg)
    assert code == 0 and len(api.received) == 2
    assert console.text.count("! ") == 1  # message d'erreur non répété


def test_all_mics_muted(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        console = Console(["cle-test", ""])
        code = run(["--api-url", api.url], console, make_services(api.url, capture=silent), cfg)
    assert code == 1 and "Aucun micro" in console.text and api.received == []


def test_microphone_error_is_friendly(tmp_path):
    cfg = tmp_path / "config.json"
    calls = {"n": 0}

    def flaky(device, rate, ms):
        calls["n"] += 1
        if calls["n"] > len(DEVICES):  # le test des micros réussit, la collecte échoue
            raise MicrophoneError("périphérique indisponible")
        return capture_by_device(device, rate, ms)

    with FakeApi() as api:
        console = Console(["cle-test", "", ""])
        code = run(["--api-url", api.url, "--max-measurements", "2"], console, make_services(api.url, capture=flaky), cfg)
    assert code == 1 and "Problème de micro" in console.text


def test_server_never_ready(tmp_path, monkeypatch):
    cfg = tmp_path / "config.json"
    monkeypatch.setattr(HttpNoiseRepository, "wait_until_ready", lambda self, **kw: False)
    console = Console(["cle-test", "", ""])
    code = run(["--api-url", "http://127.0.0.1:1"], console, make_services("http://127.0.0.1:1"), cfg)
    assert code == 1 and "injoignable" in console.text


def test_reset_forgets_key_and_mic(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        run(["--api-url", api.url, "--max-measurements", "1"], Console(["cle-test", "", ""]), make_services(api.url), cfg)
        console = Console(["cle-test", "", ""])
        run(["--reset", "--max-measurements", "1"], console, make_services(api.url), cfg)
    assert any("Clé d'accès" in p for p in console.prompts)


def test_invalid_api_url_rejected(tmp_path):
    console = Console()
    code = run(["--api-url", "http://exemple.com"], console, make_services("x"), tmp_path / "c.json")
    assert code == 1 and "invalide" in console.text


def test_list_devices_and_version(tmp_path):
    console = Console()
    assert run(["--list-devices"], console, make_services("x"), tmp_path / "c.json") == 0
    assert "3: Microphone Array 1" in console.text
    console = Console()
    assert app.main(["--version"], say=console.say) == 0 and app.CLIENT_VERSION in console.text


def test_resolve_device_picks_working_duplicate():
    assert app.resolve_device("AMDAfdInstall", DEVICES, capture_by_device, lambda d: 16000) == 3
    assert app.resolve_device("inconnu", DEVICES, capture_by_device, lambda d: 16000) is None


def test_usable_probes_dedupes_and_sorts():
    probes = [app.Probe(1, "A", -60.0), app.Probe(2, "A", -50.0), app.Probe(3, "B", -96.0),
              app.Probe(4, "C", None, "err"), app.Probe(5, "D", -70.0)]
    assert [p.index for p in app.usable_probes(probes)] == [2, 5]


def test_client_does_not_import_cassandra_or_astra_settings():
    code = ("import sys; sys.path.insert(0, sys.argv[1]); import src.presentation.client_app; "
            "bad=[m for m in sys.modules if m.startswith('cassandra') or m=='src.infrastructure.configuration.settings'];"
            "print(bad)")
    out = subprocess.run([sys.executable, "-c", code, str(ROOT)], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout.strip()
    assert out == "[]"


def test_probe_skips_bluetooth_hands_free():
    called = []

    def capture(device, rate, ms):
        called.append(device)
        return loud(device, rate, ms)

    devices = [(1, "Microphone Array"), (28, "Casque (@System32\\drivers\\bthhfenum.sys,#2;%1 Hands-Free%0)")]
    probes = app.probe_devices(devices, capture, lambda d: 16000)
    assert called == [1] and probes[1].level_dbfs is None and "Bluetooth" in probes[1].error


def test_probe_gives_up_on_a_device_that_hangs():
    import threading
    release = threading.Event()

    def capture(device, rate, ms):
        if device == 1:
            release.wait(5)  # pilote bloqué
        return loud(device, rate, ms)

    started = time.monotonic()
    probes = app.probe_devices([(1, "Bloque"), (2, "Normal")], capture, lambda d: 16000, timeout_s=0.2)
    release.set()
    assert time.monotonic() - started < 2
    assert probes[0].level_dbfs is None and probes[1].level_dbfs is not None


def test_mic_option_skips_the_test_and_saves_the_name(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        console = Console(["cle-test"])
        code = run(["--api-url", api.url, "--mic", "AMDAfdInstall", "--max-measurements", "2"],
                   console, make_services(api.url), cfg)
    assert code == 0 and len(api.received) == 2
    assert not any("Test des micros" in p for p in console.prompts)
    assert "AMDAfdInstall" in load_config(cfg).device_name


def test_mic_option_unknown_name(tmp_path):
    console = Console(["cle-test"])
    code = run(["--api-url", "http://127.0.0.1:1", "--mic", "Inexistant"], console, make_services("x"), tmp_path / "c.json")
    assert code == 1 and "Aucun micro" in console.text


# ---- nom du PC ----------------------------------------------------------------
def test_pc_name_is_asked_once_and_becomes_the_sensor_id(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        console = Console(["cle-test", "Gildas Équipe", "", ""])
        assert run(["--api-url", api.url, "--max-measurements", "2"], console, make_services(api.url), cfg) == 0
        sensor_id = api.received[0]["sensor_id"]
        assert sensor_id.startswith("Gildas-Equipe-") and len(sensor_id.split("-")[-1]) == 4
        assert any("Nom de ce PC" in p for p in console.prompts)
        second = Console()
        run(["--max-measurements", "1"], second, make_services(api.url), cfg)
        assert second.prompts == [] and api.received[-1]["sensor_id"] == sensor_id  # stable, rien redemandé


def test_automatic_name_when_enter_pressed(tmp_path):
    cfg = tmp_path / "config.json"
    with FakeApi() as api:
        run(["--api-url", api.url, "--max-measurements", "1"], Console(["cle-test", "", "", ""]), make_services(api.url), cfg)
    assert load_config(cfg).sensor_name == "auto" and api.received[0]["sensor_id"]


def test_sensor_id_for_cases():
    assert app.sensor_id_for("") is None and app.sensor_id_for("auto") is None
    assert app.sensor_id_for("Salle B").startswith("Salle-B-")
    assert app.sensor_id_for("!!!").startswith("pc-")
    assert app.sensor_id_for("Salle B") == app.sensor_id_for("Salle B")


def test_reserved_simulation_prefix_is_rejected(tmp_path):
    with FakeApi() as api:
        console = Console(["cle-test", "sim", "", ""])
        code = run(["--api-url", api.url, "--max-measurements", "1"], console, make_services(api.url), tmp_path / "c.json")
    assert code == 1 and "invalide" in console.text


# ---- notes vocales ------------------------------------------------------------
class FakeVoiceRepo:
    def __init__(self):
        self.notes = []

    def save_voice_note(self, note):
        self.notes.append(note)
        return note


class FakeHub:
    def __init__(self, voice_repo, audio):
        self.voice_repo, self.audio, self.started, self.closed = voice_repo, audio, False, False
        self._queue = None

    def subscribe(self):
        import queue as q
        self._queue = q.Queue()
        self._queue.put(self.audio)
        return self._queue

    def start(self):
        self.started = True

    def capture(self, rate, ms):
        deadline = time.monotonic() + 5
        while not self.voice_repo.notes and time.monotonic() < deadline:
            time.sleep(0.01)  # la vraie sleep est neutralisée par la fixture : on boucle sur monotonic
        return loud(None, rate, ms)

    def close(self):
        self.closed = True


class SpeechTranscriber:
    def transcribe(self, audio, rate):
        from src.capture.transcriber import Transcription
        return Transcription("bonjour la classe", 0.8)


def speech_audio():
    t = np.arange(int(16000 * 1.5)) / 16000
    quiet_part = np.full(32000, 0.0005, dtype=np.float32)
    return np.concatenate([quiet_part, (0.05 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), quiet_part])


def voice_services(url, voice_repo, hub, transcriber=None, unavailable=None):
    from src.capture.transcriber import VoiceUnavailable

    def make_transcriber(say):
        if unavailable:
            raise VoiceUnavailable(unavailable)
        return transcriber or SpeechTranscriber()

    base = make_services(url)
    return app.Services(list_devices=base.list_devices, capture=base.capture, default_rate=base.default_rate,
                        make_repository=base.make_repository, make_audio_hub=lambda d, r: hub,
                        make_transcriber=make_transcriber, make_voice_repository=lambda u, k: voice_repo)


def test_voice_notes_need_explicit_consent(tmp_path):
    repo, hub = FakeVoiceRepo(), None
    hub = FakeHub(repo, speech_audio())
    with FakeApi() as api:
        console = Console(["cle-test", "", "", "", "non"])
        code = run(["--api-url", api.url, "--voice-notes", "--max-measurements", "2"], console,
                   voice_services(api.url, repo, hub), tmp_path / "c.json")
    assert code == 0 and not hub.started and repo.notes == []
    assert "désactivées" in console.text and "ATTENTION" in console.text and len(api.received) == 2


def test_voice_notes_end_to_end(tmp_path):
    repo = FakeVoiceRepo()
    hub = FakeHub(repo, speech_audio())
    with FakeApi() as api:
        console = Console(["cle-test", "", "", "", "oui"])
        code = run(["--api-url", api.url, "--voice-notes", "--max-measurements", "2"], console,
                   voice_services(api.url, repo, hub), tmp_path / "c.json")
    assert code == 0 and hub.started and hub.closed and len(api.received) == 2
    assert len(repo.notes) == 1 and repo.notes[0].text == "bonjour la classe"
    assert '[voix]' in console.text and "1 note(s) vocale(s) envoyée(s)" in console.text


def test_voice_notes_fall_back_when_engine_unavailable(tmp_path):
    repo = FakeVoiceRepo()
    hub = FakeHub(repo, speech_audio())
    with FakeApi() as api:
        console = Console(["cle-test", "", "", "", "oui"])
        code = run(["--api-url", api.url, "--voice-notes", "--max-measurements", "2"], console,
                   voice_services(api.url, repo, hub, unavailable="modèle absent"), tmp_path / "c.json")
    assert code == 0 and "indisponibles" in console.text and len(api.received) == 2 and not hub.started


def test_voice_audio_flag_implies_voice_notes_and_sends_audio(tmp_path):
    repo = FakeVoiceRepo()
    hub = FakeHub(repo, speech_audio())
    with FakeApi() as api:
        console = Console(["cle-test", "", "", "", "oui"])
        code = run(["--api-url", api.url, "--voice-audio", "--max-measurements", "2"], console,
                   voice_services(api.url, repo, hub), tmp_path / "c.json")
    assert code == 0 and len(repo.notes) == 1 and repo.notes[0].audio_wav.startswith(b"RIFF")
    assert "AVEC AUDIO" in console.text and "note + audio envoyés" in console.text


def test_voice_notes_without_audio_flag_never_send_audio(tmp_path):
    repo = FakeVoiceRepo()
    hub = FakeHub(repo, speech_audio())
    with FakeApi() as api:
        run(["--api-url", api.url, "--voice-notes", "--max-measurements", "2"], Console(["cle-test", "", "", "", "oui"]),
            voice_services(api.url, repo, hub), tmp_path / "c.json")
    assert repo.notes and repo.notes[0].audio_wav is None


def test_voice_debug_flag_shows_detection(tmp_path):
    repo = FakeVoiceRepo()
    hub = FakeHub(repo, speech_audio())
    with FakeApi() as api:
        console = Console(["cle-test", "", "", "", "oui"])
        run(["--api-url", api.url, "--voice-debug", "--max-measurements", "2"], console,
            voice_services(api.url, repo, hub), tmp_path / "c.json")
    assert "[voix-debug] parole détectée" in console.text
