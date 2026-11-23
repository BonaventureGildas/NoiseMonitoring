"""Orchestration : capture -> mesure métier -> repository ; et simulation multi-capteurs."""
from __future__ import annotations

import logging
import statistics
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from threading import Event

import numpy as np

from src.capture.audio_processor import InvalidAudioError, analyze
from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo
from src.domain.interfaces.noise_repository import NoiseRepository, RepositoryError

log = logging.getLogger(__name__)
CaptureFn = Callable[[int, int], np.ndarray]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class NoiseCollectionService:
    """Collecte réelle : un capteur (cet ordinateur)."""

    def __init__(
        self,
        repository: NoiseRepository,
        sensor: SensorInfo,
        capture: CaptureFn,
        sample_rate_hz: int = 44100,
        window_duration_ms: int = 1000,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._repo, self._sensor, self._capture = repository, sensor, capture
        self.sample_rate_hz, self.window_duration_ms, self._clock = sample_rate_hz, window_duration_ms, clock

    def register_sensor(self) -> None:
        self._repo.save_sensor(self._sensor)

    def collect_once(self) -> NoiseMeasurement:
        measured_at = self._clock()  # début de la fenêtre audio
        samples = self._capture(self.sample_rate_hz, self.window_duration_ms)
        level = analyze(samples)
        measurement = NoiseMeasurement(
            sensor_id=self._sensor.sensor_id, measured_at=measured_at, noise_level=level.noise_level,
            rms=level.rms, hostname=self._sensor.hostname, ip_address=self._sensor.ip_address,
            sample_rate_hz=self.sample_rate_hz, window_duration_ms=self.window_duration_ms,
        )
        saved = self._repo.save_measurement(measurement)
        self._repo.update_sensor_activity(self._sensor.sensor_id, saved.measured_at, saved.noise_level)
        return saved

    def run(
        self,
        duration_s: float | None = None,
        max_measurements: int | None = None,
        stop_event: Event | None = None,
        on_measurement: Callable[[NoiseMeasurement], None] | None = None,
        on_error: Callable[[Exception], None] | None = None,
    ) -> int:
        """Boucle de collecte ; retourne le nombre de mesures enregistrées."""
        deadline = time.monotonic() + duration_s if duration_s else None
        count = 0
        while not (stop_event and stop_event.is_set()):
            if deadline and time.monotonic() >= deadline:
                break
            if max_measurements and count >= max_measurements:
                break
            try:
                saved = self.collect_once()
            except (RepositoryError, InvalidAudioError) as exc:  # panne réseau ou fenêtre audio invalide : on continue
                log.error("Mesure non enregistrée : %s", exc)
                if on_error:
                    on_error(exc)
                time.sleep(1)
                continue
            count += 1
            if on_measurement:
                on_measurement(saved)
        return count


def summarize(values: list[float]) -> dict[str, float | None]:
    if not values:
        return {"mean": None, "min": None, "max": None, "p95": None}
    ordered = sorted(values)
    return {
        "mean": statistics.fmean(ordered),
        "min": ordered[0],
        "max": ordered[-1],
        "p95": ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))],
    }


@dataclass
class SimulationStats:
    sensors: int
    generated: int = 0
    succeeded: int = 0
    failed: int = 0
    duration_s: float = 0.0
    latencies_ms: list[float] = field(default_factory=list)
    delays_ms: list[float] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def throughput(self) -> float:
        """Mesures/s réellement mesurées (1 mesure = 2 INSERT, une par table)."""
        return self.succeeded / self.duration_s if self.duration_s > 0 else 0.0


class SimulationService:
    """Écrit les mesures de capteurs virtuels, en parallèle (le driver est thread-safe)."""

    def __init__(self, repository: NoiseRepository, simulator, clock: Callable[[], datetime] = _utc_now,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._repo, self._sim, self._clock, self._sleep = repository, simulator, clock, sleep

    def run(self, rounds: int, interval_s: float = 0.0, workers: int = 8,
            on_round: Callable[[int, SimulationStats], None] | None = None) -> SimulationStats:
        stats = SimulationStats(sensors=self._sim.num_sensors)
        last: dict[str, NoiseMeasurement] = {}

        def write(m: NoiseMeasurement) -> None:
            t0 = time.perf_counter()
            try:
                saved = self._repo.save_measurement(m)
            except RepositoryError as exc:
                stats.failed += 1  # GIL : incrément suffisamment sûr pour un compteur de démo
                if len(stats.errors) < 10:
                    stats.errors.append(str(exc))
                return
            stats.latencies_ms.append((time.perf_counter() - t0) * 1000)
            stats.delays_ms.append(saved.transmission_delay_ms or 0.0)
            stats.succeeded += 1
            last[saved.sensor_id] = saved

        with ThreadPoolExecutor(max_workers=workers) as pool:
            list(pool.map(self._repo.save_sensor, self._sim.sensors))
            start = time.perf_counter()
            for n in range(rounds):
                batch = self._sim.generate_round(self._clock())
                stats.generated += len(batch)
                list(pool.map(write, batch))
                if on_round:
                    on_round(n + 1, stats)
                if interval_s and n < rounds - 1:
                    self._sleep(interval_s)
            stats.duration_s = time.perf_counter() - start
            # Activité des capteurs : une mise à jour par capteur à la fin (pas à chaque mesure).
            list(pool.map(lambda m: self._repo.update_sensor_activity(m.sensor_id, m.measured_at, m.noise_level),
                          last.values()))
        return stats
