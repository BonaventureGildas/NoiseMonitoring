"""Benchmark d'écriture. Résultats réels uniquement -> results/write_<horodatage>.json

python scripts/benchmarks/write_benchmark.py --database astra --sensors 20 --rounds 50 --workers 16
Les données écrites sont des données SIMULÉES (sensor_id "sim-...") : elles restent dans la base.
"""
import argparse
import json
import platform
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.application.services.noise_collection_service import SimulationService, summarize  # noqa: E402
from src.bootstrap import open_repository  # noqa: E402
from src.infrastructure.simulation.sensor_simulator import SensorSimulator  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", choices=["astra", "local"], required=True, help="base réellement utilisée")
    p.add_argument("--sensors", type=int, default=10)
    p.add_argument("--rounds", type=int, default=20)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--out", default="results")
    a = p.parse_args()
    session, repo = open_repository()
    stats = SimulationService(repo, SensorSimulator(a.sensors)).run(a.rounds, 0.0, a.workers)
    result = {
        "type": "write",
        "run_at": datetime.now(timezone.utc).isoformat(),
        "conditions": {
            "database": a.database, "keyspace": session.keyspace, "sensors": a.sensors,
            "rounds": a.rounds, "workers": a.workers, "host_os": platform.platform(),
            "python": platform.python_version(), "note": "1 mesure = 2 INSERT (sensor_day + time_bucket)",
        },
        "measurements_generated": stats.generated,
        "writes_succeeded": stats.succeeded,
        "writes_failed": stats.failed,
        "duration_s": stats.duration_s,
        "throughput_measurements_per_s": stats.throughput,
        "write_latency_ms": summarize(stats.latencies_ms),
        "transmission_delay_ms": summarize(stats.delays_ms),
        "sample_errors": stats.errors,
    }
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    path = out / f"write_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"\nÉcrit : {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
