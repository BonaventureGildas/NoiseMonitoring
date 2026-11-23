import math

import numpy as np
import pytest

from src.capture.audio_processor import SILENCE_FLOOR_DBFS, InvalidAudioError, analyze, compute_rms, rms_to_dbfs
from src.infrastructure.configuration.sensor_identity import build_local_sensor_info
from src.infrastructure.simulation.sensor_simulator import SensorSimulator
from datetime import datetime, timezone


def test_rms_of_constant_and_sine():
    assert compute_rms(np.full(1000, 0.5)) == pytest.approx(0.5)
    t = np.linspace(0, 1, 44100, endpoint=False)
    assert compute_rms(np.sin(2 * np.pi * 440 * t)) == pytest.approx(1 / math.sqrt(2), rel=1e-3)


def test_dbfs_formula():
    assert rms_to_dbfs(1.0) == pytest.approx(0.0)
    assert rms_to_dbfs(0.1) == pytest.approx(-20.0)
    assert rms_to_dbfs(0.0) == SILENCE_FLOOR_DBFS  # pas de log10(0)
    assert analyze(np.zeros(100)).noise_level == SILENCE_FLOOR_DBFS


@pytest.mark.parametrize("bad", [np.array([]), np.array([0.1, np.nan]), np.array([np.inf, 0.0])])
def test_invalid_samples(bad):
    with pytest.raises(InvalidAudioError):
        compute_rms(bad)


def test_out_of_range_samples_rejected_like_corrupted_driver():
    with pytest.raises(InvalidAudioError):
        compute_rms(np.array([0.1, 3.0e11, -2.0e11], dtype="float32"))
    assert compute_rms(np.array([1.2, -1.2])) == pytest.approx(1.2)  # léger dépassement toléré


def test_find_input_device_by_name_and_default_rate(monkeypatch):
    from src.capture import microphone

    class FakeSD:
        devices = [
            {"name": "Haut-parleur", "max_input_channels": 0, "default_samplerate": 48000.0},
            {"name": "Microphone Array 1 (AMDAfdInstall)", "max_input_channels": 2, "default_samplerate": 16000.0},
        ]

        def query_devices(self, device=None, kind=None):
            return self.devices if device is None else self.devices[device]

    monkeypatch.setattr(microphone, "_import_sounddevice", lambda: FakeSD())
    assert microphone.find_input_device("amdafdinstall") == 1
    assert microphone.find_input_device("inconnu") is None
    assert microphone.find_input_device("haut-parleur") is None  # sortie seule : ignorée
    assert microphone.device_default_rate(1) == 16000


def test_negative_rms_rejected():
    with pytest.raises(InvalidAudioError):
        rms_to_dbfs(-0.1)


def test_simulator_unique_identifiable_sensors():
    sim = SensorSimulator(300, seed=1)
    ids = [s.sensor_id for s in sim.sensors]
    assert len(set(ids)) == 300 and all(i.startswith("sim-") for i in ids)
    assert len({s.ip_address for s in sim.sensors}) == 300
    assert all(s.ip_address.startswith("198.1") for s in sim.sensors)


def test_simulator_measurements_valid_and_consistent():
    sim = SensorSimulator(5, variation_db=10, seed=42)
    now = datetime(2026, 11, 23, 12, 0, tzinfo=timezone.utc)
    for _ in range(50):
        for m in sim.generate_round(now):
            assert m.is_simulated and -90 <= m.noise_level <= -3
            assert m.rms == pytest.approx(10 ** (m.noise_level / 20))
    assert len({m.reading_id for m in sim.generate_round(now)}) == 5


def test_simulator_reproducible_with_seed_and_validation():
    now = datetime(2026, 11, 23, tzinfo=timezone.utc)
    a = [m.noise_level for m in SensorSimulator(3, seed=7).generate_round(now)]
    b = [m.noise_level for m in SensorSimulator(3, seed=7).generate_round(now)]
    assert a == b
    with pytest.raises(ValueError):
        SensorSimulator(0)


def test_sensor_identity_stable_and_override():
    assert build_local_sensor_info({}).sensor_id == build_local_sensor_info({}).sensor_id
    assert build_local_sensor_info({"SENSOR_ID": "salle-a"}).sensor_id == "salle-a"
    with pytest.raises(ValueError):
        build_local_sensor_info({"SENSOR_ID": "sim-hack"})
