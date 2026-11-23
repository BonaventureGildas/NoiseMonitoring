"""Point d'entrée : python main.py"""
from __future__ import annotations

import sys

from dotenv import load_dotenv

load_dotenv()

from src.bootstrap import open_repository  # noqa: E402
from src.presentation.console.menu import Menu  # noqa: E402


def main() -> int:
    try:
        session, repo = open_repository()
    except Exception as exc:  # connexion, token, bundle manquant...
        print(f"Impossible de se connecter à Cassandra/Astra DB : {exc}")
        print("Vérifiez .env (token), config/secure-connect-noise-monitoring.zip et la base Astra (statut Active).")
        return 1
    try:
        Menu(session, repo).run()
    finally:
        session.shutdown() if hasattr(session, "shutdown") else None
    return 0


if __name__ == "__main__":
    sys.exit(main())
