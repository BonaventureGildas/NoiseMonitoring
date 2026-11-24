
"""Repository HTTP : transmet les mesures à l'API NoiseMonitoring."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo
from src.domain.interfaces.noise_repository import NoiseRepository, RepositoryError


class HttpNoiseRepository(NoiseRepository):
    """Adaptateur HTTP du contrat NoiseRepository."""

    def __init__(
        self,
        api_url: str,
        api_key: str,
        timeout: float = 15.0,
    ) -> None:
        self._api_url = api_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout

    def save_sensor(self, sensor: SensorInfo) -> None:
        # L'API enregistrera les informations du capteur
        # lors de la réception de sa première mesure.
        pass

    def update_sensor_activity(
        self,
        sensor_id: str,
        last_seen: datetime,
        last_noise_level: float,
    ) -> None:
        # L'API actualisera l'activité du capteur
        # au moment de l'enregistrement de chaque mesure.
        pass

    def save_measurement(
        self,
        measurement: NoiseMeasurement,
    ) -> NoiseMeasurement:

        payload = {
            "sensor_id": measurement.sensor_id,
            "hostname": measurement.hostname,
            "ip_address": measurement.ip_address,
            "os_name": "Windows",
            "measured_at": measurement.measured_at.isoformat(),
            "noise_level": measurement.noise_level,
            "rms": measurement.rms,
            "sample_rate_hz": measurement.sample_rate_hz,
            "window_duration_ms": measurement.window_duration_ms,
            "reading_id": str(measurement.reading_id),
        }

        request = Request(
            url=f"{self._api_url}/api/v1/measurements",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "x-api-key": self._api_key,
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=self._timeout) as response:
                result = json.loads(response.read().decode("utf-8"))

            return replace(
                measurement,
                reading_id=UUID(result["reading_id"]),
                received_at=datetime.fromisoformat(result["received_at"]),
            )

        except HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace").strip()
            detail = f" Détail : {error_body[:1000]}" if error_body else ""
            raise RepositoryError(
                f"Erreur HTTP {exc.code} lors de l'envoi de la mesure.{detail}"
            ) from exc

        except (URLError, TimeoutError, OSError) as exc:
            raise RepositoryError(
                f"API NoiseMonitoring inaccessible : {exc}"
            ) from exc

        except (KeyError, ValueError, json.JSONDecodeError) as exc:
            raise RepositoryError(
                "Réponse invalide de l'API NoiseMonitoring."
            ) from exc

    def list_sensors(self) -> list[SensorInfo]:
        raise NotImplementedError("Lecture réservée au serveur.")

    def get_sensor_day(
        self, sensor_id: str, day: date, limit: int = 1000
    ) -> list[NoiseMeasurement]:
        raise NotImplementedError("Lecture réservée au serveur.")

    def get_sensor_period(
        self, sensor_id: str, start: datetime, end: datetime, limit: int = 1000
    ) -> list[NoiseMeasurement]:
        raise NotImplementedError("Lecture réservée au serveur.")

    def get_time_bucket(
        self, bucket_start: datetime, limit: int = 1000
    ) -> list[NoiseMeasurement]:
        raise NotImplementedError("Lecture réservée au serveur.")

    def get_period(
        self, start: datetime, end: datetime, limit: int = 1000
    ) -> list[NoiseMeasurement]:
        raise NotImplementedError("Lecture réservée au serveur.")

    def get_latest(
        self, limit: int = 20, lookback: timedelta = timedelta(hours=6)
    ) -> list[NoiseMeasurement]:
        raise NotImplementedError("Lecture réservée au serveur.")
