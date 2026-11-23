"""Point UNIQUE de branchement sur la connexion Astra DB existante.

On n'a PAS réimplémenté la connexion : on appelle `cassandra_connection.py` de l'équipe.
Comme son API exacte n'était pas visible lors de l'écriture de ce code, `open_session`
accepte les formes courantes (fonction get_session/create_session/connect, ou classe
CassandraConnection avec .connect()/.session). Si la vôtre diffère, ajustez UNIQUEMENT ici.
"""
from __future__ import annotations

import importlib

from src.infrastructure.database.cassandra_noise_repository import CassandraNoiseRepository

_MODULE = "src.infrastructure.database.cassandra_connection"
_FUNCTIONS = ("get_session", "create_session", "connect", "get_cassandra_session", "open_session")
_CLASSES = ("CassandraConnection",)


def _to_session(obj):
    if hasattr(obj, "execute") and hasattr(obj, "prepare"):
        return obj
    session = getattr(obj, "session", None)
    if session is not None and hasattr(session, "execute"):
        return session
    if callable(getattr(obj, "connect", None)):
        return _to_session(obj.connect())
    raise TypeError(f"Objet de connexion non reconnu : {type(obj).__name__}")


def open_session():
    module = importlib.import_module(_MODULE)
    for name in _FUNCTIONS:
        fn = getattr(module, name, None)
        if callable(fn):
            return _to_session(fn())
    for name in _CLASSES:
        cls = getattr(module, name, None)
        if cls is not None:
            return _to_session(cls())
    raise RuntimeError(
        f"Aucune fonction/classe de connexion reconnue dans {_MODULE}. "
        f"Adaptez src/bootstrap.py (attendu : {', '.join(_FUNCTIONS)})."
    )


def keyspace_of(session) -> str:
    return session.keyspace or "noise_monitoring"


def open_repository() -> tuple[object, CassandraNoiseRepository]:
    session = open_session()
    return session, CassandraNoiseRepository(session)
