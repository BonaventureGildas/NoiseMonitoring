"""Route FastAPI des notes vocales, branchée sur l'application existante sans modifier son cycle de vie.

Dans api.py :
    from src.presentation.voice_notes_api import build_voice_router
    app.include_router(build_voice_router(lambda: session, verify_api_key))
La table voice_notes_by_sensor_day doit exister (scripts/setup_schema.py --apply).
"""
from __future__ import annotations

import base64
import binascii
from collections.abc import Callable
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from src.domain.entities.voice_note import MAX_AUDIO_BYTES

INSERT_CQL = (
    "INSERT INTO noise_monitoring.voice_notes_by_sensor_day "
    "(sensor_id, day, measured_at, note_id, hostname, transcript, duration_ms, language, confidence, received_at) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
INSERT_AUDIO_CQL = (
    "INSERT INTO noise_monitoring.voice_audio_by_note "
    "(note_id, sensor_id, measured_at, duration_ms, audio_format, audio) VALUES (?, ?, ?, ?, ?, ?)"
)


class VoiceNoteInput(BaseModel):
    sensor_id: str = Field(min_length=1, max_length=100)
    hostname: str = Field(min_length=1, max_length=255)
    measured_at: datetime
    note_id: UUID
    text: str = Field(min_length=1, max_length=500)
    duration_ms: int = Field(gt=0, le=120_000)
    language: str = Field(default="fr", max_length=10)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0, allow_inf_nan=False)
    audio_b64: str | None = Field(default=None, max_length=(MAX_AUDIO_BYTES * 4) // 3 + 8)
    audio_format: str = Field(default="wav", pattern="^wav$")


def decode_audio(data: "VoiceNoteInput") -> bytes | None:
    if not data.audio_b64:
        return None
    try:
        audio = base64.b64decode(data.audio_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Audio : base64 invalide.") from exc
    if len(audio) > MAX_AUDIO_BYTES or not (audio[:4] == b"RIFF" and audio[8:12] == b"WAVE"):
        raise HTTPException(status_code=422, detail="Audio : fichier WAV invalide ou trop gros.")
    return audio


def build_voice_router(get_session: Callable[[], object], verify_dependency: Callable) -> APIRouter:
    router = APIRouter()
    prepared: dict = {}  # une requête préparée par session

    @router.post("/api/v1/voice-notes", dependencies=[Depends(verify_dependency)])
    def receive_voice_note(data: VoiceNoteInput):
        session = get_session()
        if session is None:
            raise HTTPException(status_code=503, detail="Base de données indisponible.")
        text = data.text.strip()
        if not text:
            raise HTTPException(status_code=422, detail="Texte vide.")
        audio = decode_audio(data)
        measured_at = data.measured_at
        if measured_at.tzinfo is None:
            measured_at = measured_at.replace(tzinfo=timezone.utc)
        measured_at = measured_at.astimezone(timezone.utc)
        received_at = datetime.now(timezone.utc)
        try:
            statement = prepared.get(id(session))
            if statement is None:
                statement = prepared[id(session)] = session.prepare(INSERT_CQL)
            if audio:  # l'audio d'abord : une note ne référence jamais un audio absent (l'écriture est idempotente)
                audio_statement = prepared.get(("audio", id(session)))
                if audio_statement is None:
                    audio_statement = prepared[("audio", id(session))] = session.prepare(INSERT_AUDIO_CQL)
                session.execute(audio_statement, (data.note_id, data.sensor_id, measured_at, data.duration_ms, "wav", audio))
            session.execute(
                statement,
                (data.sensor_id, measured_at.date(), measured_at, data.note_id, data.hostname, text,
                 data.duration_ms, data.language, data.confidence, received_at),
            )
        except Exception as exc:
            print(f"Erreur d'enregistrement de la note vocale : {exc}")
            raise HTTPException(status_code=500, detail="Erreur lors de l'enregistrement de la note vocale.") from exc
        return {"status": "success", "note_id": str(data.note_id), "received_at": received_at.isoformat(),
                "audio_stored": bool(audio)}

    return router
