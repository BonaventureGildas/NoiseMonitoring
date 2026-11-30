from datetime import datetime, timedelta, timezone
from uuid import uuid4

import numpy as np
import pytest

from src.application.services.noise_collection_service import (
    NoiseCollectionService, SimulationService, summarize)
from src.application.services.noise_query_service import NoiseQueryService
from src.application.use_cases.get_noise_history import GetNoiseHistory
from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo
from src.domain.interfaces.noise_repository import PartialWriteError, RepositoryError
from src.infrastructure.database.cassandra_noise_repository import CassandraNoiseRepository
from src.infrastructure.database.schema_manager import apply_statements, load_schema, parse_schema, plan_statements
from src.infrastructure.simulation.sensor_simulator import SensorSimulator
from tests.fakes import FakePrepared, FakeSession, Row

T = datetime(2026, 11, 23, 12, 47, 31, tzinfo=timezone.utc)
NOW = T + timedelta(milliseconds=120)


def measurement(**kw):
    base = dict(sensor_id="pc-1", measured_at=T, noise_level=-30.0, rms=0.03, hostname="h",
                ip_address="10.0.0.2", sample_rate_hz=44100, window_duration_ms=1000)
    base.update(kw)
    return NoiseMeasurement(**base)


@pytest.fixture
def session():
    return FakeSession()


@pytest.fixture
def repo(session):
    return CassandraNoiseRepository(session, clock=lambda: NOW)


# ---- repository -------------------------------------------------------
def test_save_writes_both_tables_with_keys_and_received_at(repo, session):
    saved = repo.save_measurement(measurement())
    assert saved.received_at == NOW and saved.transmission_delay_ms == pytest.approx(120)
    tables = dict(session.inserts)
    assert set(tables) == {"noise_by_sensor_day", "noise_by_time_bucket"}
    sensor_day, bucket = tables["noise_by_sensor_day"], tables["noise_by_time_bucket"]
    assert sensor_day[0] == "pc-1" and str(sensor_day[1]) == "2026-11-23"
    assert str(bucket[0]) == "2026-11-23" and bucket[1] == datetime(2026, 11, 23, 12, 40, tzinfo=timezone.utc)
    assert sensor_day[2:] == bucket[3:] or sensor_day[2] == bucket[2]  # même mesure dans les deux tables


def test_received_at_preserved_on_repair(repo):
    m = measurement(received_at=T + timedelta(seconds=1))
    assert repo.save_measurement(m).received_at == T + timedelta(seconds=1)


def test_one_table_failure_is_retried(repo, session):
    session.fail_tables["noise_by_time_bucket"] = 1
    repo.save_measurement(measurement())
    assert len(session.inserts) == 2


def test_partial_write_detected(repo, session):
    session.fail_tables["noise_by_time_bucket"] = 2
    with pytest.raises(PartialWriteError) as exc:
        repo.save_measurement(measurement())
    assert exc.value.failed_table == "noise_by_time_bucket" and exc.value.measurement.received_at == NOW
    session.fail_tables.clear()  # réparation idempotente
    repo.save_measurement(exc.value.measurement)
    assert {t for t, _ in session.inserts} == {"noise_by_sensor_day", "noise_by_time_bucket"}


def test_total_failure_raises_repository_error(repo, session):
    session.fail_tables.update({"noise_by_sensor_day": 2, "noise_by_time_bucket": 2})
    with pytest.raises(RepositoryError) as exc:
        repo.save_measurement(measurement())
    assert not isinstance(exc.value, PartialWriteError)


def _row(sensor="pc-1", at=T):
    naive = at.replace(tzinfo=None)  # le driver renvoie des datetimes naïfs UTC
    return Row(sensor, naive, uuid4(), -30.0, 0.03, "h", "10.0.0.2", naive, 44100, 1000)


def test_read_maps_rows_to_utc_entities(repo, session):
    session.rows = [_row()]
    [m] = repo.get_sensor_day("pc-1", T.date())
    assert m.measured_at == T and m.measured_at.tzinfo is not None and m.sensor_id == "pc-1"


