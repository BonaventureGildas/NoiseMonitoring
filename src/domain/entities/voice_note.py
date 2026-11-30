"""Note vocale : texte transcrit localement d'une parole détectée près d'un capteur, + extrait audio WAV facultatif."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

MAX_TEXT_CHARS = 500
MAX_DURATION_MS = 120_000
MAX_AUDIO_BYTES = 450_000  # WAV 16 kHz mono 16 bits : ~14 s ; très en dessous de la limite Astra (10 Mo / valeur)


@dataclass(frozen=True, slots=True)
class VoiceNote:
    sensor_id: str
    hostname: str
    measured_at: datetime  # début de la parole (UTC)
    duration_ms: int
    text: str
    note_id: UUID = field(default_factory=uuid4)
    language: str = "fr"
    confidence: float | None = None  # 0..1 si le moteur la fournit
    received_at: datetime | None = None  # fixé par le serveur
    audio_wav: bytes | None = field(default=None, repr=False)  # extrait WAV (--voice-audio), sinon None

    def __post_init__(self) -> None:
        if not self.sensor_id.strip():
            raise ValueError("sensor_id vide.")
        if self.measured_at.tzinfo is None:
            raise ValueError("measured_at doit contenir un fuseau horaire.")
        if not 0 < self.duration_ms <= MAX_DURATION_MS:
            raise ValueError(f"duration_ms doit être dans ]0, {MAX_DURATION_MS}].")
        if not self.text.strip():
            raise ValueError("Texte vide.")
        if len(self.text) > MAX_TEXT_CHARS:
            raise ValueError(f"Texte trop long (max {MAX_TEXT_CHARS} caractères).")
        if self.confidence is not None and not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence doit être dans [0, 1].")
        if self.audio_wav is not None:
            if not (self.audio_wav[:4] == b"RIFF" and self.audio_wav[8:12] == b"WAVE"):
                raise ValueError("audio_wav doit être un fichier WAV.")
            if len(self.audio_wav) > MAX_AUDIO_BYTES:
                raise ValueError(f"Audio trop gros (max {MAX_AUDIO_BYTES} octets).")
