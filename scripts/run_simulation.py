"""Simulation multi-capteurs.  python scripts/run_simulation.py --sensors 20 --rounds 30"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.application.services.noise_collection_service import SimulationService  # noqa: E402
from src.bootstrap import open_repository  # noqa: E402
from src.infrastructure.simulation.sensor_simulator import SensorSimulator  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sensors", type=int, default=10)
    p.add_argument("--rounds", type=int, default=20, help="mesures par capteur")
    p.add_argument("--interval", type=float, default=0.0, help="secondes entre deux tours (0 = en continu)")
    p.add_argument("--variation-db", type=float, default=6.0)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seed", type=int, default=None)
    a = p.parse_args()
    session, repo = open_repository()
    sim = SensorSimulator(a.sensors, variation_db=a.variation_db, seed=a.seed)
    stats = SimulationService(repo, sim).run(
        a.rounds, a.interval, a.workers, on_round=lambda n, s: print(f"tour {n}/{a.rounds} : {s.succeeded} écrites, {s.failed} échecs")
    )
    print(f"\n{stats.succeeded}/{stats.generated} mesures en {stats.duration_s:.2f}s -> {stats.throughput:.1f} mesures/s")
    for err in stats.errors[:3]:
        print("  !", err)
    return 0 if stats.failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
