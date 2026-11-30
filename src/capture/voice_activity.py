"""Détection de parole par énergie : découpe le flux audio en "énoncés" candidats.

Principe : on suit le bruit de fond (plancher en dBFS, mis à jour seulement quand rien ne se passe).
Un énoncé commence quand le niveau dépasse le plancher de `start_margin_db` pendant quelques blocs,
et se termine après un silence ou une durée maximale. Cette détection ne distingue pas la voix d'un
autre bruit fort : c'est la transcription qui écarte ce qui ne contient aucun mot.
"""
from __future__ import annotations

from collections import deque

import numpy as np

from src.capture.audio_processor import compute_rms, rms_to_dbfs

MIN_START_DBFS = -75.0  # en dessous, c'est le bruit électronique du micro


class VoiceDetector:
    def __init__(
        self,
        block_ms: int = 100,
        start_margin_db: float = 10.0,
        stop_margin_db: float = 6.0,
        start_blocks: int = 3,
        stop_blocks: int = 8,
        preroll_blocks: int = 4,
        max_blocks: int = 300,
        min_blocks: int = 5,
        floor_init_blocks: int = 10,
    ) -> None:
        self.block_ms = block_ms
        self._start_margin = start_margin_db
        self._stop_margin = stop_margin_db
        self._start_blocks = start_blocks
        self._stop_blocks = stop_blocks
        self._max_blocks = max_blocks
        self._min_blocks = min_blocks
        self._floor_init_blocks = floor_init_blocks
        self._preroll: deque[np.ndarray] = deque(maxlen=preroll_blocks + start_blocks)
        self._init_levels: list[float] = []
        self.floor_dbfs: float | None = None
        self._loud_run = 0
        self._speaking = False
        self._blocks: list[np.ndarray] = []
        self._quiet_run = 0

    @property
    def speaking(self) -> bool:
        return self._speaking

    def feed(self, block: np.ndarray) -> np.ndarray | None:
        """Traite un bloc de `block_ms` ms. Retourne l'audio d'un énoncé terminé, sinon None."""
        level = rms_to_dbfs(compute_rms(block))
        if self.floor_dbfs is None:  # calibration du bruit de fond (premières secondes)
            self._init_levels.append(level)
            if len(self._init_levels) >= self._floor_init_blocks:
                self.floor_dbfs = float(np.median(self._init_levels))
            return None
        if not self._speaking:
            self._preroll.append(block)
            if level > self.floor_dbfs + self._start_margin and level > MIN_START_DBFS:
                self._loud_run += 1
            else:
                self._loud_run = 0
                self.floor_dbfs = 0.98 * self.floor_dbfs + 0.02 * level
            if self._loud_run >= self._start_blocks:
                self._speaking = True
                self._blocks = list(self._preroll)
                self._quiet_run = 0
            return None
        self._blocks.append(block)
        self._quiet_run = self._quiet_run + 1 if level < self.floor_dbfs + self._stop_margin else 0
        if self._quiet_run >= self._stop_blocks or len(self._blocks) >= self._max_blocks:
            return self._finish()
        return None

    def _finish(self) -> np.ndarray | None:
        voiced = len(self._blocks) - self._quiet_run
        audio = np.concatenate(self._blocks) if voiced >= self._min_blocks else None
        self._speaking = False
        self._blocks = []
        self._preroll.clear()
        self._loud_run = 0
        self._quiet_run = 0
        return audio
