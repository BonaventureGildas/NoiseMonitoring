"""Fausse session Cassandra pour les tests unitaires (aucun réseau)."""
from collections import namedtuple


class FakeFuture:
    def __init__(self, error=None):
        self._error = error

    def result(self):
        if self._error:
            raise self._error
        return []


class FakePrepared:
    def __init__(self, query):
        self.query = query

    @property
    def table(self):
        parts = self.query.split()
        return parts[parts.index("INTO") + 1] if "INTO" in parts else None


class FakeSession:
    keyspace = "noise_monitoring"

    def __init__(self):
        self.inserts: list[tuple[str, tuple]] = []   # (table, params)
        self.executed: list[tuple[str, tuple]] = []  # (query, params)
        self.fail_tables: dict[str, int] = {}        # table -> nb d'échecs restants
        self.rows: list = []

    def prepare(self, query):
        return FakePrepared(query)

    def _maybe_fail(self, stmt):
        table = getattr(stmt, "table", None)
        if table and self.fail_tables.get(table, 0) > 0:
            self.fail_tables[table] -= 1
            return RuntimeError(f"échec simulé sur {table}")
        return None

    def execute_async(self, stmt, params=()):
        err = self._maybe_fail(stmt)
        if not err:
            self.inserts.append((stmt.table, params))
        return FakeFuture(err)

    def execute(self, stmt, params=()):
        query = stmt.query if isinstance(stmt, FakePrepared) else stmt
        err = self._maybe_fail(stmt) if isinstance(stmt, FakePrepared) else None
        if err:
            raise err
        self.executed.append((query, params))
        if isinstance(stmt, FakePrepared) and stmt.table and query.startswith("INSERT"):
            self.inserts.append((stmt.table, params))
            return []
        return list(self.rows)


Row = namedtuple(
    "Row",
    "sensor_id measured_at reading_id noise_level rms hostname ip_address received_at sample_rate_hz window_duration_ms",
)
