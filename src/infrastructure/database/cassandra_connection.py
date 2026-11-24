
import base64
import tempfile
from pathlib import Path

from cassandra.cluster import Cluster
from cassandra.auth import PlainTextAuthProvider

from src.infrastructure.configuration.settings import settings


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

        bundle_path = settings.ASTRA_DB_SECURE_CONNECT_BUNDLE

        if not bundle_path.exists():
            raise FileNotFoundError(
                f"Secure Connect Bundle introuvable : {bundle_path}"
            )

        # Décodage du fichier Base64 et reconstruction du ZIP.
        try:
            encoded_bundle = bundle_path.read_text(encoding="utf-8").strip()
            bundle_content = base64.b64decode(
                encoded_bundle,
                validate=True
            )
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(
                "Le Secure Connect Bundle Base64 est invalide."
            ) from exc

        with tempfile.NamedTemporaryFile(
            suffix=".zip",
            prefix="astra_bundle_",
            delete=False
        ) as temporary_file:
            temporary_file.write(bundle_content)
            self._temporary_bundle_path = Path(temporary_file.name)

        auth_provider = PlainTextAuthProvider(
            username="token",
            password=settings.ASTRA_DB_APPLICATION_TOKEN
        )

        try:
            self.cluster = Cluster(
                cloud={
                    "secure_connect_bundle": str(
                        self._temporary_bundle_path
                    )
                },
                auth_provider=auth_provider
            )

            self.session = self.cluster.connect(
                settings.CASSANDRA_KEYSPACE
            )

            print("Connexion à Astra DB réussie.")

            return self.session

        except Exception:
            if self.cluster:
                self.cluster.shutdown()
                self.cluster = None

            self._cleanup_temporary_bundle()
            raise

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

import base64
import tempfile
from pathlib import Path

from cassandra.cluster import Cluster
from cassandra.auth import PlainTextAuthProvider

from src.infrastructure.configuration.settings import settings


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

        bundle_path = settings.ASTRA_DB_SECURE_CONNECT_BUNDLE

        if not bundle_path.exists():
            raise FileNotFoundError(
                f"Secure Connect Bundle introuvable : {bundle_path}"
            )

        # Décodage du fichier Base64 et reconstruction du ZIP.
        try:
            encoded_bundle = bundle_path.read_text(encoding="utf-8").strip()
            bundle_content = base64.b64decode(
                encoded_bundle,
                validate=True
            )
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(
                "Le Secure Connect Bundle Base64 est invalide."
            ) from exc

        with tempfile.NamedTemporaryFile(
            suffix=".zip",
            prefix="astra_bundle_",
            delete=False
        ) as temporary_file:
            temporary_file.write(bundle_content)
            self._temporary_bundle_path = Path(temporary_file.name)

        auth_provider = PlainTextAuthProvider(
            username="token",
            password=settings.ASTRA_DB_APPLICATION_TOKEN
        )

        try:
            self.cluster = Cluster(
                cloud={
                    "secure_connect_bundle": str(
                        self._temporary_bundle_path
                    )
                },
                auth_provider=auth_provider
            )

            self.session = self.cluster.connect(
                settings.CASSANDRA_KEYSPACE
            )

            print("Connexion à Astra DB réussie.")

            return self.session

        except Exception:
            if self.cluster:
                self.cluster.shutdown()
                self.cluster = None

            self._cleanup_temporary_bundle()
            raise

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

import base64
import tempfile
from pathlib import Path

from cassandra.cluster import Cluster
from cassandra.auth import PlainTextAuthProvider

from src.infrastructure.configuration.settings import settings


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

        bundle_path = settings.ASTRA_DB_SECURE_CONNECT_BUNDLE

        if not bundle_path.exists():
            raise FileNotFoundError(
                f"Secure Connect Bundle introuvable : {bundle_path}"
            )

        # Décodage du fichier Base64 et reconstruction du ZIP.
        try:
            encoded_bundle = bundle_path.read_text(encoding="utf-8").strip()
            bundle_content = base64.b64decode(
                encoded_bundle,
                validate=True
            )
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(
                "Le Secure Connect Bundle Base64 est invalide."
            ) from exc

        with tempfile.NamedTemporaryFile(
            suffix=".zip",
            prefix="astra_bundle_",
            delete=False
        ) as temporary_file:
            temporary_file.write(bundle_content)
            self._temporary_bundle_path = Path(temporary_file.name)

        auth_provider = PlainTextAuthProvider(
            username="token",
            password=settings.ASTRA_DB_APPLICATION_TOKEN
        )

        try:
            self.cluster = Cluster(
                cloud={
                    "secure_connect_bundle": str(
                        self._temporary_bundle_path
                    )
                },
                auth_provider=auth_provider
            )

            self.session = self.cluster.connect(
                settings.CASSANDRA_KEYSPACE
            )

            print("Connexion à Astra DB réussie.")

            return self.session

        except Exception:
            if self.cluster:
                self.cluster.shutdown()
                self.cluster = None

            self._cleanup_temporary_bundle()
            raise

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

import base64
import tempfile
from pathlib import Path

from cassandra.cluster import Cluster
from cassandra.auth import PlainTextAuthProvider

from src.infrastructure.configuration.settings import settings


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

        bundle_path = settings.ASTRA_DB_SECURE_CONNECT_BUNDLE

        if not bundle_path.exists():
            raise FileNotFoundError(
                f"Secure Connect Bundle introuvable : {bundle_path}"
            )

        # Décodage du fichier Base64 et reconstruction du ZIP.
        try:
            encoded_bundle = bundle_path.read_text(encoding="utf-8").strip()
            bundle_content = base64.b64decode(
                encoded_bundle,
                validate=True
            )
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(
                "Le Secure Connect Bundle Base64 est invalide."
            ) from exc

        with tempfile.NamedTemporaryFile(
            suffix=".zip",
            prefix="astra_bundle_",
            delete=False
        ) as temporary_file:
            temporary_file.write(bundle_content)
            self._temporary_bundle_path = Path(temporary_file.name)

        auth_provider = PlainTextAuthProvider(
            username="token",
            password=settings.ASTRA_DB_APPLICATION_TOKEN
        )

        try:
            self.cluster = Cluster(
                cloud={
                    "secure_connect_bundle": str(
                        self._temporary_bundle_path
                    )
                },
                auth_provider=auth_provider
            )

            self.session = self.cluster.connect(
                settings.CASSANDRA_KEYSPACE
            )

            print("Connexion à Astra DB réussie.")

            return self.session

        except Exception:
            if self.cluster:
                self.cluster.shutdown()
                self.cluster = None

            self._cleanup_temporary_bundle()
            raise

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