def test_incomplete_legacy_rows_skipped(repo, session):
    legacy = _row()._replace(sample_rate_hz=None)
    session.rows = [legacy, _row()]
    assert len(repo.get_sensor_day("pc-1", T.date())) == 1


def test_period_queries_one_partition_per_bucket_and_limit(repo, session):
    session.rows = [_row()]
    out = repo.get_period(T - timedelta(minutes=25), T, limit=2)
    assert len(out) == 2  # limite respectée même si plusieurs tranches répondent
    assert all("ALLOW FILTERING" not in q for q, _ in session.executed)


def test_sensor_period_spans_days(repo, session):
    session.rows = []
    repo.get_sensor_period("pc-1", T - timedelta(days=2), T)
    assert len(session.executed) == 3


def test_read_error_wrapped():
    class Boom(FakeSession):
        def execute(self, *a, **k):
            raise RuntimeError("timeout")
    with pytest.raises(RepositoryError):
        CassandraNoiseRepository(Boom()).get_time_bucket(T)


def test_save_sensor_keeps_first_seen(session):
    earlier = datetime(2026, 1, 1)
    session.rows = [type("R", (), {"first_seen": earlier})()]
    repo = CassandraNoiseRepository(session, clock=lambda: NOW)
    repo.save_sensor(SensorInfo("pc-1", "h", "10.0.0.2", "Windows 11"))
    params = next(p for t, p in session.inserts if t == "sensors_by_id")
    assert params[4] == earlier.replace(tzinfo=timezone.utc)


# ---- schéma -----------------------------------------------------------
def test_schema_file_matches_spec():
    tables = {t.name: t for t in load_schema()}
    assert set(tables) == {"sensors_by_id", "noise_by_sensor_day", "noise_by_time_bucket", "voice_notes_by_sensor_day", "voice_audio_by_note"}
    for name in ("noise_by_sensor_day", "noise_by_time_bucket"):
        assert {"received_at", "sample_rate_hz", "window_duration_ms"} <= set(tables[name].columns)
    assert "ALLOW FILTERING" not in open(__import__("src.infrastructure.database.schema_manager", fromlist=["x"]).SCHEMA_FILE).read().upper().replace("ALLOW FILTERING.", "")


def test_schema_plan_creates_missing_and_alters_columns():
    class S:
        def __init__(self, tables, cols):
            self.tables, self.cols = tables, cols
            self.run = []

        def execute(self, q, params=(), timeout=None):
            if "system_schema.tables" in q:
                return [type("R", (), {"table_name": t}) for t in self.tables]
            if "system_schema.columns" in q:
                return [type("R", (), {"column_name": c}) for c in self.cols[params[1]]]
            self.run.append(q)

    old_cols = {"noise_by_sensor_day": ["sensor_id", "day", "measured_at", "reading_id", "noise_level", "rms",
                                        "hostname", "ip_address"]}
    s = S(["noise_by_sensor_day"], old_cols)
    plan = plan_statements(s, "noise_monitoring")
    assert sum(p.startswith("CREATE TABLE") for p in plan) == 4
    assert "ALTER TABLE noise_by_sensor_day ADD received_at timestamp;" in plan
    assert "ALTER TABLE noise_by_sensor_day ADD sample_rate_hz int;" in plan
    assert not any("DROP" in p.upper() for p in plan)
    apply_statements(s, plan)
    assert s.run == plan


def test_parse_schema_ignores_comments():
    assert len(parse_schema("-- x\nCREATE TABLE IF NOT EXISTS t (\n a TEXT,\n PRIMARY KEY (a)\n);")) == 1


