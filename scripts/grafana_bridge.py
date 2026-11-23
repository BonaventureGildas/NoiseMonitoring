"""Lance le pont HTTP pour Grafana.  python scripts/grafana_bridge.py --port 8085"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.bootstrap import open_repository  # noqa: E402
from src.presentation.grafana_bridge import serve  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", type=int, default=8085)
    p.add_argument("--host", default="0.0.0.0")
    a = p.parse_args()
    _, repo = open_repository()
    serve(repo, a.host, a.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
