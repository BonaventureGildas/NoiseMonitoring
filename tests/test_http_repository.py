from datetime import datetime, timezone
from uuid import uuid4

import pytest

from src.domain.entities.noise_measurement import NoiseMeasurement
from src.domain.interfaces.noise_repository import RepositoryError
from src.infrastructure.http_noise_repository import (
    ApiAuthError, ApiHttpError, ApiUnreachableError, HttpNoiseRepository)
from tests.fake_api import FakeApi


def make_measurement() -> NoiseMeasurement:
    return NoiseMeasurement(
        sensor_id="pc-test", hostname="PC-TEST", ip_address="192.168.1.2",
        measured_at=datetime.now(timezone.utc), noise_level=-55.0, rms=0.002,
        reading_id=uuid4(), sample_rate_hz=48000, window_duration_ms=1000)


def test_save_measurement_sends_key_and_payload():
    with FakeApi() as api:
        saved = HttpNoiseRepository(api.url, "cle-test").save_measurement(make_measurement())
    assert saved.received_at is not None
    sent = api.received[0]
    assert sent["sensor_id"] == "pc-test" and sent["noise_level"] == -55.0


def test_wrong_key_raises_auth_error():
    with FakeApi() as api:
        with pytest.raises(ApiAuthError) as info:
            HttpNoiseRepository(api.url, "mauvaise").save_measurement(make_measurement())
    assert info.value.status_code == 401
    assert "mauvaise" not in str(info.value)


def test_server_error_raises_http_error_not_auth():
    with FakeApi(fail_posts=1) as api:
        with pytest.raises(ApiHttpError) as info:
            HttpNoiseRepository(api.url, "cle-test").save_measurement(make_measurement())
    assert not isinstance(info.value, ApiAuthError) and info.value.status_code == 503


def test_unreachable_server_raises_unreachable():
    repo = HttpNoiseRepository("http://127.0.0.1:1", "k", timeout=1)
    with pytest.raises(ApiUnreachableError):
        repo.save_measurement(make_measurement())
    assert issubclass(ApiUnreachableError, RepositoryError)


def test_check_health_and_wait_until_ready():
    with FakeApi() as api:
        repo = HttpNoiseRepository(api.url, "k")
        assert repo.check_health() is True
        assert repo.wait_until_ready() is True
        api.healthy = False
        assert repo.check_health() is False


def test_wait_until_ready_gives_up_and_reports_progress():
    repo = HttpNoiseRepository("http://127.0.0.1:1", "k", poll_interval_s=0)
    ticks = iter(range(0, 100))
    waits = []
    ok = repo.wait_until_ready(max_wait_s=3, on_wait=waits.append, sleep=lambda s: None,
                               clock=lambda: float(next(ticks)))
    assert ok is False and waits


def test_read_methods_are_server_side_only():
    with pytest.raises(NotImplementedError):
        HttpNoiseRepository("http://x", "k").list_sensors()
