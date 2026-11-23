"""Benchmark de lecture sur les données déjà présentes -> results/read_<horodatage>.json

python scripts/benchmarks/read_benchmark.py --database astra --iterations 50
Mesure : lecture par capteur+jour (table 1), par tranche de 10 min (table 2), dernières mesures.
"""
import argparse
import json
import platform
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.application.services.noise_collection_service import summarize  # noqa: E402
from src.bootstrap import open_repository  # noqa: E402
from src.domain.time_buckets import day_of  # noqa: E402


def timed(fn, iterations: int) -> dict:
    latencies, rows = [], 0
    t0 = time.perf_counter()
    for _ in range(iterations):
        s = time.perf_counter()
        rows += len(fn())
        latencies.append((time.perf_counter() - s) * 1000)
    total = time.perf_counter() - t0
    return {"iterations": iterations, "rows_read": rows, "duration_s": total,
            "queries_per_s": iterations / total, "rows_per_s": rows / total, "latency_ms": summarize(latencies)}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--database", choices=["astra", "local"], required=True)
    p.add_argument("--iterations", type=int, default=30)
    p.add_argument("--limit", type=int, default=500)
    p.add_argument("--out", default="results")
    a = p.parse_args()
    session, repo = open_repository()
    now = datetime.now(timezone.utc)
    latest = repo.get_latest(1, lookback=__import__("datetime").timedelta(hours=24))
    if not latest:
        print("Aucune donnée récente (24 h) : lancez d'abord write_benchmark.py ou la simulation.")
        return 1
    ref = latest[0]
    result = {
        "type": "read",
        "run_at": now.isoformat(),
        "conditions": {"database": a.database, "keyspace": session.keyspace, "iterations": a.iterations,
                       "limit": a.limit, "reference_sensor": ref.sensor_id, "host_os": platform.platform()},
        "by_sensor_day": timed(lambda: repo.get_sensor_day(ref.sensor_id, day_of(ref.measured_at), a.limit), a.iterations),
        "by_time_bucket": timed(lambda: repo.get_time_bucket(ref.measured_at, a.limit), a.iterations),
        "latest_20": timed(lambda: repo.get_latest(20), a.iterations),
    }
    out = Path(a.out)
    out.mkdir(exist_ok=True)
    path = out / f"read_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}.json"
    path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    print(f"\nÉcrit : {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
