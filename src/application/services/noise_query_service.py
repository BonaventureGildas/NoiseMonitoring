"""Lecture : dernières mesures et historique."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo
from src.domain.interfaces.noise_repository import NoiseRepository


class NoiseQueryService:
    def __init__(self, repository: NoiseRepository) -> None:
        self._repo = repository

    def latest(self, limit: int = 20, lookback: timedelta = timedelta(hours=6)) -> list[NoiseMeasurement]:
        if limit <= 0:
            raise ValueError("limit doit être > 0.")
        return self._repo.get_latest(limit, lookback)

    def sensors(self) -> list[SensorInfo]:
        return sorted(self._repo.list_sensors(), key=lambda s: s.sensor_id)

    def sensor_day(self, sensor_id: str, day: date, limit: int = 100) -> list[NoiseMeasurement]:
        return self._repo.get_sensor_day(sensor_id, day, limit)

    def sensor_period(self, sensor_id: str, start: datetime, end: datetime, limit: int = 1000) -> list[NoiseMeasurement]:
        return self._repo.get_sensor_period(sensor_id, start, end, limit)
