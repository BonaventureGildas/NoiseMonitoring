"""Envoi des notes vocales (texte) à l'API NoiseMonitoring, avec la même clé que les mesures."""
from __future__ import annotations

import base64
import http.client
import json
from dataclasses import replace
from datetime import date, datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from src.domain.entities.voice_note import VoiceNote
from src.domain.interfaces.noise_repository import RepositoryError
from src.domain.interfaces.voice_note_repository import VoiceNoteRepository
from src.infrastructure.http_noise_repository import (
    USER_AGENT, ApiAuthError, ApiHttpError, ApiUnreachableError, _detail)


class HttpVoiceNoteRepository(VoiceNoteRepository):
    def __init__(self, api_url: str, api_key: str, timeout: float = 30.0) -> None:
        self._api_url = api_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout

    def save_voice_note(self, note: VoiceNote) -> VoiceNote:
        payload = {
            "sensor_id": note.sensor_id, "hostname": note.hostname,
            "measured_at": note.measured_at.isoformat(), "note_id": str(note.note_id),
            "text": note.text, "duration_ms": note.duration_ms, "language": note.language,
            "confidence": note.confidence,
        }
        if note.audio_wav:
            payload["audio_b64"] = base64.b64encode(note.audio_wav).decode("ascii")
            payload["audio_format"] = "wav"
        request = Request(
            url=f"{self._api_url}/api/v1/voice-notes",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json",
                     "User-Agent": USER_AGENT, "x-api-key": self._api_key},
            method="POST",
        )
        try:
            with urlopen(request, timeout=self._timeout) as response:
                result = json.loads(response.read().decode("utf-8"))
            return replace(note, received_at=datetime.fromisoformat(result["received_at"]))
        except HTTPError as exc:
            if exc.code in (401, 403):
                raise ApiAuthError(f"Clé d'accès refusée par le serveur (HTTP {exc.code}).", exc.code) from exc
            raise ApiHttpError(f"Erreur HTTP {exc.code} lors de l'envoi de la note vocale{_detail(exc)}.", exc.code) from exc
        except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            raise ApiUnreachableError(f"API NoiseMonitoring inaccessible : {exc}") from exc
        except (KeyError, ValueError, json.JSONDecodeError) as exc:
            raise RepositoryError("Réponse invalide de l'API NoiseMonitoring.") from exc

    def get_sensor_day_notes(self, sensor_id: str, day: date, limit: int = 100) -> list[VoiceNote]:
        raise NotImplementedError("Lecture réservée au serveur.")
