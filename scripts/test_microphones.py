"""Écoute 1 s sur chaque entrée audio et affiche le niveau. Faites du bruit pendant le test !

python scripts/test_microphones.py
Le micro qui convient affiche un niveau nettement supérieur à -80 dBFS quand vous parlez.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import sounddevice as sd  # noqa: E402

from src.capture.audio_processor import analyze  # noqa: E402
from src.capture.microphone import MicrophoneError, capture_window  # noqa: E402


def main() -> int:
    print("Parlez ou tapez dans vos mains PENDANT tout le test (environ 1 s par périphérique).\n")
    for index, dev in enumerate(sd.query_devices()):
        if dev.get("max_input_channels", 0) <= 0:
            continue
        rate = int(dev.get("default_samplerate") or 44100)
        try:
            level = analyze(capture_window(rate, 1000, index))
            print(f"{index:>3}  {level.noise_level:8.2f} dBFS  rms={level.rms:.5f}  {dev['name']}")
        except (MicrophoneError, ValueError) as exc:
            print(f"{index:>3}  ÉCHEC ({str(exc)[:60]})  {dev['name']}")
    print("\nPrenez le numéro avec le niveau le plus élevé, puis :")
    print("python scripts/run_collection.py --duration 600 --window-ms 500 --device NUMERO")
    return 0


if __name__ == "__main__":
    sys.exit(main())
