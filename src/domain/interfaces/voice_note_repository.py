"""Contrat de persistance des notes vocales (aucun import Cassandra)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date
from uuid import UUID

from src.domain.entities.voice_note import VoiceNote


class VoiceNoteRepository(ABC):
    @abstractmethod
    def save_voice_note(self, note: VoiceNote) -> VoiceNote:
        """Enregistre la note et la retourne avec received_at."""

    @abstractmethod
    def get_sensor_day_notes(self, sensor_id: str, day: date, limit: int = 100) -> list[VoiceNote]:
        """Notes d'un capteur un jour donné, les plus récentes d'abord."""

    def get_audio(self, note_id: UUID) -> bytes | None:
        """Extrait audio WAV d'une note (None s'il n'y en a pas). Non abstrait : lecture réservée au serveur."""
        raise NotImplementedError("Lecture réservée au serveur.")
