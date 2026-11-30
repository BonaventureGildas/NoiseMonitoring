"""Pont HTTP lecture seule : Cassandra/Astra -> JSON, consommé par Grafana (plugin Infinity).

Grafana n'a pas de connecteur Cassandra natif : ce pont interroge le repository et expose
    GET /health
    GET /sensors
    GET /measurements?sensor=auto|real|<sensor_id>&minutes=15&limit=2000
    GET /voice-notes?minutes=60&limit=50   (texte des notes vocales récentes, tous capteurs réels)
    GET /voice-audio?id=<note_id>          (extrait audio WAV d'une note, à écouter dans le navigateur)
`sensor=auto` : le capteur RÉEL (non simulé) le plus récemment actif.
`sensor=real` : tous les capteurs réels actifs dans la fenêtre (une courbe par PC).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from uuid import UUID

from src.domain.interfaces.noise_repository import NoiseRepository


def _first(params: dict[str, list[str]], key: str, default: str) -> str:
    return params.get(key, [default])[0]


def resolve_sensor(repo: NoiseRepository, sensor: str) -> str | None:
    if sensor and sensor != "auto":
        return sensor
    real = [s for s in repo.list_sensors() if not s.is_simulated and s.last_seen]
    return max(real, key=lambda s: s.last_seen).sensor_id if real else None


def build_measurements(repo: NoiseRepository, params: dict[str, list[str]], now: datetime | None = None) -> list[dict]:
    minutes = min(max(float(_first(params, "minutes", "15")), 1.0), 240.0)
    limit = min(max(int(_first(params, "limit", "2000")), 1), 10000)
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(minutes=minutes)
    sensor = _first(params, "sensor", "auto")
    if sensor == "real":  # tous les PC réels actifs dans la fenêtre : une courbe par PC dans Grafana
        ids = [s.sensor_id for s in repo.list_sensors() if not s.is_simulated and s.last_seen and s.last_seen >= start]
    else:
        one = resolve_sensor(repo, sensor)
        ids = [one] if one else []
    rows = []
    for sensor_id in ids:
        rows += repo.get_sensor_period(sensor_id, start, now, limit)
    rows.sort(key=lambda m: m.measured_at)  # ordre chronologique pour Grafana
    return [
        {
            "time": m.measured_at.isoformat(),
            "sensor_id": m.sensor_id,
            "hostname": m.hostname,
            "noise_level": m.noise_level,
            "rms": m.rms,
            "simulated": m.is_simulated,
        }
        for m in rows
    ]


def build_voice_notes(repo: NoiseRepository, voice_repo, params: dict[str, list[str]], now: datetime | None = None) -> list[dict]:
    """Notes vocales récentes de tous les capteurs réels, les plus récentes d'abord."""
    if voice_repo is None:
        return []
    minutes = min(max(float(_first(params, "minutes", "60")), 1.0), 1440.0)
    limit = min(max(int(_first(params, "limit", "50")), 1), 500)
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(minutes=minutes)
    days = sorted({start.date(), now.date()})
    notes = []
    for sensor in repo.list_sensors():
        if sensor.is_simulated or not sensor.last_seen or sensor.last_seen < start:
            continue
        for day in days:
            notes += [n for n in voice_repo.get_sensor_day_notes(sensor.sensor_id, day, limit) if start <= n.measured_at <= now]
    notes.sort(key=lambda n: n.measured_at, reverse=True)
    return [
        {"id": str(n.note_id), "time": n.measured_at.isoformat(), "sensor_id": n.sensor_id, "hostname": n.hostname,
         "text": n.text, "duration_ms": n.duration_ms, "confidence": n.confidence}
        for n in notes[:limit]
    ]


def find_voice_audio(voice_repo, raw_id: str) -> bytes | None:
    if voice_repo is None:
        return None
    try:
        note_id = UUID(raw_id)
    except ValueError as exc:
        raise ValueError("id de note invalide") from exc
    return voice_repo.get_audio(note_id)


def build_sensors(repo: NoiseRepository) -> list[dict]:
    return [
        {"sensor_id": s.sensor_id, "hostname": s.hostname, "simulated": s.is_simulated,
         "last_seen": s.last_seen.isoformat() if s.last_seen else None, "last_noise_level": s.last_noise_level}
        for s in repo.list_sensors()
    ]


def make_handler(repo: NoiseRepository, voice_repo=None):
    class Handler(BaseHTTPRequestHandler):
        def _send(self, status: int, payload) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802 (nom imposé par http.server)
            url = urlparse(self.path)
            params = parse_qs(url.query)
            try:
                if url.path == "/health":
                    self._send(200, {"status": "ok"})
                elif url.path == "/sensors":
                    self._send(200, build_sensors(repo))
                elif url.path == "/measurements":
                    self._send(200, build_measurements(repo, params))
                elif url.path == "/voice-audio":
                    audio = find_voice_audio(voice_repo, _first(params, "id", ""))
                    if audio is None:
                        self._send(404, {"error": "pas d'audio pour cette note"})
                    else:
                        self.send_response(200)
                        self.send_header("Content-Type", "audio/wav")
                        self.send_header("Content-Length", str(len(audio)))
                        self.send_header("Cache-Control", "no-store")
                        self.end_headers()
                        self.wfile.write(audio)
                elif url.path == "/voice-notes":
                    self._send(200, build_voice_notes(repo, voice_repo, params))
                else:
                    self._send(404, {"error": "not found"})
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
            except Exception as exc:  # erreur Cassandra, etc.
                self._send(500, {"error": str(exc)})

        def log_message(self, fmt, *args) -> None:  # silence : Grafana interroge toutes les 5 s
            return

    return Handler


def serve(repo: NoiseRepository, host: str = "0.0.0.0", port: int = 8085, voice_repo=None) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(repo, voice_repo))
    print(f"Pont Grafana sur http://localhost:{port}  (Ctrl+C pour arrêter)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
