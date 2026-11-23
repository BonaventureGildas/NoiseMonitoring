"""Export CSV des dernières mesures (solution de visualisation intermédiaire : Excel, Grafana CSV, etc.).

python scripts/export_csv.py --hours 6 --limit 5000 --out results/measurements.csv
"""
import argparse
import csv
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.bootstrap import open_repository  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--hours", type=float, default=6)
    p.add_argument("--limit", type=int, default=5000)
    p.add_argument("--out", default="results/measurements.csv")
    a = p.parse_args()
    _, repo = open_repository()
    now = datetime.now(timezone.utc)
    rows = repo.get_period(now - timedelta(hours=a.hours), now, a.limit)
    out = Path(a.out)
    out.parent.mkdir(exist_ok=True)
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["measured_at", "sensor_id", "simulated", "noise_level_dbfs", "rms", "hostname", "ip_address",
                    "received_at", "delay_ms"])
        for m in reversed(rows):
            w.writerow([m.measured_at.isoformat(), m.sensor_id, m.is_simulated, m.noise_level, m.rms, m.hostname,
                        m.ip_address, m.received_at.isoformat() if m.received_at else "", m.transmission_delay_ms])
    print(f"{len(rows)} mesures exportées -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
