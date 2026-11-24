"""Client Windows : python scripts/noise_client.py  (aussi point d'entrée de NoiseMonitoring.exe)."""
import sys
from pathlib import Path

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.presentation.client_app import entry  # noqa: E402

if __name__ == "__main__":
    sys.exit(entry())
