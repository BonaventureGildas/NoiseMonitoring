"""Transcription vocale locale (Vosk, hors ligne). Le son ne quitte jamais le PC.

Le modèle (petit modèle français, ~40 Mo) n'est pas embarqué dans l'exécutable : il est téléchargé
une seule fois dans %APPDATA%\\NoiseMonitoring\\models au premier usage de --voice-notes.
"""
from __future__ import annotations

import json
import os
import shutil
import tempfile
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.request import Request, urlopen

import numpy as np

MODEL_NAME = "vosk-model-small-fr-0.22"
MODEL_URL = f"https://alphacephei.com/vosk/models/{MODEL_NAME}.zip"
MODEL_MIN_ZIP_BYTES = 10 * 1024 * 1024  # un fichier plus petit n'est pas le modèle (page d'erreur, coupure)
TARGET_RATE = 16000


class VoiceUnavailable(RuntimeError):
    """Notes vocales impossibles (moteur ou modèle indisponible) : la collecte continue sans elles."""


@dataclass(frozen=True)
class Transcription:
    text: str
    confidence: float | None = None


def resample(audio: np.ndarray, rate: int, target: int = TARGET_RATE) -> np.ndarray:
    data = np.asarray(audio, dtype=np.float32).ravel()
    if rate == target or data.size == 0:
        return data
    new_len = max(1, int(round(data.size * target / rate)))
    positions = np.linspace(0, data.size - 1, new_len)
    return np.interp(positions, np.arange(data.size), data).astype(np.float32)


def normalize(audio: np.ndarray, target_peak: float = 0.5, max_gain: float = 60.0) -> np.ndarray:
    """Amplifie une voix faible (micro peu sensible) avant reconnaissance et lecture.

    Gain limité à max_gain pour ne pas transformer un silence en bruit fort ; jamais d'atténuation.
    """
    audio = np.asarray(audio, dtype=np.float64)
    if audio.size == 0:
        return audio
    peak = float(np.max(np.abs(audio)))
    if peak <= 1e-6 or peak >= target_peak:
        return audio
    return audio * min(target_peak / peak, max_gain)


def to_pcm16(audio: np.ndarray) -> bytes:
    return (np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()


def default_model_dir(env=None) -> Path:
    env = os.environ if env is None else env
    base = env.get("APPDATA")
    root = Path(base) if base else Path.home() / ".config"
    return root / "NoiseMonitoring" / "models"


def model_is_installed(model_dir: Path) -> bool:
    return (model_dir / "am").is_dir() and (model_dir / "conf").is_dir()


def _safe_extract(archive: zipfile.ZipFile, destination: Path) -> None:
    root = destination.resolve()
    for member in archive.namelist():
        if not (destination / member).resolve().is_relative_to(root):
            raise VoiceUnavailable("Archive du modèle invalide (chemin dangereux).")
    archive.extractall(destination)


def ensure_model(
    models_dir: Path,
    say: Callable[[str], None] = print,
    url: str = MODEL_URL,
    opener: Callable = urlopen,
) -> Path:
    """Retourne le dossier du modèle, en le téléchargeant au besoin."""
    target = models_dir / MODEL_NAME
    if model_is_installed(target):
        return target
    say(f"Téléchargement du modèle de reconnaissance vocale (~40 Mo, une seule fois) : {url}")
    models_dir.mkdir(parents=True, exist_ok=True)
    try:
        with tempfile.TemporaryDirectory(dir=models_dir) as tmp:
            archive_path = Path(tmp) / "model.zip"
            request = Request(url, headers={"User-Agent": "NoiseMonitoring-client"})
            with opener(request, timeout=60) as response, open(archive_path, "wb") as out:
                shutil.copyfileobj(response, out)
            if archive_path.stat().st_size < MODEL_MIN_ZIP_BYTES:
                raise VoiceUnavailable("Fichier téléchargé trop petit : ce n'est pas le modèle.")
            extracted = Path(tmp) / "extracted"
            try:
                with zipfile.ZipFile(archive_path) as archive:
                    _safe_extract(archive, extracted)
            except zipfile.BadZipFile as exc:
                raise VoiceUnavailable("Fichier du modèle corrompu.") from exc
            inner = extracted / MODEL_NAME
            if not model_is_installed(inner):
                raise VoiceUnavailable("Archive du modèle inattendue.")
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(inner), str(target))
    except VoiceUnavailable:
        raise
    except OSError as exc:  # réseau coupé, disque plein...
        raise VoiceUnavailable(f"Téléchargement du modèle impossible : {exc}") from exc
    say("Modèle installé.")
    return target


class VoskTranscriber:
    def __init__(self, model_dir: Path) -> None:
        try:
            from vosk import KaldiRecognizer, Model, SetLogLevel
        except (ImportError, OSError) as exc:
            raise VoiceUnavailable(f"Moteur de reconnaissance vocale (vosk) indisponible : {exc}") from exc
        SetLogLevel(-1)
        try:
            self._model = Model(str(model_dir))
        except Exception as exc:
            raise VoiceUnavailable(f"Modèle vocal illisible dans {model_dir} : {exc}") from exc
        self._recognizer_cls = KaldiRecognizer

    def transcribe(self, audio: np.ndarray, sample_rate: int) -> Transcription:
        recognizer = self._recognizer_cls(self._model, TARGET_RATE)
        recognizer.SetWords(True)
        recognizer.AcceptWaveform(to_pcm16(normalize(resample(audio, sample_rate))))
        result = json.loads(recognizer.FinalResult())
        text = " ".join(str(result.get("text", "")).split())
        confs = [w["conf"] for w in result.get("result", []) if "conf" in w]
        confidence = float(np.clip(np.mean(confs), 0.0, 1.0)) if confs else None
        return Transcription(text, confidence)