# ---- services ---------------------------------------------------------
class MemoryRepo:
    """Repository en mémoire respectant le contrat du domaine."""

    def __init__(self):
        self.saved, self.sensors, self.activity = [], [], {}

    def save_sensor(self, s): self.sensors.append(s)
    def update_sensor_activity(self, sid, at, lvl): self.activity[sid] = (at, lvl)
    def list_sensors(self): return self.sensors

    def save_measurement(self, m):
        from dataclasses import replace
        saved = replace(m, received_at=m.measured_at + timedelta(milliseconds=5))
        self.saved.append(saved)
        return saved

    def get_sensor_day(self, *a, **k): return self.saved
    def get_sensor_period(self, sid, start, end, limit=1000): return [m for m in self.saved if m.sensor_id == sid][:limit]
    def get_time_bucket(self, *a, **k): return self.saved
    def get_period(self, *a, **k): return self.saved
    def get_latest(self, limit=20, lookback=None): return self.saved[:limit]


SENSOR = SensorInfo("pc-1", "h", "10.0.0.2", "Windows 11")


def test_collection_service_builds_measurement_from_samples():
    repo = MemoryRepo()
    svc = NoiseCollectionService(repo, SENSOR, lambda sr, ms: np.full(sr * ms // 1000, 0.1, dtype="float32"),
                                 sample_rate_hz=8000, window_duration_ms=500, clock=lambda: T)
    m = svc.collect_once()
    assert m.rms == pytest.approx(0.1, rel=1e-5) and m.noise_level == pytest.approx(-20, abs=0.01)
    assert (m.sample_rate_hz, m.window_duration_ms, m.sensor_id) == (8000, 500, "pc-1")
    assert repo.activity["pc-1"][1] == m.noise_level and m.transmission_delay_ms == pytest.approx(5)


def test_collection_run_survives_repository_errors():
    class Flaky(MemoryRepo):
        calls = 0

        def save_measurement(self, m):
            Flaky.calls += 1
            if Flaky.calls == 1:
                raise RepositoryError("réseau")
            return super().save_measurement(m)

    errors = []
    svc = NoiseCollectionService(Flaky(), SENSOR, lambda sr, ms: np.ones(10) * 0.1)
    import src.application.services.noise_collection_service as mod
    mod.time.sleep = lambda s: None  # évite l'attente de 1 s
    assert svc.run(max_measurements=2, on_error=errors.append) == 2 and len(errors) == 1


def test_simulation_service_counts_and_flags_failures():
    repo = MemoryRepo()
    stats = SimulationService(repo, SensorSimulator(4, seed=1)).run(rounds=3, workers=2)
    assert (stats.generated, stats.succeeded, stats.failed) == (12, 12, 0)
    assert len(repo.sensors) == 4 and len(repo.activity) == 4 and stats.throughput > 0

    class Failing(MemoryRepo):
        def save_measurement(self, m): raise RepositoryError("down")
    stats = SimulationService(Failing(), SensorSimulator(2)).run(rounds=2)
    assert (stats.succeeded, stats.failed) == (0, 4) and stats.errors


def test_query_services():
    repo = MemoryRepo()
    repo.save_measurement(measurement())
    q = NoiseQueryService(repo)
    assert len(q.latest(5)) == 1
    with pytest.raises(ValueError):
        q.latest(0)
    assert len(GetNoiseHistory(q).execute("pc-1")) == 1
    with pytest.raises(ValueError):
        GetNoiseHistory(q).execute("  ")


def test_summarize_empty_and_values():
    assert summarize([])["mean"] is None
    s = summarize([1.0, 2.0, 3.0])
    assert (s["min"], s["max"], s["mean"]) == (1.0, 3.0, 2.0)


# ---- intégration (Astra réel, exclue par défaut) -----------------------
@pytest.mark.integration
def test_astra_roundtrip():
    from dotenv import load_dotenv
    load_dotenv()
    from src.bootstrap import open_repository
    _, real = open_repository()
    m = real.save_measurement(measurement(sensor_id="sim-integration-test", measured_at=datetime.now(timezone.utc)))
    got = real.get_sensor_day(m.sensor_id, m.measured_at.date(), 50)
    assert any(x.reading_id == m.reading_id for x in got)
