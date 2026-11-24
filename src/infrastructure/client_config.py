"""Configuration du client Windows : fichier JSON de l'utilisateur + variables d'environnement.

La clé API n'est JAMAIS écrite dans le code ni dans l'exécutable : l'étudiant la saisit au premier
lancement, elle est stockée dans %APPDATA%\\NoiseMonitoring\\config.json (dossier de son compte Windows).
"""
from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path

APP_NAME = "NoiseMonitoring"
DEFAULT_API_URL = "https://noise-monitoring-api-vdan.onrender.com"


@dataclass(frozen=True)
class ClientConfig:
    api_url: str = DEFAULT_API_URL
    api_key: str = ""
    device_name: str = ""   # nom complet du micro choisi (les numéros changent, pas les noms)
    sensor_name: str = ""   # nom de capteur facultatif ; vide = identifiant automatique unique


def default_config_path(env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    base = env.get("APPDATA")
    root = Path(base) if base else Path.home() / ".config"
    return root / APP_NAME / "config.json"


def normalize_api_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    allowed = ("https://", "http://localhost", "http://127.0.0.1")
    if not cleaned.startswith(allowed):
        raise ValueError("L'adresse de l'API doit commencer par https://")
    return cleaned


def load_config(path: Path | str | None = None) -> ClientConfig:
    path = Path(path) if path else default_config_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):  # absent ou abîmé : on repart d'une configuration vierge
        return ClientConfig()
    if not isinstance(data, dict):
        return ClientConfig()
    names = {f.name for f in fields(ClientConfig)}
    return ClientConfig(**{k: v for k, v in data.items() if k in names and isinstance(v, str)})


def save_config(config: ClientConfig, path: Path | str | None = None) -> Path:
    path = Path(path) if path else default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(config), indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def with_env_overrides(config: ClientConfig, env: Mapping[str, str] | None = None) -> ClientConfig:
    """Les variables NOISE_API_URL / NOISE_API_KEY l'emportent sur le fichier (usage avancé, CI)."""
    env = os.environ if env is None else env
    url = (env.get("NOISE_API_URL") or "").strip()
    key = (env.get("NOISE_API_KEY") or "").strip()
    return replace(
        config,
        api_url=normalize_api_url(url) if url else config.api_url,
        api_key=key or config.api_key,
    )
