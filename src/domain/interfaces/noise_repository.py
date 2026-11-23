"""Contrat de persistance (appartient au domaine : aucun import Cassandra)."""
from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, datetime, timedelta

from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo


class RepositoryError(Exception):
    """Erreur de persistance, indépendante du driver utilisé."""


class PartialWriteError(RepositoryError):
    """La mesure a été écrite dans une table historique mais pas dans l'autre.

    L'écriture est idempotente (même clé primaire) : rappeler `save_measurement`
    avec `self.measurement` (received_at déjà fixé) répare l'incohérence.
    """

    def __init__(self, message: str, measurement: NoiseMeasurement, failed_table: str):
        super().__init__(message)
        self.measurement = measurement
        self.failed_table = failed_table


class NoiseRepository(ABC):
    @abstractmethod
    def save_sensor(self, sensor: SensorInfo) -> None:
        """Enregistre un capteur ; conserve first_seen s'il existe déjà."""

    @abstractmethod
    def update_sensor_activity(self, sensor_id: str, last_seen: datetime, last_noise_level: float) -> None: ...

    @abstractmethod
    def save_measurement(self, measurement: NoiseMeasurement) -> NoiseMeasurement:
        """Écrit dans les deux tables historiques et retourne la mesure avec received_at."""

    @abstractmethod
    def list_sensors(self) -> list[SensorInfo]: ...

    @abstractmethod
    def get_sensor_day(self, sensor_id: str, day: date, limit: int = 1000) -> list[NoiseMeasurement]: ...

    @abstractmethod
    def get_sensor_period(
        self, sensor_id: str, start: datetime, end: datetime, limit: int = 1000
    ) -> list[NoiseMeasurement]: ...

    @abstractmethod
    def get_time_bucket(self, bucket_start: datetime, limit: int = 1000) -> list[NoiseMeasurement]: ...

    @abstractmethod
    def get_period(self, start: datetime, end: datetime, limit: int = 1000) -> list[NoiseMeasurement]:
        """Mesures de tous les capteurs sur une période (plus récentes d'abord)."""

    @abstractmethod
    def get_latest(self, limit: int = 20, lookback: timedelta = timedelta(hours=6)) -> list[NoiseMeasurement]: ...
