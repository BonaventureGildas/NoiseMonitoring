"""Notes vocales : détecte la parole, la transcrit localement et envoie le TEXTE.

Par défaut seul le TEXTE est envoyé et le tampon audio est abandonné après transcription ;
avec store_audio (option --voice-audio) un court extrait WAV est aussi envoyé.
"""
from __future__ import annotations

import io
import queue
import threading
import time
import wave
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import numpy as np

from src.capture.audio_processor import InvalidAudioError
from src.capture.transcriber import TARGET_RATE, Transcription, normalize, resample, to_pcm16
from src.capture.voice_activity import VoiceDetector
from src.domain.entities.noise_measurement import SensorInfo
from src.domain.entities.voice_note import MAX_TEXT_CHARS, VoiceNote
from src.domain.interfaces.noise_repository import RepositoryError
from src.domain.interfaces.voice_note_repository import VoiceNoteRepository

MIN_TEXT_CHARS = 3
MAX_NOTES_PER_MINUTE = 10


def to_wav(audio: np.ndarray, sample_rate_hz: int) -> bytes:
    """WAV mono 16 bits à 16 kHz (voix) : ~32 Ko par seconde."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(TARGET_RATE)
        wav.writeframes(to_pcm16(normalize(resample(audio, sample_rate_hz))))
    return buffer.getvalue()


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class VoiceNoteService:
    def __init__(
        self,
        repository: VoiceNoteRepository,
        transcriber,
        sensor: SensorInfo,
        sample_rate_hz: int,
        detector: VoiceDetector | None = None,
        clock: Callable[[], datetime] = _utc_now,
        monotonic: Callable[[], float] = time.monotonic,
        on_note: Callable[[VoiceNote], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
        store_audio: bool = False,
        on_debug: Callable[[str], None] | None = None,
    ) -> None:
        self._repository = repository
        self._transcriber = transcriber
        self._sensor = sensor
        self._rate = sample_rate_hz
        self._store_audio = store_audio
        self._on_debug = on_debug
        # Avec l'audio, on borne l'énoncé à ~12 s pour que le fichier reste léger (<= 450 Ko).
        self._detector = detector or VoiceDetector(max_blocks=120 if store_audio else 300)
        self._block_len = max(1, int(sample_rate_hz * self._detector.block_ms / 1000))
        self._pending = np.zeros(0, dtype=np.float32)
        self._clock = clock
        self._monotonic = monotonic
        self._on_note = on_note
        self._on_error = on_error
        self._sent_at: deque[float] = deque()
        self.sent = 0

    def feed_samples(self, samples: np.ndarray) -> None:
        """Reçoit des échantillons de taille quelconque et les découpe en blocs de détection."""
        self._pending = np.concatenate([self._pending, np.asarray(samples, dtype=np.float32).ravel()])
        while self._pending.size >= self._block_len:
            block, self._pending = self._pending[: self._block_len], self._pending[self._block_len:]
            try:
                utterance = self._detector.feed(block)
            except InvalidAudioError as exc:
                self._error(exc)
                continue
            if utterance is not None:
                self._handle(utterance)

    def _handle(self, audio: np.ndarray) -> None:
        duration_ms = int(1000 * audio.size / self._rate)
        self._debug(f"parole détectée ({duration_ms / 1000:.1f} s), transcription en cours...")
        try:
            result: Transcription = self._transcriber.transcribe(audio, self._rate)
        except Exception as exc:  # moteur de reconnaissance : ne doit jamais arrêter la collecte
            self._error(exc)
            return
        text = " ".join(result.text.split())[:MAX_TEXT_CHARS]
        if len(text) < MIN_TEXT_CHARS:  # aucun mot reconnu : bruit, musique, claquement...
            self._debug("aucun mot reconnu : ignoré")
            return
        now = self._monotonic()
        while self._sent_at and now - self._sent_at[0] > 60:
            self._sent_at.popleft()
        if len(self._sent_at) >= MAX_NOTES_PER_MINUTE:
            self._debug("limite de notes par minute atteinte : ignoré")
            return
        try:
            note = VoiceNote(
                sensor_id=self._sensor.sensor_id, hostname=self._sensor.hostname,
                measured_at=self._clock() - timedelta(milliseconds=duration_ms),
                duration_ms=min(max(duration_ms, 1), 120_000), text=text,
                confidence=result.confidence,
                audio_wav=to_wav(audio, self._rate) if self._store_audio else None,
            )
            saved = self._repository.save_voice_note(note)
        except (RepositoryError, ValueError) as exc:
            self._error(exc)
            return
        self._sent_at.append(now)
        self.sent += 1
        if self._on_note:
            self._on_note(saved)

    def _debug(self, message: str) -> None:
        if self._on_debug:
            self._on_debug(message)

    def _error(self, exc: Exception) -> None:
        if self._on_error:
            self._on_error(exc)

    def run(self, source: queue.Queue, stop_event: threading.Event) -> None:
        while not stop_event.is_set():
            try:
                block = source.get(timeout=0.2)
            except queue.Empty:
                continue
            self.feed_samples(block)
