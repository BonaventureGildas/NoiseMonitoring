"""Implémentation Cassandra / Astra DB du VoiceNoteRepository (session déjà ouverte)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timezone
from uuid import UUID

from src.domain.entities.voice_note import VoiceNote
from src.domain.interfaces.noise_repository import RepositoryError
from src.domain.interfaces.voice_note_repository import VoiceNoteRepository

_TABLE = "voice_notes_by_sensor_day"
_COLS = "measured_at, note_id, hostname, transcript, duration_ms, language, confidence, received_at"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class CassandraVoiceNoteRepository(VoiceNoteRepository):
    def __init__(self, session, clock: Callable[[], datetime] = _utc_now) -> None:
        self._session = session
        self._clock = clock
        self._insert = session.prepare(
            f"INSERT INTO {_TABLE} (sensor_id, day, {_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        self._ins_audio = session.prepare(
            "INSERT INTO voice_audio_by_note (note_id, sensor_id, measured_at, duration_ms, audio_format, audio) "
            "VALUES (?, ?, ?, ?, ?, ?)"
        )
        self._sel_audio = session.prepare("SELECT audio FROM voice_audio_by_note WHERE note_id = ?")
        self._select = session.prepare(f"SELECT sensor_id, {_COLS} FROM {_TABLE} WHERE sensor_id = ? AND day = ? LIMIT ?")

    def save_voice_note(self, note: VoiceNote) -> VoiceNote:
        received = note.received_at or self._clock()
        measured = note.measured_at.astimezone(timezone.utc)
        try:
            if note.audio_wav:  # l'audio d'abord : une note ne référence jamais un audio absent
                self._session.execute(
                    self._ins_audio,
                    (note.note_id, note.sensor_id, measured, note.duration_ms, "wav", note.audio_wav),
                )
            self._session.execute(
                self._insert,
                (note.sensor_id, measured.date(), measured, note.note_id, note.hostname, note.text,
                 note.duration_ms, note.language, note.confidence, received),
            )
        except Exception as exc:
            raise RepositoryError(f"Écriture de la note vocale impossible : {exc}") from exc
        return replace(note, received_at=received)

    def get_sensor_day_notes(self, sensor_id: str, day: date, limit: int = 100) -> list[VoiceNote]:
        try:
            rows = list(self._session.execute(self._select, (sensor_id, day, limit)))
        except Exception as exc:
            raise RepositoryError(f"Lecture des notes vocales impossible : {exc}") from exc
        return [
            VoiceNote(
                sensor_id=row.sensor_id, hostname=row.hostname or "", measured_at=_as_utc(row.measured_at),
                duration_ms=row.duration_ms, text=row.transcript, note_id=row.note_id,
                language=row.language or "fr", confidence=row.confidence, received_at=_as_utc(row.received_at),
            )
            for row in rows
        ]

    def get_audio(self, note_id: UUID) -> bytes | None:
        try:
            rows = list(self._session.execute(self._sel_audio, (note_id,)))
        except Exception as exc:
            raise RepositoryError(f"Lecture de l'audio impossible : {exc}") from exc
        return bytes(rows[0].audio) if rows and rows[0].audio else None
