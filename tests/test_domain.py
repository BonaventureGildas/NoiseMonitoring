from datetime import date, datetime, timedelta, timezone

import pytest

from src.domain.entities.noise_measurement import NoiseMeasurement
from src.domain.time_buckets import bucket_start_of, buckets_between, day_of, days_between

T = datetime(2026, 11, 23, 12, 47, 31, tzinfo=timezone.utc)


def make(**kw):
    base = dict(sensor_id="pc-1", measured_at=T, noise_level=-30.0, rms=0.03, hostname="h",
                ip_address="192.168.1.5", sample_rate_hz=44100, window_duration_ms=1000)
    base.update(kw)
    return NoiseMeasurement(**base)


def test_valid_measurement_defaults():
    m = make()
    assert m.reading_id and m.received_at is None and not m.is_simulated
    assert m.transmission_delay_ms is None


def test_dates_normalized_to_utc():
    plus2 = timezone(timedelta(hours=2))
    m = make(measured_at=datetime(2026, 11, 23, 14, 0, tzinfo=plus2))
    assert m.measured_at == datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
    assert m.measured_at.utcoffset() == timedelta(0)


@pytest.mark.parametrize("kw", [
    {"sensor_id": " "}, {"hostname": ""}, {"rms": -1}, {"rms": float("nan")}, {"noise_level": float("inf")},
    {"sample_rate_hz": 0}, {"window_duration_ms": -5}, {"ip_address": "pas-une-ip"},
    {"measured_at": datetime(2026, 1, 1)},  # naïf
])
def test_invalid_values_rejected(kw):
    with pytest.raises(ValueError):
        make(**kw)


def test_transmission_delay_and_simulated_flag():
    m = make(sensor_id="sim-sensor-001", received_at=T + timedelta(milliseconds=250))
    assert m.transmission_delay_ms == pytest.approx(250)
    assert m.is_simulated


def test_bucket_and_day():
    assert bucket_start_of(T) == datetime(2026, 11, 23, 12, 40, tzinfo=timezone.utc)
    assert day_of(T) == date(2026, 11, 23)


def test_bucket_boundaries_and_timezone():
    edge = datetime(2026, 11, 23, 12, 50, 0, tzinfo=timezone.utc)
    assert bucket_start_of(edge) == edge
    assert bucket_start_of(edge - timedelta(microseconds=1)).minute == 40
    late = datetime(2026, 11, 24, 0, 30, tzinfo=timezone(timedelta(hours=2)))  # 22:30 UTC la veille
    assert day_of(late) == date(2026, 11, 23)


def test_naive_date_rejected():
    with pytest.raises(ValueError):
        bucket_start_of(datetime(2026, 1, 1))


def test_days_and_buckets_between_ordering():
    start, end = T - timedelta(days=1), T
    assert days_between(start, end) == [date(2026, 11, 23), date(2026, 11, 22)]
    b = buckets_between(T - timedelta(minutes=25), T)
    assert b[0] == bucket_start_of(T) and b == sorted(b, reverse=True) and len(b) == 3  # 12:20, 12:30, 12:40
    with pytest.raises(ValueError):
        buckets_between(T, T - timedelta(seconds=1))
    with pytest.raises(ValueError):
        buckets_between(T - timedelta(days=30), T)
