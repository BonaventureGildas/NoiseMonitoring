"""Traitement du signal : RMS et niveau relatif en dBFS.

Formules (échantillons normalisés dans [-1, 1]) :
    RMS   = sqrt(mean(x^2))
    dBFS  = 20 * log10(RMS)       (0 dBFS = signal pleine échelle)

Limites : sans calibration du micro (sensibilité, gain, carte son) ce n'est PAS un
niveau acoustique en dB SPL. Les valeurs ne sont comparables qu'entre mesures d'un
même appareil. Plancher à -100 dBFS pour éviter log10(0).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

SILENCE_FLOOR_DBFS = -100.0
MAX_ABS_SAMPLE = 1.5  # marge au-dessus de 1.0 pour tolérer de légers dépassements


class InvalidAudioError(ValueError):
    """Échantillons vides ou invalides."""


@dataclass(frozen=True, slots=True)
class AudioLevel:
    rms: float
    noise_level: float  # dBFS, niveau relatif


def compute_rms(samples: np.ndarray) -> float:
    data = np.asarray(samples, dtype=np.float64).ravel()
    if data.size == 0:
        raise InvalidAudioError("Aucun échantillon audio.")
    if not np.all(np.isfinite(data)):
        raise InvalidAudioError("Les échantillons contiennent des valeurs non finies (NaN/inf).")
    # Des échantillons normalisés restent dans [-1, 1] ; au-delà, le pilote renvoie des données corrompues.
    if float(np.max(np.abs(data))) > MAX_ABS_SAMPLE:
        raise InvalidAudioError("Échantillons hors plage [-1, 1] : pilote/périphérique audio non fiable, choisissez-en un autre.")
    return float(math.sqrt(np.mean(np.square(data))))


def rms_to_dbfs(rms: float) -> float:
    if not math.isfinite(rms) or rms < 0:
        raise InvalidAudioError(f"RMS invalide : {rms}")
    if rms <= 0:
        return SILENCE_FLOOR_DBFS
    return max(20.0 * math.log10(rms), SILENCE_FLOOR_DBFS)


def analyze(samples: np.ndarray) -> AudioLevel:
    rms = compute_rms(samples)
    return AudioLevel(rms=rms, noise_level=rms_to_dbfs(rms))
