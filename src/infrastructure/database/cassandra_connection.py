
from cassandra.cluster import Cluster
from cassandra.auth import PlainTextAuthProvider

from src.infrastructure.configuration.settings import settings


class CassandraConnection:

    def __init__(self):
        self.cluster = None
        self.session = None

    def connect(self):
        if self.session is not None:
            return self.session

        if not settings.ASTRA_DB_APPLICATION_TOKEN:
            raise ValueError("Token Astra DB manquant dans le fichier .env")

        if not settings.ASTRA_DB_SECURE_CONNECT_BUNDLE.exists():
            raise FileNotFoundError(
                "Secure Connect Bundle introuvable : "
                f"{settings.ASTRA_DB_SECURE_CONNECT_BUNDLE}"
            )

        auth_provider = PlainTextAuthProvider(
            username="token",
            password=settings.ASTRA_DB_APPLICATION_TOKEN
        )

        self.cluster = Cluster(
            cloud={
                "secure_connect_bundle": str(
                    settings.ASTRA_DB_SECURE_CONNECT_BUNDLE
                )
            },
            auth_provider=auth_provider
        )

        self.session = self.cluster.connect(
            settings.CASSANDRA_KEYSPACE
        )

        print("Connexion à Astra DB réussie.")

        return self.session

    def close(self):
        if self.session:
            self.session.shutdown()
            self.session = None

        if self.cluster:
            self.cluster.shutdown()
            self.cluster = None


cassandra_connection = CassandraConnection()
from cassandra.cluster import Cluster
from cassandra.auth import PlainTextAuthProvider

from src.infrastructure.configuration.settings import settings


class CassandraConnection:

    def __init__(self):
        self.cluster = None
        self.session = None

    def connect(self):
        if self.session is not None:
            return self.session

        if not settings.ASTRA_DB_APPLICATION_TOKEN:
            raise ValueError("Token Astra DB manquant dans le fichier .env")

        if not settings.ASTRA_DB_SECURE_CONNECT_BUNDLE.exists():
            raise FileNotFoundError(
                f"Secure Connect Bundle introuvable : {settings.ASTRA_DB_SECURE_CONNECT_BUNDLE}"
            )

        auth_provider = PlainTextAuthProvider(
            username="token",
            password=settings.ASTRA_DB_APPLICATION_TOKEN
        )

        self.cluster = Cluster(
            cloud={
                "secure_connect_bundle": str(settings.ASTRA_DB_SECURE_CONNECT_BUNDLE)
            },
            auth_provider=auth_provider
        )

        self.session = self.cluster.connect(settings.CASSANDRA_KEYSPACE)

        print("Connexion à Astra DB réussie.")

        return self.session

    def close(self):
        if self.session:
            self.session.shutdown()
            self.session = None

        if self.cluster:
            self.cluster.shutdown()
            self.cluster = None


cassandra_connection = CassandraConnection()