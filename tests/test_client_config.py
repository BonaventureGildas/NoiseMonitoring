import json

import pytest

from src.infrastructure.client_config import (
    DEFAULT_API_URL, ClientConfig, default_config_path, load_config, normalize_api_url, save_config,
    with_env_overrides)


def test_default_path_uses_appdata(tmp_path):
    assert default_config_path({"APPDATA": str(tmp_path)}) == tmp_path / "NoiseMonitoring" / "config.json"


def test_missing_and_corrupt_files_give_defaults(tmp_path):
    assert load_config(tmp_path / "nope.json") == ClientConfig()
    bad = tmp_path / "bad.json"
    bad.write_text("{pas du json", encoding="utf-8")
    assert load_config(bad).api_url == DEFAULT_API_URL
    bad.write_text("[1, 2]", encoding="utf-8")
    assert load_config(bad) == ClientConfig()


def test_save_then_load_roundtrip(tmp_path):
    path = tmp_path / "sub" / "config.json"
    save_config(ClientConfig(api_key="k", device_name="Micro"), path)
    loaded = load_config(path)
    assert loaded.api_key == "k" and loaded.device_name == "Micro"


def test_unknown_and_non_string_fields_ignored(tmp_path):
    path = tmp_path / "c.json"
    path.write_text(json.dumps({"api_key": 5, "device_name": "M", "autre": "x"}), encoding="utf-8")
    cfg = load_config(path)
    assert cfg.api_key == "" and cfg.device_name == "M"


@pytest.mark.parametrize("url", ["http://exemple.com", "ftp://x", "exemple.com"])
def test_normalize_rejects_insecure_urls(url):
    with pytest.raises(ValueError):
        normalize_api_url(url)


def test_normalize_accepts_https_and_localhost():
    assert normalize_api_url(" https://a.b/ ") == "https://a.b"
    assert normalize_api_url("http://127.0.0.1:8000/") == "http://127.0.0.1:8000"
    assert normalize_api_url("http://localhost:8000") == "http://localhost:8000"


def test_env_overrides_file():
    base = ClientConfig(api_url="https://a.b", api_key="fichier")
    out = with_env_overrides(base, {"NOISE_API_URL": "http://127.0.0.1:8000", "NOISE_API_KEY": "env"})
    assert out.api_url == "http://127.0.0.1:8000" and out.api_key == "env"
    assert with_env_overrides(base, {}) == base


def test_sensor_id_is_stable_and_uses_machine_id(monkeypatch):
    from src.infrastructure.configuration import sensor_identity as si

    monkeypatch.setattr(si, "machine_id", lambda: "guid-a")
    first = si.build_local_sensor_info({}).sensor_id
    assert first == si.build_local_sensor_info({}).sensor_id
    monkeypatch.setattr(si, "machine_id", lambda: "guid-b")
    assert si.build_local_sensor_info({}).sensor_id != first


def test_machine_id_never_raises():
    from src.infrastructure.configuration.sensor_identity import machine_id

    assert machine_id()
