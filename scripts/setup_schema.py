"""Vérifie le schéma. Par défaut : DRY-RUN (affiche seulement). --apply pour exécuter.
Ne fait jamais de DROP/TRUNCATE."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from src.bootstrap import keyspace_of, open_session  # noqa: E402
from src.infrastructure.database.schema_manager import apply_statements, plan_statements  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args()
    session = open_session()
    todo = plan_statements(session, keyspace_of(session))
    if not todo:
        print("Schéma déjà conforme : rien à faire.")
        return 0
    for stmt in todo:
        print(stmt, "\n")
    if a.apply:
        apply_statements(session, todo)
        print(f"{len(todo)} instruction(s) exécutée(s).")
    else:
        print("DRY-RUN : relancez avec --apply pour exécuter.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
