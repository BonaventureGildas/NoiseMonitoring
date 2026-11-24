"""Faux serveur HTTP local imitant l'API NoiseMonitoring (tests du client, sans Internet)."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer


class FakeApi:
    def __init__(self, valid_key: str = "cle-test", healthy: bool = True, fail_posts: int = 0) -> None:
        self.valid_key = valid_key
        self.healthy = healthy
        self.fail_posts = fail_posts  # nombre de POST qui répondent 503 avant de réussir
        self.received: list[dict] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # silence
                pass

            def _send(self, code: int, body: dict) -> None:
                raw = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/health" and outer.healthy:
                    self._send(200, {"status": "ok"})
                else:
                    self._send(503, {"detail": "down"})

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                payload = json.loads(self.rfile.read(length) or b"{}")
                if self.headers.get("x-api-key") != outer.valid_key:
                    self._send(401, {"detail": "Clé API invalide"})
                    return
                if outer.fail_posts > 0:
                    outer.fail_posts -= 1
                    self._send(503, {"detail": "indisponible"})
                    return
                outer.received.append(payload)
                self._send(200, {
                    "status": "success", "message": "ok", "sensor_id": payload["sensor_id"],
                    "reading_id": payload["reading_id"],
                    "received_at": datetime.now(timezone.utc).isoformat(),
                })

        self._server = HTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}"

    def __enter__(self) -> "FakeApi":
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._server.shutdown()
        self._server.server_close()
