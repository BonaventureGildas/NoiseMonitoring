"""Pont HTTP lecture seule : Cassandra/Astra -> JSON, consommé par Grafana (plugin Infinity).

Grafana n'a pas de connecteur Cassandra natif : ce pont interroge le repository et expose
    GET /health
    GET /sensors
    GET /measurements?sensor=auto|real|<sensor_id>&minutes=15&limit=2000
`sensor=auto` : le capteur RÉEL (non simulé) le plus récemment actif.
`sensor=real` : tous les capteurs réels actifs dans la fenêtre (une courbe par PC).
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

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


def build_sensors(repo: NoiseRepository) -> list[dict]:
    return [
        {"sensor_id": s.sensor_id, "hostname": s.hostname, "simulated": s.is_simulated,
         "last_seen": s.last_seen.isoformat() if s.last_seen else None, "last_noise_level": s.last_noise_level}
        for s in repo.list_sensors()
    ]


def make_handler(repo: NoiseRepository):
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
                else:
                    self._send(404, {"error": "not found"})
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
            except Exception as exc:  # erreur Cassandra, etc.
                self._send(500, {"error": str(exc)})

        def log_message(self, fmt, *args) -> None:  # silence : Grafana interroge toutes les 5 s
            return

    return Handler


def serve(repo: NoiseRepository, host: str = "0.0.0.0", port: int = 8085) -> None:
    server = ThreadingHTTPServer((host, port), make_handler(repo))
    print(f"Pont Grafana sur http://localhost:{port}  (Ctrl+C pour arrêter)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
