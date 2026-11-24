"""API centrale de réception des mesures NoiseMonitoring."""

import os
import hmac
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from ipaddress import ip_address
from pathlib import Path
import re
from uuid import UUID

from dotenv import load_dotenv
from fastapi import FastAPI, Header, HTTPException, Depends
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

from src.infrastructure.database.cassandra_connection import cassandra_connection


session = None
insert_sensor_day = None
insert_time_bucket = None
insert_sensor_if_absent = None
update_sensor_activity = None


def configured_api_keys() -> list[str]:
    """Clés individuelles autorisées, plus compatibilité avec l'ancienne clé unique."""
    keys = [
        value.strip()
        for value in os.getenv("NOISE_API_KEYS", "").split(",")
        if value.strip()
    ]
    legacy_key = os.getenv("NOISE_API_KEY", "").strip()
    if legacy_key:
        keys.append(legacy_key)
    return list(dict.fromkeys(keys))


@asynccontextmanager
async def lifespan(app: FastAPI):
    global session
    global insert_sensor_day, insert_time_bucket
    global insert_sensor_if_absent, update_sensor_activity

<<<<<<< HEAD
    

    if not configured_api_keys():
        raise RuntimeError("NOISE_API_KEYS (ou NOISE_API_KEY) manquante dans la configuration.")
=======
    if not configured_api_keys():
        raise RuntimeError("Aucune clé API configurée (NOISE_API_KEYS ou NOISE_API_KEY).")
>>>>>>> 5916eddea87c67a399ccc464159543c4d81c46ee

    session = cassandra_connection.connect()

    insert_sensor_day = session.prepare("""
        INSERT INTO noise_monitoring.noise_by_sensor_day (
            sensor_id, day, measured_at, reading_id,
            noise_level, rms, hostname, ip_address,
            received_at, sample_rate_hz, window_duration_ms
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """)

    insert_time_bucket = session.prepare("""
        INSERT INTO noise_monitoring.noise_by_time_bucket (
            day, bucket_start, measured_at, sensor_id, reading_id,
            noise_level, rms, hostname, ip_address,
            received_at, sample_rate_hz, window_duration_ms
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """)

    insert_sensor_if_absent = session.prepare("""
        INSERT INTO noise_monitoring.sensors_by_id (
            sensor_id, hostname, ip_address, os_name,
            first_seen, last_seen, last_noise_level
        ) VALUES (?, ?, ?, ?, ?, ?, ?) IF NOT EXISTS
    """)

    update_sensor_activity = session.prepare("""
        UPDATE noise_monitoring.sensors_by_id
        SET last_seen = ?, last_noise_level = ?
        WHERE sensor_id = ?
    """)

    print("Connexion à la base de données réussie.")
    yield
    cassandra_connection.close()


app = FastAPI(
    title="NoiseMonitoring API",
    description="API centrale de collecte des mesures sonores.",
    version="1.1.0",
    lifespan=lifespan
)


class NoiseMeasurementInput(BaseModel):
    sensor_id: str = Field(min_length=1, max_length=100)
    hostname: str = Field(min_length=1, max_length=255)
    ip_address: str | None = None
    os_name: str = Field(default="Windows", max_length=100)
    measured_at: datetime
    reading_id: UUID
    noise_level: float = Field(allow_inf_nan=False)
    rms: float = Field(ge=0, allow_inf_nan=False)
    sample_rate_hz: int = Field(gt=0)
    window_duration_ms: int = Field(gt=0)


def verify_api_key(x_api_key: str = Header(default="")):
<<<<<<< HEAD
    received = x_api_key.encode("utf-8")
    valid = False
    for key in configured_api_keys():  # pas de sortie anticipée
        if hmac.compare_digest(received, key.encode("utf-8")):
            valid = True
    if not valid:
        raise HTTPException(status_code=401, detail="Clé d'accès invalide.")
    received = x_api_key.encode("utf-8")
    valid = False
    for key in configured_api_keys():          # pas de sortie anticipée : même durée pour toutes les clés
        if hmac.compare_digest(received, key.encode("utf-8")):
            valid = True
    if not valid:
        raise HTTPException(status_code=401, detail="Clé d'accès invalide.")
    expected = os.getenv("NOISE_API_KEY", "")
=======
    expected_keys = configured_api_keys()
    valid = any(hmac.compare_digest(x_api_key, key) for key in expected_keys)
>>>>>>> 5916eddea87c67a399ccc464159543c4d81c46ee

    if not expected_keys or not valid:
        raise HTTPException(status_code=401, detail="Clé d'accès invalide.")

def configured_api_keys() -> list[str]:
    """Clés acceptées : NOISE_API_KEYS (séparées par virgule, point-virgule ou espace) + NOISE_API_KEY."""
    raw = os.getenv("NOISE_API_KEYS", "") + "," + os.getenv("NOISE_API_KEY", "")
    return [k for k in re.split(r"[,;\s]+", raw) if k]


@app.get("/health")
def health():
    return {"status": "ok", "service": "NoiseMonitoring API"}


@app.post("/api/v1/measurements", dependencies=[Depends(verify_api_key)])
def receive_measurement(data: NoiseMeasurementInput):
    if session is None:
        raise HTTPException(status_code=503, detail="Base de données indisponible.")

    try:
        measured_at = data.measured_at
        if measured_at.tzinfo is None:
            measured_at = measured_at.replace(tzinfo=timezone.utc)
        measured_at = measured_at.astimezone(timezone.utc)
        received_at = datetime.now(timezone.utc)
        day = measured_at.date()
        bucket_start = measured_at.replace(
            minute=(measured_at.minute // 10) * 10,
            second=0,
            microsecond=0
        )
        reading_id = data.reading_id
        address = ip_address(data.ip_address) if data.ip_address else None

        session.execute(
            insert_sensor_day,
            (
                data.sensor_id, day, measured_at, reading_id,
                data.noise_level, data.rms, data.hostname, address,
                received_at, data.sample_rate_hz, data.window_duration_ms
            )
        )
        session.execute(
            insert_time_bucket,
            (
                day, bucket_start, measured_at, data.sensor_id, reading_id,
                data.noise_level, data.rms, data.hostname, address,
                received_at, data.sample_rate_hz, data.window_duration_ms
            )
        )
        session.execute(
            insert_sensor_if_absent,
            (
                data.sensor_id, data.hostname, address, data.os_name,
                received_at, received_at, data.noise_level
            )
        )
        session.execute(
            update_sensor_activity,
            (measured_at, data.noise_level, data.sensor_id)
        )

        return {
            "status": "success",
            "message": "Mesure enregistrée.",
            "sensor_id": data.sensor_id,
            "reading_id": str(reading_id),
            "received_at": received_at.isoformat()
        }

    except Exception as exc:
        print(f"Erreur d'enregistrement : {exc}")
        raise HTTPException(
            status_code=500,
            detail="Erreur lors de l'enregistrement de la mesure."
        ) from exc
