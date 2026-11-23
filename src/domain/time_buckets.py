"""Calculs de jour / tranche temporelle (bucket) utilisés comme clés de partition.

Tout est exprimé en UTC : un même instant donne toujours la même partition,
quel que soit le fuseau horaire de l'ordinateur capteur.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

BUCKET_MINUTES = 10
MAX_BUCKETS_PER_QUERY = 1008  # 7 jours de tranches de 10 min : garde-fou


def to_utc(value: datetime) -> datetime:
    """Convertit une date *avec fuseau* en UTC. Refuse les dates naïves (ambiguës)."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("La date doit contenir un fuseau horaire (utiliser UTC).")
    return value.astimezone(timezone.utc)


def day_of(value: datetime) -> date:
    return to_utc(value).date()


def bucket_start_of(value: datetime, minutes: int = BUCKET_MINUTES) -> datetime:
    """Début de la tranche de `minutes` minutes contenant `value` (ex. 12:47 -> 12:40)."""
    utc = to_utc(value)
    return utc.replace(minute=(utc.minute // minutes) * minutes, second=0, microsecond=0)


def days_between(start: datetime, end: datetime) -> list[date]:
    """Jours UTC couverts par [start, end], du plus récent au plus ancien."""
    if end < start:
        raise ValueError("La fin de période précède le début.")
    first, last = day_of(start), day_of(end)
    return [last - timedelta(days=i) for i in range((last - first).days + 1)]


def buckets_between(start: datetime, end: datetime, minutes: int = BUCKET_MINUTES) -> list[datetime]:
    """Tranches couvrant [start, end], de la plus récente à la plus ancienne."""
    if end < start:
        raise ValueError("La fin de période précède le début.")
    first, last = bucket_start_of(start, minutes), bucket_start_of(end, minutes)
    count = int((last - first) / timedelta(minutes=minutes)) + 1
    if count > MAX_BUCKETS_PER_QUERY:
        raise ValueError(
            f"Période trop longue ({count} tranches > {MAX_BUCKETS_PER_QUERY}). Réduisez-la."
        )
    return [last - timedelta(minutes=minutes * i) for i in range(count)]
