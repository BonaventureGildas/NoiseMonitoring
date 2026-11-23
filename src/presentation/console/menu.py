"""Menu console simple."""
from __future__ import annotations

import threading
from datetime import date, datetime, timezone

from src.application.services.noise_collection_service import NoiseCollectionService, SimulationService
from src.application.services.noise_query_service import NoiseQueryService
from src.application.use_cases.collect_noise import CollectNoise
from src.application.use_cases.get_noise_history import GetNoiseHistory
from src.capture.microphone import MicrophoneError, capture_window
from src.domain.entities.noise_measurement import NoiseMeasurement
from src.domain.interfaces.noise_repository import RepositoryError
from src.infrastructure.configuration.sensor_identity import build_local_sensor_info
from src.infrastructure.simulation.sensor_simulator import SensorSimulator

MENU = """
=== NoiseMonitoring ===
 1. Tester la connexion Cassandra / Astra DB
 2. Vérifier le schéma (dry-run, rien n'est modifié)
 3. Collecte avec le micro réel
 4. Simulation multi-capteurs
 5. Afficher les dernières mesures
 6. Historique d'un capteur
 0. Quitter
"""


def format_measurement(m: NoiseMeasurement) -> str:
    delay = m.transmission_delay_ms
    tag = " [SIMULÉ]" if m.is_simulated else ""
    return (
        f"{m.measured_at:%Y-%m-%d %H:%M:%S}Z  {m.sensor_id:<22} {m.noise_level:7.2f} dBFS  "
        f"rms={m.rms:.5f}  délai={'-' if delay is None else f'{delay:.0f} ms'}{tag}"
    )


def _ask(prompt: str, default: str) -> str:
    return input(f"{prompt} [{default}] : ").strip() or default


class Menu:
    def __init__(self, session, repository) -> None:
        self._session, self._repo = session, repository
        self._query = NoiseQueryService(repository)

    def run(self) -> None:
        actions = {"1": self.test_connection, "2": self.check_schema, "3": self.collect, "4": self.simulate,
                   "5": self.latest, "6": self.history}
        while True:
            print(MENU)
            choice = input("Votre choix : ").strip()
            if choice == "0":
                print("Au revoir.")
                return
            action = actions.get(choice)
            if not action:
                print("Choix invalide.")
                continue
            try:
                action()
            except (RepositoryError, MicrophoneError, ValueError) as exc:
                print(f"\nErreur : {exc}")
            except KeyboardInterrupt:
                print("\nInterrompu.")

    def test_connection(self) -> None:
        row = self._session.execute("SELECT release_version FROM system.local").one()
        print(f"Connexion OK. Version Cassandra : {row.release_version} | keyspace : {self._session.keyspace}")

    def check_schema(self) -> None:
        from src.infrastructure.database.schema_manager import plan_statements

        todo = plan_statements(self._session, self._session.keyspace)
        print("Schéma à jour." if not todo else "À exécuter (python scripts/setup_schema.py --apply) :")
        for stmt in todo:
            print("  ", stmt.splitlines()[0] + (" ..." if "\n" in stmt else ""))

    def collect(self) -> None:
        duration = float(_ask("Durée en secondes", "30"))
        sensor = build_local_sensor_info()
        print(f"Capteur : {sensor.sensor_id} ({sensor.ip_address}) — Ctrl+C pour arrêter.")
        service = NoiseCollectionService(self._repo, sensor, capture_window)
        stop = threading.Event()
        try:
            n = CollectNoise(service).execute(
                duration_s=duration, stop_event=stop,
                on_measurement=lambda m: print(format_measurement(m)),
                on_error=lambda e: print(f"  ! {e}"),
            )
        except KeyboardInterrupt:
            stop.set()
            n = -1
        print("Collecte terminée." if n >= 0 else "Collecte interrompue.", "" if n < 0 else f"{n} mesures.")

    def simulate(self) -> None:
        sensors = int(_ask("Nombre de capteurs", "10"))
        rounds = int(_ask("Nombre de mesures par capteur", "20"))
        sim = SensorSimulator(sensors)
        stats = SimulationService(self._repo, sim).run(rounds, workers=8)
        print(f"{stats.succeeded}/{stats.generated} mesures écrites en {stats.duration_s:.2f}s "
              f"({stats.throughput:.1f} mesures/s), échecs : {stats.failed}")
        for err in stats.errors[:3]:
            print("  !", err)

    def latest(self) -> None:
        rows = self._query.latest(20)
        print("Aucune mesure dans les 6 dernières heures." if not rows else "\n".join(map(format_measurement, rows)))

    def history(self) -> None:
        sensors = self._query.sensors()
        if sensors:
            print("Capteurs connus :", ", ".join(s.sensor_id for s in sensors[:15]), "..." if len(sensors) > 15 else "")
        sensor_id = _ask("sensor_id", sensors[0].sensor_id if sensors else "")
        rows = GetNoiseHistory(self._query).execute(sensor_id, limit=30)
        print("Aucune mesure sur 24 h." if not rows else "\n".join(map(format_measurement, rows)))
