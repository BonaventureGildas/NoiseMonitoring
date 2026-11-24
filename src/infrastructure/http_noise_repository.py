"""Repository HTTP : transmet les mesures à l'API NoiseMonitoring."""

from __future__ import annotations

import http.client
import json
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timedelta
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo
from src.domain.interfaces.noise_repository import NoiseRepository, RepositoryError

USER_AGENT = "NoiseMonitoring-client"


class ApiHttpError(RepositoryError):
    """Le serveur a répondu par une erreur HTTP."""

    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class ApiAuthError(ApiHttpError):
    """Clé API refusée (HTTP 401/403) : inutile de réessayer avec la même clé."""


class ApiUnreachableError(RepositoryError):
    """Serveur injoignable : Internet coupé, DNS, délai dépassé, serveur en veille."""


class HttpNoiseRepository(NoiseRepository):
    """Adaptateur HTTP du contrat NoiseRepository."""

    def __init__(
        self,
        api_url: str,
        api_key: str,
        timeout: float = 15.0,
        poll_interval_s: float = 3.0,
    ) -> None:
        self._api_url = api_url.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._poll_interval_s = poll_interval_s

    # ---- disponibilité du serveur ------------------------------------------
    def check_health(self, timeout: float = 15.0) -> bool:
        """True si GET /health répond 200. Ne lève jamais d'exception."""
        request = Request(
            f"{self._api_url}/health",
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.status == 200
        except (HTTPError, URLError, TimeoutError, OSError, http.client.HTTPException):
            return False

    def wait_until_ready(
        self,
        max_wait_s: float = 120.0,
        on_wait: Callable[[int], None] | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> bool:
        """Attend que le serveur réponde (un serveur Render gratuit peut dormir ~1 minute)."""
        deadline = clock() + max_wait_s
        attempt = 0
        while True:
            if self.check_health():
                return True
            attempt += 1
            if clock() >= deadline:
                return False
            if on_wait:
                on_wait(attempt)
            sleep(self._poll_interval_s)

    # ---- contrat NoiseRepository -------------------------------------------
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
                "User-Agent": USER_AGENT,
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
<<<<<<< HEAD
            if exc.code in (401, 403):
                raise ApiAuthError(
                    f"Clé d'accès refusée par le serveur (HTTP {exc.code}).", exc.code
                ) from exc
            raise ApiHttpError(
                f"Erreur HTTP {exc.code} lors de l'envoi de la mesure{_detail(exc)}.", exc.code
=======
            error_body = exc.read().decode("utf-8", errors="replace").strip()
            detail = f" Détail : {error_body[:1000]}" if error_body else ""
            raise RepositoryError(
                f"Erreur HTTP {exc.code} lors de l'envoi de la mesure.{detail}"
>>>>>>> 5916eddea87c67a399ccc464159543c4d81c46ee
            ) from exc

        except (URLError, TimeoutError, OSError, http.client.HTTPException) as exc:
            raise ApiUnreachableError(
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


def _detail(exc: HTTPError) -> str:
    """Début du message d'erreur du serveur (sans jamais inclure d'en-têtes ni de clé)."""
    try:
        text = exc.read().decode("utf-8", errors="replace").strip()
    except Exception:
        return ""
    return f" : {text[:200]}" if text else ""
