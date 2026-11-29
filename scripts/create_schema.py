
from pathlib import Path

from src.infrastructure.database.cassandra_connection import cassandra_connection


def create_schema():
    schema_path = (
        Path(__file__).resolve().parents[1]
        / "src"
        / "infrastructure"
        / "database"
        / "schema.cql"
    )

    if not schema_path.exists():
        raise FileNotFoundError(f"Schéma introuvable : {schema_path}")

    schema = schema_path.read_text(encoding="utf-8")

    statements = [
        statement.strip()
        for statement in schema.split(";")
        if statement.strip()
    ]

    session = cassandra_connection.connect()

    try:
        for statement in statements:
            session.execute(statement)
            print("Requête exécutée avec succès.")

        print("\nInitialisation du schéma terminée.")

    finally:
        cassandra_connection.close()


if __name__ == "__main__":
    create_schema()
