"""Implémentation Cassandra / Astra DB du NoiseRepository.

Reçoit une `session` déjà ouverte (cassandra_connection.py) : aucune reconnexion
par insertion. Les requêtes sont préparées une seule fois.

Cohérence entre les deux tables historiques : les deux INSERT sont lancés en
parallèle (execute_async) mais NE sont PAS atomiques. Si l'un échoue, il est
retenté une fois ; en cas de nouvel échec, PartialWriteError (avec la mesure et
la table en défaut) est levée. Les INSERT étant idempotents (même clé primaire),
rappeler save_measurement avec l'exception.measurement répare l'incohérence.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo
from src.domain.interfaces.noise_repository import NoiseRepository, PartialWriteError, RepositoryError
from src.domain.time_buckets import bucket_start_of, buckets_between, day_of, days_between, to_utc

log = logging.getLogger(__name__)

_COLS = (
    "measured_at, reading_id, noise_level, rms, hostname, ip_address, "
    "received_at, sample_rate_hz, window_duration_ms"
)
_SENSOR_TABLE = "noise_by_sensor_day"
_BUCKET_TABLE = "noise_by_time_bucket"


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime | None) -> datetime | None:
    # Le driver renvoie des datetimes naïfs exprimés en UTC.
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _as_date(value) -> date:
    return value if isinstance(value, date) else value.date()  # cassandra.util.Date a .date()


class CassandraNoiseRepository(NoiseRepository):
    def __init__(self, session, clock: Callable[[], datetime] = _utc_now) -> None:
        self._session = session
        self._clock = clock
        p = session.prepare
        self._ins_sensor_day = p(
            f"INSERT INTO {_SENSOR_TABLE} (sensor_id, day, {_COLS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        self._ins_bucket = p(
            f"INSERT INTO {_BUCKET_TABLE} (day, bucket_start, sensor_id, {_COLS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
        )
        self._sel_sensor_first = p("SELECT first_seen FROM sensors_by_id WHERE sensor_id = ?")
        self._ins_sensor = p(
            "INSERT INTO sensors_by_id (sensor_id, hostname, ip_address, os_name, first_seen, last_seen, "
            "last_noise_level) VALUES (?, ?, ?, ?, ?, ?, ?)"
        )
        self._upd_activity = p("UPDATE sensors_by_id SET last_seen = ?, last_noise_level = ? WHERE sensor_id = ?")
        self._sel_sensors = p(
            "SELECT sensor_id, hostname, ip_address, os_name, first_seen, last_seen, last_noise_level FROM sensors_by_id"
        )
        self._sel_sensor_range = p(
            f"SELECT sensor_id, {_COLS} FROM {_SENSOR_TABLE} "
            "WHERE sensor_id = ? AND day = ? AND measured_at >= ? AND measured_at <= ? LIMIT ?"
        )
        self._sel_bucket_range = p(
            f"SELECT sensor_id, {_COLS} FROM {_BUCKET_TABLE} "
            "WHERE day = ? AND bucket_start = ? AND measured_at >= ? AND measured_at <= ? LIMIT ?"
        )

    # ---- capteurs -------------------------------------------------------
    def save_sensor(self, sensor: SensorInfo) -> None:
        try:
            rows = list(self._session.execute(self._sel_sensor_first, (sensor.sensor_id,)))
            existing = _as_utc(rows[0].first_seen) if rows else None
            now = self._clock()
            self._session.execute(
                self._ins_sensor,
                (
                    sensor.sensor_id, sensor.hostname, sensor.ip_address, sensor.os_name,
                    existing or sensor.first_seen or now, sensor.last_seen or now, sensor.last_noise_level,
                ),
            )
        except Exception as exc:
            raise RepositoryError(f"Échec d'enregistrement du capteur {sensor.sensor_id} : {exc}") from exc

    def update_sensor_activity(self, sensor_id: str, last_seen: datetime, last_noise_level: float) -> None:
        try:
            self._session.execute(self._upd_activity, (to_utc(last_seen), last_noise_level, sensor_id))
        except Exception as exc:
            raise RepositoryError(f"Échec de mise à jour du capteur {sensor_id} : {exc}") from exc

    def list_sensors(self) -> list[SensorInfo]:
        try:
            rows = list(self._session.execute(self._sel_sensors))
        except Exception as exc:
            raise RepositoryError(f"Lecture des capteurs impossible : {exc}") from exc
        return [
            SensorInfo(
                r.sensor_id, r.hostname or "", str(r.ip_address or ""), r.os_name or "",
                _as_utc(r.first_seen), _as_utc(r.last_seen), r.last_noise_level,
            )
            for r in rows
        ]

    # ---- écriture -------------------------------------------------------
    def save_measurement(self, m: NoiseMeasurement) -> NoiseMeasurement:
        # received_at : fixé ici, au plus près de l'insertion (conservé si déjà présent = réparation).
        saved = m if m.received_at is not None else _with_received_at(m, self._clock())
        day, bucket = day_of(saved.measured_at), bucket_start_of(saved.measured_at)
        values = (
            saved.measured_at, saved.reading_id, saved.noise_level, saved.rms, saved.hostname,
            saved.ip_address, saved.received_at, saved.sample_rate_hz, saved.window_duration_ms,
        )
        writes = {
            _SENSOR_TABLE: (self._ins_sensor_day, (saved.sensor_id, day, *values)),
            _BUCKET_TABLE: (self._ins_bucket, (day, bucket, saved.sensor_id, *values)),
        }
        futures = {name: self._session.execute_async(stmt, params) for name, (stmt, params) in writes.items()}
        failed: dict[str, Exception] = {}
        for name, future in futures.items():
            try:
                future.result()
            except Exception as exc:
                failed[name] = exc
        for name in list(failed):  # un seul retry : l'INSERT est idempotent
            stmt, params = writes[name]
            try:
                self._session.execute(stmt, params)
                del failed[name]
            except Exception as exc:
                failed[name] = exc
        if len(failed) == 2:
            raise RepositoryError(f"Écriture impossible dans les deux tables : {next(iter(failed.values()))}")
        if failed:
            name, exc = next(iter(failed.items()))
            log.error("Écriture partielle reading_id=%s, table en défaut=%s : %s", saved.reading_id, name, exc)
            raise PartialWriteError(f"Écriture partielle, échec sur {name} : {exc}", saved, name)
        return saved

    # ---- lecture --------------------------------------------------------
    def get_sensor_day(self, sensor_id: str, day: date, limit: int = 1000) -> list[NoiseMeasurement]:
        start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        return self.get_sensor_period(sensor_id, start, start + timedelta(days=1) - timedelta(milliseconds=1), limit)

    def get_sensor_period(self, sensor_id: str, start: datetime, end: datetime, limit: int = 1000) -> list[NoiseMeasurement]:
        out: list[NoiseMeasurement] = []
        start, end = to_utc(start), to_utc(end)
        for day in days_between(start, end):  # du plus récent au plus ancien
            if len(out) >= limit:
                break
            out += self._query(self._sel_sensor_range, (sensor_id, day, start, end, limit - len(out)), sensor_id)
        return out

    def get_time_bucket(self, bucket_start: datetime, limit: int = 1000) -> list[NoiseMeasurement]:
        bucket = bucket_start_of(bucket_start)
        return self._query(
            self._sel_bucket_range, (day_of(bucket), bucket, bucket, bucket + timedelta(minutes=10), limit), None
        )

    def get_period(self, start: datetime, end: datetime, limit: int = 1000) -> list[NoiseMeasurement]:
        out: list[NoiseMeasurement] = []
        start, end = to_utc(start), to_utc(end)
        for bucket in buckets_between(start, end):  # tranche la plus récente d'abord
            if len(out) >= limit:
                break
            out += self._query(
                self._sel_bucket_range, (day_of(bucket), bucket, start, end, limit - len(out)), None
            )
        return out

    def get_latest(self, limit: int = 20, lookback: timedelta = timedelta(hours=6)) -> list[NoiseMeasurement]:
        now = self._clock()
        return self.get_period(now - lookback, now, limit)

    def _query(self, statement, params: tuple, fixed_sensor_id: str | None) -> list[NoiseMeasurement]:
        try:
            rows = list(self._session.execute(statement, params))
        except Exception as exc:
            raise RepositoryError(f"Lecture Cassandra impossible : {exc}") from exc
        result = []
        for r in rows:
            try:
                result.append(
                    NoiseMeasurement(
                        sensor_id=r.sensor_id, measured_at=_as_utc(r.measured_at), noise_level=r.noise_level,
                        rms=r.rms, hostname=r.hostname, ip_address=str(r.ip_address),
                        sample_rate_hz=r.sample_rate_hz, window_duration_ms=r.window_duration_ms,
                        reading_id=r.reading_id, received_at=_as_utc(r.received_at),
                    )
                )
            except (ValueError, TypeError) as exc:  # ligne ancienne incomplète (colonnes ajoutées après coup)
                log.warning("Ligne ignorée (données incomplètes) : %s", exc)
        return result


def _with_received_at(m: NoiseMeasurement, received_at: datetime) -> NoiseMeasurement:
    from dataclasses import replace

    return replace(m, received_at=received_at)
