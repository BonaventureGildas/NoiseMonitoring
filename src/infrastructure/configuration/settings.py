
import os
from pathlib import Path

from dotenv import load_dotenv

# Racine du projet NoiseMonitoring
PROJECT_ROOT = Path(__file__).resolve().parents[3]

# Chargement du fichier .env
load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    ASTRA_DB_APPLICATION_TOKEN = os.getenv("ASTRA_DB_APPLICATION_TOKEN")

    ASTRA_DB_SECURE_CONNECT_BUNDLE = (
        PROJECT_ROOT / os.getenv(
            "ASTRA_DB_SECURE_CONNECT_BUNDLE",
            "config/secure-connect-noise-monitoring.zip"
        )
    )

    CASSANDRA_KEYSPACE = os.getenv(
        "CASSANDRA_KEYSPACE",
        "noise_monitoring"
    )

    SENSOR_ID = os.getenv("SENSOR_ID", "PC_01")

    COLLECTION_INTERVAL_SECONDS = int(
        os.getenv("COLLECTION_INTERVAL_SECONDS", "1")
    )


settings = Settings()
