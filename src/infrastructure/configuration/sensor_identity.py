"""Identification automatique de l'ordinateur capteur.

sensor_id stable entre les exécutions : SENSOR_ID du .env s'il existe, sinon
"<hostname>-<hash8>" dérivé (uuid5) du hostname et de l'identifiant stable du PC (MachineGuid Windows).
"""
from __future__ import annotations

import os
import platform
import socket
import uuid
from collections.abc import Mapping

from src.domain.entities.noise_measurement import SIMULATED_PREFIX, SensorInfo


def machine_id() -> str:
    """Identifiant stable du PC : MachineGuid de Windows ; à défaut l'adresse MAC.

    L'adresse MAC seule n'est pas fiable : uuid.getnode() peut changer d'une exécution à l'autre
    quand le PC a plusieurs cartes réseau (Wi-Fi, VPN, Docker, Bluetooth...).
    """
    try:
        import winreg  # Windows uniquement

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", 0,
            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
        ) as key:
            value, _ = winreg.QueryValueEx(key, "MachineGuid")
            if value:
                return str(value).strip().lower()
    except (ImportError, OSError):
        pass
    return f"{uuid.getnode():012x}"


def detect_ip_address() -> str:
    """IP locale utilisée pour sortir sur le réseau (aucun paquet n'est envoyé)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def build_local_sensor_info(env: Mapping[str, str] | None = None) -> SensorInfo:
    env = os.environ if env is None else env
    hostname = socket.gethostname()
    override = (env.get("SENSOR_ID") or "").strip()
    if override:
        if override.startswith(SIMULATED_PREFIX):
            raise ValueError(f"SENSOR_ID ne peut pas commencer par '{SIMULATED_PREFIX}' (réservé à la simulation).")
        sensor_id = override
    else:
        digest = uuid.uuid5(uuid.NAMESPACE_DNS, f"{hostname}-{machine_id()}").hex[:8]
        sensor_id = f"{hostname}-{digest}"
    return SensorInfo(
        sensor_id=sensor_id,
        hostname=hostname,
        ip_address=detect_ip_address(),
        os_name=f"{platform.system()} {platform.release()}",
    )
