"""Cas d'usage : historique d'un capteur (par défaut les dernières 24 h)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from src.application.services.noise_query_service import NoiseQueryService
from src.domain.entities.noise_measurement import NoiseMeasurement


class GetNoiseHistory:
    def __init__(self, service: NoiseQueryService) -> None:
        self._service = service

    def execute(
        self, sensor_id: str, start: datetime | None = None, end: datetime | None = None, limit: int = 50
    ) -> list[NoiseMeasurement]:
        if not sensor_id.strip():
            raise ValueError("sensor_id est obligatoire.")
        end = end or datetime.now(timezone.utc)
        start = start or end - timedelta(hours=24)
        return self._service.sensor_period(sensor_id.strip(), start, end, limit)
