"""Isole les tests de l'environnement de la machine.

Le client lit NOISE_API_URL / NOISE_API_KEY (voir client_config.with_env_overrides). Si ces variables sont
définies dans le terminal (par exemple chargées depuis .env), les tests viseraient la VRAIE API au lieu du
faux serveur local, et attendraient son réveil pendant des minutes.
"""
import pytest


@pytest.fixture(autouse=True)
def clean_noise_environment(monkeypatch):
    for name in ("NOISE_API_URL", "NOISE_API_KEY", "NOISE_API_KEYS"):
        monkeypatch.delenv(name, raising=False)
