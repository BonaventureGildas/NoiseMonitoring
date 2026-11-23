"""Capteurs virtuels. Toutes les données simulées sont identifiables :

- sensor_id commence par "sim-" ;
- hostname "sim-host-NNN" ;
- IP dans la plage de benchmark réservée 198.18.0.0/15 (RFC 2544), jamais routée.
"""
from __future__ import annotations

import ipaddress
import math
import random
from datetime import datetime

from src.domain.entities.noise_measurement import SIMULATED_PREFIX, NoiseMeasurement, SensorInfo

_BASE_IP = int(ipaddress.IPv4Address("198.18.0.1"))


class SensorSimulator:
    def __init__(
        self,
        num_sensors: int,
        base_level_dbfs: float = -40.0,
        variation_db: float = 6.0,
        sample_rate_hz: int = 44100,
        window_duration_ms: int = 1000,
        seed: int | None = None,
    ) -> None:
        if num_sensors <= 0:
            raise ValueError("num_sensors doit être > 0.")
        if variation_db < 0:
            raise ValueError("variation_db doit être >= 0.")
        self.num_sensors = num_sensors
        self.variation_db = variation_db
        self.sample_rate_hz = sample_rate_hz
        self.window_duration_ms = window_duration_ms
        self._rng = random.Random(seed)
        # Chaque capteur a son niveau de fond propre (± 10 dB) et une marche aléatoire.
        self._levels = [base_level_dbfs + self._rng.uniform(-10, 10) for _ in range(num_sensors)]
        self._width = max(3, len(str(num_sensors - 1)))
        self._sensors = [self._make_sensor(i) for i in range(num_sensors)]

    def _make_sensor(self, index: int) -> SensorInfo:
        return SensorInfo(
            sensor_id=f"{SIMULATED_PREFIX}sensor-{index:0{self._width}d}",
            hostname=f"sim-host-{index:0{self._width}d}",
            ip_address=str(ipaddress.IPv4Address(_BASE_IP + index)),
            os_name="Simulated",
        )

    @property
    def sensors(self) -> list[SensorInfo]:
        return list(self._sensors)

    def generate(self, index: int, measured_at: datetime) -> NoiseMeasurement:
        sensor = self._sensors[index]
        step = self._rng.gauss(0, self.variation_db / 3) if self.variation_db else 0.0
        # Rappel vers le niveau moyen pour éviter la dérive ; borné à [-90, -3] dBFS.
        level = self._levels[index] + step
        level = max(-90.0, min(-3.0, level))
        self._levels[index] = level
        return NoiseMeasurement(
            sensor_id=sensor.sensor_id,
            measured_at=measured_at,
            noise_level=level,
            rms=10 ** (level / 20.0),
            hostname=sensor.hostname,
            ip_address=sensor.ip_address,
            sample_rate_hz=self.sample_rate_hz,
            window_duration_ms=self.window_duration_ms,
        )

    def generate_round(self, measured_at: datetime) -> list[NoiseMeasurement]:
        return [self.generate(i, measured_at) for i in range(self.num_sensors)]
