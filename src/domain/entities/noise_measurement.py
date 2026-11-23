"""Entités métier. Indépendantes de Cassandra."""
from __future__ import annotations

import ipaddress
import math
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID, uuid4

from src.domain.time_buckets import to_utc

SIMULATED_PREFIX = "sim-"


@dataclass(frozen=True, slots=True)
class NoiseMeasurement:
    """Une mesure sonore.

    `noise_level` est un niveau RELATIF en dBFS (0 = pleine échelle numérique),
    pas un niveau acoustique calibré en dB SPL.
    `received_at` est None tant que la mesure n'a pas été reçue/persistée : il est
    fixé par le repository, au plus près de l'insertion.
    """

    sensor_id: str
    measured_at: datetime
    noise_level: float
    rms: float
    hostname: str
    ip_address: str
    sample_rate_hz: int
    window_duration_ms: int
    reading_id: UUID = field(default_factory=uuid4)
    received_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.sensor_id or not self.sensor_id.strip():
            raise ValueError("sensor_id est obligatoire.")
        if not self.hostname:
            raise ValueError("hostname est obligatoire.")
        if not math.isfinite(self.noise_level):
            raise ValueError("noise_level doit être fini.")
        if not math.isfinite(self.rms) or self.rms < 0:
            raise ValueError("rms doit être fini et >= 0.")
        if self.sample_rate_hz <= 0:
            raise ValueError("sample_rate_hz doit être > 0.")
        if self.window_duration_ms <= 0:
            raise ValueError("window_duration_ms doit être > 0.")
        try:
            ipaddress.ip_address(self.ip_address)
        except ValueError as exc:
            raise ValueError(f"ip_address invalide : {self.ip_address!r}") from exc
        # Normalisation en UTC (lève ValueError si la date est naïve).
        object.__setattr__(self, "measured_at", to_utc(self.measured_at))
        if self.received_at is not None:
            object.__setattr__(self, "received_at", to_utc(self.received_at))

    @property
    def is_simulated(self) -> bool:
        return self.sensor_id.startswith(SIMULATED_PREFIX)

    @property
    def transmission_delay_ms(self) -> float | None:
        """Délai estimé measured_at -> received_at (dépend de la synchro des horloges)."""
        if self.received_at is None:
            return None
        return (self.received_at - self.measured_at).total_seconds() * 1000.0


@dataclass(slots=True)
class SensorInfo:
    """Un ordinateur capteur (réel ou simulé)."""

    sensor_id: str
    hostname: str
    ip_address: str
    os_name: str
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    last_noise_level: float | None = None

    @property
    def is_simulated(self) -> bool:
        return self.sensor_id.startswith(SIMULATED_PREFIX)
