"""Collecte avec le micro réel. Compatible avec l'exécutable Windows NoiseMonitoring.exe."""
import argparse
import getpass
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.application.services.noise_collection_service import NoiseCollectionService  # noqa: E402
from src.application.use_cases.collect_noise import CollectNoise  # noqa: E402
from src.capture.microphone import (  # noqa: E402
    MicrophoneError, capture_window, device_default_rate, find_input_device, list_input_devices)
from src.infrastructure.configuration.sensor_identity import build_local_sensor_info  # noqa: E402
from src.infrastructure.http_noise_repository import HttpNoiseRepository  # noqa: E402
from src.presentation.console.menu import format_measurement  # noqa: E402


DEFAULT_API_URL = "https://noise-monitoring-api-vdan.onrender.com"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--duration", type=float, default=30, help="durée en secondes")
    p.add_argument("--sample-rate", type=int, default=None, help="défaut : fréquence native du micro")
    p.add_argument("--window-ms", type=int, default=1000)
    p.add_argument("--device", default=None, help="numéro du micro")
    p.add_argument("--device-name", default=None, help="partie du nom du micro")
    p.add_argument("--list-devices", action="store_true")
    a = p.parse_args()

    if a.list_devices:
        try:
            print("\n".join(list_input_devices()))
            return 0
        except MicrophoneError as exc:
            print(f"Erreur micro : {exc}")
            return 1

    try:
        device = int(a.device) if a.device and a.device.isdigit() else a.device

        if a.device_name:
            device = find_input_device(a.device_name)
            if device is None:
                print(f"Aucun micro dont le nom contient {a.device_name!r}.")
                return 1

        sample_rate = a.sample_rate or device_default_rate(device)
        api_url = os.getenv("NOISE_API_URL", DEFAULT_API_URL).strip().rstrip("/")
        api_key = os.getenv("NOISE_API_KEY", "").strip()

        if not api_key:
            print("Une clé d'accès individuelle NoiseMonitoring est nécessaire.")
            api_key = getpass.getpass("Clé API (saisie masquée) : ").strip()

        if not api_key:
            print("Aucune clé API fournie. Collecte annulée.")
            return 1

        repo = HttpNoiseRepository(api_url, api_key)
        sensor = build_local_sensor_info()

        print(
            f"Capteur {sensor.sensor_id} ({sensor.hostname}, {sensor.ip_address}) — "
            f"{a.duration:.0f}s — micro={device if device is not None else 'par défaut'} "
            f"@ {sample_rate} Hz"
        )
        print(f"API distante : {api_url}")
        print("Démarrage de la collecte. Appuyez sur Ctrl+C pour arrêter.")

        service = NoiseCollectionService(
            repo,
            sensor,
            lambda sr, ms: capture_window(sr, ms, device),
            sample_rate,
            a.window_ms
        )

        n = CollectNoise(service).execute(
            duration_s=a.duration,
            on_measurement=lambda m: print(format_measurement(m)),
            on_error=lambda exc: print(f"Envoi impossible, nouvelle tentative : {exc}")
        )

    except KeyboardInterrupt:
        print("\nArrêt demandé.")
        n = 0

    except MicrophoneError as exc:
        print(f"\nErreur micro : {exc}")
        print("Vérifiez Paramètres Windows > Confidentialité et sécurité > Microphone.")
        return 1

    except RuntimeError as exc:
        print(f"\nErreur : {exc}")
        return 1

    print(f"{n} mesures enregistrées.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
