"""Flux audio continu partagé : les mesures de niveau ET les notes vocales lisent le même micro.

Un seul InputStream tourne en permanence ; il remplit un tampon (pour les mesures) et une file
(pour la détection de parole). Ainsi aucune parole n'est perdue pendant l'envoi d'une mesure.
"""
from __future__ import annotations

import queue
import threading
from collections import deque
from collections.abc import Callable

import numpy as np

from src.capture.microphone import MicrophoneError, _import_sounddevice


class AudioHub:
    def __init__(
        self,
        device: int | str | None,
        sample_rate_hz: int,
        stream_factory: Callable[[Callable], object] | None = None,
        buffer_seconds: float = 10.0,
    ) -> None:
        self._device = device
        self._rate = sample_rate_hz
        self._stream_factory = stream_factory or self._sounddevice_stream
        self._max_samples = int(sample_rate_hz * buffer_seconds)
        self._chunks: deque[np.ndarray] = deque()
        self._buffered = 0
        self._written = 0
        self._last_capture_end = 0
        self._cond = threading.Condition()
        self._subscribers: list[queue.Queue] = []
        self._stream = None

    @property
    def sample_rate_hz(self) -> int:
        return self._rate

    # ---- cycle de vie -------------------------------------------------------
    def start(self) -> None:
        try:
            self._stream = self._stream_factory(self._on_audio)
            self._stream.start()
        except MicrophoneError:
            raise
        except Exception as exc:
            raise MicrophoneError(
                f"Impossible d'ouvrir le micro ({exc}). Vérifiez Paramètres Windows > Confidentialité > Microphone, "
                "et qu'aucune autre application ne l'utilise."
            ) from exc

    def close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass

    def subscribe(self, maxsize: int = 600) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=maxsize)
        self._subscribers.append(q)
        return q

    # ---- alimentation (thread audio) ----------------------------------------
    def _on_audio(self, indata, frames=None, time_info=None, status=None) -> None:
        block = np.array(indata, dtype=np.float32).reshape(len(indata), -1)[:, 0].copy()
        with self._cond:
            self._chunks.append(block)
            self._buffered += block.size
            self._written += block.size
            while self._buffered - self._chunks[0].size >= self._max_samples:
                self._buffered -= self._chunks.popleft().size
            self._cond.notify_all()
        for q in self._subscribers:
            try:
                q.put_nowait(block)
            except queue.Full:  # le consommateur est en retard : on perd ce bloc plutôt que de bloquer l'audio
                pass

    # ---- lecture pour les mesures --------------------------------------------
    def capture(self, sample_rate_hz: int, window_duration_ms: int) -> np.ndarray:
        """Les `window_duration_ms` derniers ms, une fois qu'autant de son neuf est arrivé."""
        needed = int(self._rate * window_duration_ms / 1000)
        timeout = window_duration_ms / 1000 * 5 + 3
        with self._cond:
            ok = self._cond.wait_for(lambda: self._written - self._last_capture_end >= needed, timeout)
            if not ok:
                raise MicrophoneError("Le micro ne fournit plus de son (périphérique débranché ou occupé ?).")
            self._last_capture_end = self._written
            data = np.concatenate(list(self._chunks)) if self._chunks else np.zeros(0, dtype=np.float32)
        return data[-needed:]

    # ---- sounddevice -----------------------------------------------------------
    def _sounddevice_stream(self, callback):
        sd = _import_sounddevice()
        return sd.InputStream(
            device=self._device, channels=1, samplerate=self._rate, dtype="float32",
            blocksize=int(self._rate * 0.1), callback=callback,
        )
