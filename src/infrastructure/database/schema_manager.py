"""Vérifie le schéma et prépare CREATE TABLE / ALTER TABLE ADD. Jamais de DROP.

Usage : voir scripts/setup_schema.py (dry-run par défaut, --apply pour exécuter).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_FILE = Path(__file__).with_name("schema.cql")


@dataclass
class TableDefinition:
    name: str
    create_statement: str
    columns: dict[str, str] = field(default_factory=dict)  # nom -> type CQL


def parse_schema(text: str) -> list[TableDefinition]:
    text = re.sub(r"--[^\n]*", "", text)  # retire les commentaires
    tables: list[TableDefinition] = []
    for stmt in (s.strip() for s in text.split(";")):
        match = re.match(r"CREATE TABLE IF NOT EXISTS\s+(\w+)\s*\((.*)\)\s*(WITH .*)?$", stmt, re.S | re.I)
        if not match:
            continue
        columns: dict[str, str] = {}
        for line in match.group(2).splitlines():
            col = re.match(r"\s*(\w+)\s+(\w+)\s*,?\s*$", line)
            if col and col.group(1).upper() != "PRIMARY":
                columns[col.group(1).lower()] = col.group(2).lower()
        tables.append(TableDefinition(match.group(1).lower(), stmt + ";", columns))
    return tables


def load_schema(path: Path = SCHEMA_FILE) -> list[TableDefinition]:
    return parse_schema(path.read_text(encoding="utf-8"))


def plan_statements(session, keyspace: str, tables: list[TableDefinition] | None = None) -> list[str]:
    """Instructions nécessaires (CREATE si la table manque, ALTER ADD si des colonnes manquent)."""
    tables = tables if tables is not None else load_schema()
    existing = {
        r.table_name
        for r in session.execute("SELECT table_name FROM system_schema.tables WHERE keyspace_name = %s", (keyspace,))
    }
    statements: list[str] = []
    for table in tables:
        if table.name not in existing:
            statements.append(table.create_statement)
            continue
        present = {
            r.column_name
            for r in session.execute(
                "SELECT column_name FROM system_schema.columns WHERE keyspace_name = %s AND table_name = %s",
                (keyspace, table.name),
            )
        }
        for column, cql_type in table.columns.items():
            if column not in present:
                statements.append(f"ALTER TABLE {table.name} ADD {column} {cql_type};")
    return statements


def apply_statements(session, statements: list[str]) -> None:
    for statement in statements:
        session.execute(statement, timeout=120)
