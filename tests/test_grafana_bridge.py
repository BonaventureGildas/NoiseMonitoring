import json
import threading
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from urllib.request import urlopen

from src.domain.entities.noise_measurement import NoiseMeasurement, SensorInfo
from src.presentation.grafana_bridge import build_measurements, make_handler, resolve_sensor
from tests.test_repository_and_services import MemoryRepo

NOW = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)


def _m(sensor, offset_s, level):
    return NoiseMeasurement(sensor, NOW - timedelta(seconds=offset_s), level, 0.01, "h", "10.0.0.1", 44100, 1000)


def _repo():
    repo = MemoryRepo()
    repo.sensors = [
        SensorInfo("pc-old", "a", "10.0.0.1", "Win", last_seen=NOW - timedelta(hours=1)),
        SensorInfo("pc-new", "b", "10.0.0.2", "Win", last_seen=NOW),
        SensorInfo("sim-sensor-000", "c", "198.18.0.1", "Sim", last_seen=NOW + timedelta(hours=1)),
    ]
    repo.saved = [_m("pc-new", 0, -20.0), _m("pc-new", 5, -30.0)]  # récent d'abord, comme Cassandra
    return repo


def test_auto_picks_most_recent_real_sensor_never_simulated():
    assert resolve_sensor(_repo(), "auto") == "pc-new"
    assert resolve_sensor(_repo(), "sim-sensor-000") == "sim-sensor-000"
    assert resolve_sensor(MemoryRepo(), "auto") is None


def test_measurements_chronological_and_clamped():
    out = build_measurements(_repo(), {"minutes": ["15"]}, now=NOW)
    assert [o["noise_level"] for o in out] == [-30.0, -20.0]
    assert out[0]["time"] < out[1]["time"] and out[0]["simulated"] is False
    assert build_measurements(MemoryRepo(), {}, now=NOW) == []


def test_real_mode_returns_every_active_real_pc_with_hostname():
    repo = _repo()
    repo.sensors.append(SensorInfo("pc-2", "PC_02", "10.0.0.3", "Win", last_seen=NOW))
    repo.saved = [_m("pc-new", 0, -20.0), _m("pc-2", 3, -50.0)]
    out = build_measurements(repo, {"sensor": ["real"]}, now=NOW)
    assert {o["sensor_id"] for o in out} == {"pc-new", "pc-2"}  # pc-old inactif, sim-* exclu
    assert all(o["hostname"] == "h" and not o["simulated"] for o in out)
    assert [o["time"] for o in out] == sorted(o["time"] for o in out)


def test_http_endpoints():
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(_repo()))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        assert json.load(urlopen(f"{base}/health"))["status"] == "ok"
        assert len(json.load(urlopen(f"{base}/sensors"))) == 3
        assert isinstance(json.load(urlopen(f"{base}/measurements?sensor=auto&minutes=15")), list)
    finally:
        server.shutdown()
        server.server_close()


def test_voice_notes_endpoint_lists_recent_notes_of_real_sensors():
    from datetime import datetime, timedelta, timezone

    from src.domain.entities.voice_note import VoiceNote
    from src.presentation.grafana_bridge import build_voice_notes

    now = datetime(2026, 11, 29, 12, 0, tzinfo=timezone.utc)

    class Sensor:
        def __init__(self, sensor_id, simulated, last_seen):
            self.sensor_id, self.is_simulated, self.last_seen = sensor_id, simulated, last_seen

    class Repo:
        def list_sensors(self):
            return [Sensor("pc-1", False, now), Sensor("sim-1", True, now), Sensor("old", False, now - timedelta(days=3))]

    class Voice:
        def get_sensor_day_notes(self, sensor_id, day, limit=100):
            return [VoiceNote(sensor_id, "PC", now - timedelta(minutes=5), 900, "bonjour"),
                    VoiceNote(sensor_id, "PC", now - timedelta(hours=5), 900, "trop ancien")]

    rows = build_voice_notes(Repo(), Voice(), {"minutes": ["60"]}, now=now)
    assert [r["text"] for r in rows] == ["bonjour"] and rows[0]["sensor_id"] == "pc-1"
    assert build_voice_notes(Repo(), None, {}, now=now) == []
