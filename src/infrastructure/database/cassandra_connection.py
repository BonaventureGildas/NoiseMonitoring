"""Connexion à Astra DB (Secure Connect Bundle).

Le bundle vient soit de la variable d'environnement ASTRA_DB_SECURE_CONNECT_BUNDLE_B64 (Base64 du ZIP,
recommandé sur Render), soit du fichier settings.ASTRA_DB_SECURE_CONNECT_BUNDLE (vrai ZIP ou texte
Base64, usage local). Voir bundle_loader.py. Le driver reçoit toujours un ZIP temporaire, supprimé à la
fermeture de la connexion ou à la sortie du programme.
"""
import atexit
import os
import tempfile
import time
from pathlib import Path

from cassandra.auth import PlainTextAuthProvider
from cassandra.cluster import Cluster

from src.infrastructure.configuration.settings import settings
from src.infrastructure.database.bundle_loader import ENV_B64, load_bundle


def _float_env(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, ""))
        return value if value > 0 else default
    except ValueError:
        return default


class CassandraConnection:

    def __init__(self):
        self.cluster = None
        self.session = None
        self._temporary_bundle_path = None

    def connect(self):
        if self.session is not None:
            return self.session

        if not settings.ASTRA_DB_APPLICATION_TOKEN:
            raise ValueError("Token Astra DB manquant.")

        bundle = load_bundle(
            os.getenv(ENV_B64),
            getattr(settings, "ASTRA_DB_SECURE_CONNECT_BUNDLE", None),
        )
        # Affichage non sensible : permet de comparer l'empreinte locale et celle du serveur.
        print(f"Secure Connect Bundle chargé : {bundle.describe()}")
        self._write_temporary_bundle(bundle.content)

        auth_provider = PlainTextAuthProvider(
            username="token",
            password=settings.ASTRA_DB_APPLICATION_TOKEN
        )

        # Réseau lent ou base qui se réveille : le délai par défaut du driver (5 s) est trop court.
        timeout = _float_env("CASSANDRA_CONNECT_TIMEOUT_S", 30.0)
        attempts = int(_float_env("CASSANDRA_CONNECT_ATTEMPTS", 3))
        last_error = None
        try:
            for attempt in range(1, attempts + 1):
                try:
                    self.cluster = Cluster(
                        cloud={"secure_connect_bundle": str(self._temporary_bundle_path)},
                        auth_provider=auth_provider,
                        connect_timeout=timeout,
                        control_connection_timeout=timeout,
                    )
                    self.session = self.cluster.connect(settings.CASSANDRA_KEYSPACE)
                    print("Connexion à Astra DB réussie.")
                    return self.session
                except Exception as error:
                    last_error = error
                    if self.cluster:
                        self.cluster.shutdown()
                        self.cluster = None
                    if attempt < attempts:
                        print(f"Connexion Astra DB échouée (essai {attempt}/{attempts}), nouvelle tentative...")
                        time.sleep(3 * attempt)
            raise last_error
        except Exception:
            if self.cluster:
                self.cluster.shutdown()
                self.cluster = None

            self._cleanup_temporary_bundle()
            raise

    def _write_temporary_bundle(self, content: bytes) -> None:
        with tempfile.NamedTemporaryFile(
            suffix=".zip",
            prefix="astra_bundle_",
            delete=False
        ) as temporary_file:
            temporary_file.write(content)
        self._temporary_bundle_path = Path(temporary_file.name)
        # Filet de sécurité : le ZIP temporaire contient des certificats, on ne le laisse pas traîner.
        atexit.register(self._cleanup_temporary_bundle)

    def _cleanup_temporary_bundle(self):
        if self._temporary_bundle_path:
            self._temporary_bundle_path.unlink(missing_ok=True)
            self._temporary_bundle_path = None

    def close(self):
        if self.session:
            self.session.shutdown()
            self.session = None

        if self.cluster:
            self.cluster.shutdown()
            self.cluster = None

        self._cleanup_temporary_bundle()


cassandra_connection = CassandraConnection()
