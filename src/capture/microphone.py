"""Capture d'une fenêtre audio mono depuis le micro (sounddevice)."""
from __future__ import annotations

import numpy as np


class MicrophoneError(RuntimeError):
    """Micro absent, occupé ou refusé par le système."""


def list_input_devices() -> list[str]:
    sd = _import_sounddevice()
    return [
        f"{i}: {d['name']}"
        for i, d in enumerate(sd.query_devices())
        if d.get("max_input_channels", 0) > 0
    ]


def find_input_device(name_part: str) -> int | None:
    """Premier périphérique d'entrée dont le nom contient `name_part` (insensible à la casse).

    Les numéros changent quand un périphérique (Bluetooth...) se (dé)connecte ; le nom est stable.
    """
    sd = _import_sounddevice()
    needle = name_part.lower()
    for index, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) > 0 and needle in dev["name"].lower():
            return index
    return None


def device_default_rate(device: int | str | None, fallback: int = 44100) -> int:
    """Fréquence native du périphérique (évite les refus de pilotes pour 44100 Hz)."""
    sd = _import_sounddevice()
    try:
        info = sd.query_devices(device, "input")
        return int(info.get("default_samplerate") or fallback)
    except Exception:
        return fallback


def capture_window(
    sample_rate_hz: int = 44100, window_duration_ms: int = 1000, device: int | str | None = None
) -> np.ndarray:
    """Enregistre `window_duration_ms` ms et retourne un tableau float32 mono dans [-1, 1]."""
    if sample_rate_hz <= 0 or window_duration_ms <= 0:
        raise ValueError("sample_rate_hz et window_duration_ms doivent être > 0.")
    sd = _import_sounddevice()
    frames = int(sample_rate_hz * window_duration_ms / 1000)
    try:
        data = sd.rec(frames, samplerate=sample_rate_hz, channels=1, dtype="float32", device=device)
        sd.wait()
    except Exception as exc:  # sounddevice.PortAudioError, ValueError selon le pilote
        raise MicrophoneError(
            f"Impossible de capturer le micro ({exc}). Vérifiez Paramètres Windows > "
            "Confidentialité > Microphone, et qu'aucune autre application ne l'utilise."
        ) from exc
    return data[:, 0]


def _import_sounddevice():
    try:
        import sounddevice as sd
    except (ImportError, OSError) as exc:  # OSError : PortAudio introuvable
        raise MicrophoneError(f"sounddevice indisponible : {exc}") from exc
    return sd
