"""Cas d'usage : lancer une collecte (micro réel)."""
from __future__ import annotations

from src.application.services.noise_collection_service import NoiseCollectionService


class CollectNoise:
    def __init__(self, service: NoiseCollectionService) -> None:
        self._service = service

    def execute(self, duration_s: float | None = None, max_measurements: int | None = None, **callbacks) -> int:
        self._service.register_sensor()
        return self._service.run(duration_s=duration_s, max_measurements=max_measurements, **callbacks)
