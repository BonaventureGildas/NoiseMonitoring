"""Teste CassandraConnection avec un Cluster simulé : aucun réseau, aucun token, aucun secret."""
import importlib
import sys
import types
import zipfile
from pathlib import Path

import pytest

from src.infrastructure.database.bundle_loader import ENV_B64, BundleError
from tests.test_bundle_loader import B64, ZIP

MODULE = "src.infrastructure.database.cassandra_connection"


class FakeSession:
    def shutdown(self):
        pass


@pytest.fixture
def load(monkeypatch, request):
    seen = {"clusters": 0}

    class FakeCluster:
        def __init__(self, cloud, auth_provider, **kwargs):
            seen["clusters"] += 1
            seen["bundle_path"] = Path(cloud["secure_connect_bundle"])
            seen["zip_ok_at_init"] = zipfile.is_zipfile(seen["bundle_path"])
            if seen.get("fail_cluster"):
                raise RuntimeError("échec simulé")

        def connect(self, keyspace):
            seen["keyspace"] = keyspace
            return FakeSession()

        def shutdown(self):
            seen["cluster_shutdown"] = True

    def _load(bundle_setting=None, token="jeton-factice"):
        cassandra = types.ModuleType("cassandra")
        cassandra.__path__ = []
        cluster = types.ModuleType("cassandra.cluster")
        cluster.Cluster = FakeCluster
        auth = types.ModuleType("cassandra.auth")
        auth.PlainTextAuthProvider = lambda username, password: {"user": username}
        settings_module = types.ModuleType("src.infrastructure.configuration.settings")
        settings_module.settings = types.SimpleNamespace(
            ASTRA_DB_APPLICATION_TOKEN=token,
            CASSANDRA_KEYSPACE="noise_monitoring",
            ASTRA_DB_SECURE_CONNECT_BUNDLE=bundle_setting,
        )
        for name, module in {
            "cassandra": cassandra, "cassandra.cluster": cluster, "cassandra.auth": auth,
            "src.infrastructure.configuration.settings": settings_module,
        }.items():
            monkeypatch.setitem(sys.modules, name, module)
        monkeypatch.delitem(sys.modules, MODULE, raising=False)
        return importlib.import_module(MODULE), seen

    # Ne pas laisser le module importé avec des faux driver/settings pour les autres tests.
    request.addfinalizer(lambda: sys.modules.pop(MODULE, None))
    return _load


def test_connect_from_base64_variable(monkeypatch, load):
    module, seen = load()
    monkeypatch.setenv(ENV_B64, B64)
    connection = module.CassandraConnection()
    session = connection.connect()
    assert seen["zip_ok_at_init"] and seen["keyspace"] == "noise_monitoring"
    assert connection.connect() is session  # pas de reconnexion
    path = seen["bundle_path"]
    assert path.exists()
    connection.close()
    assert not path.exists() and seen["cluster_shutdown"]


@pytest.mark.parametrize("writer", [
    lambda p: p.write_bytes(ZIP),
    lambda p: p.write_text(B64, encoding="ascii"),
], ids=["vrai-zip", "texte-base64"])
def test_connect_from_file(monkeypatch, tmp_path, load, writer):
    monkeypatch.delenv(ENV_B64, raising=False)
    bundle = tmp_path / "bundle.zip"
    writer(bundle)
    module, seen = load(bundle_setting=bundle)
    connection = module.CassandraConnection()
    connection.connect()
    assert seen["zip_ok_at_init"]
    connection.close()


def test_corrupted_variable_fails_before_any_connection(monkeypatch, load):
    module, seen = load()
    monkeypatch.setenv(ENV_B64, B64[:50] + "�" + B64[50:])
    with pytest.raises(BundleError, match=r"U\+FFFD"):
        module.CassandraConnection().connect()
    assert seen["clusters"] == 0


def test_missing_token_and_cluster_failure_cleanup(monkeypatch, load):
    monkeypatch.setenv(ENV_B64, B64)
    module, _ = load(token="")
    with pytest.raises(ValueError, match="Token"):
        module.CassandraConnection().connect()

    module, seen = load()
    monkeypatch.setattr(module.time, "sleep", lambda s: None)
    seen["fail_cluster"] = True
    connection = module.CassandraConnection()
    with pytest.raises(RuntimeError):
        connection.connect()
    assert not seen["bundle_path"].exists()  # le ZIP temporaire est supprimé en cas d'échec
