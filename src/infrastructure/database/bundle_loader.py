"""Chargement du Secure Connect Bundle Astra DB, quelle que soit sa forme de stockage.

Formes acceptées :
- variable d'environnement ASTRA_DB_SECURE_CONNECT_BUNDLE_B64 : Base64 du ZIP (recommandé sur Render) ;
- fichier : vrai ZIP (usage local historique) ou fichier texte contenant le Base64 du ZIP.

Aucune fonction ici n'affiche ni ne journalise le contenu du bundle. Les messages d'erreur ne
donnent que des diagnostics non sensibles (taille, type détecté, position d'un caractère invalide).
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

ENV_B64 = "ASTRA_DB_SECURE_CONNECT_BUNDLE_B64"
ZIP_MAGIC = b"PK\x03\x04"
REQUIRED_MEMBER = "config.json"  # présent dans tout bundle Astra ; lu par le driver
_WHITESPACE = re.compile(r"\s+")


class BundleError(ValueError):
    """Bundle absent, altéré ou invalide."""


@dataclass(frozen=True)
class LoadedBundle:
    content: bytes
    source: str  # description non sensible de l'origine

    @property
    def fingerprint(self) -> str:
        """8 premiers caractères du SHA-256 : permet de comparer deux copies sans rien révéler."""
        return hashlib.sha256(self.content).hexdigest()[:8]

    def describe(self) -> str:
        return f"{self.source}, {len(self.content)} octets, empreinte {self.fingerprint}"


def to_base64(content: bytes) -> str:
    """Base64 ASCII sur une seule ligne, prêt à coller dans une variable d'environnement."""
    return base64.b64encode(content).decode("ascii")


def _clean_b64_text(text: str) -> str:
    """Tolère les défauts de copier-coller : BOM, guillemets, sauts de ligne, espaces."""
    text = text.lstrip("﻿").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        text = text[1:-1]
    return _WHITESPACE.sub("", text)


def _diagnose(cleaned: str) -> str:
    bad = next((i for i, ch in enumerate(cleaned) if ord(ch) > 127), None)
    if bad is not None:
        ch = cleaned[bad]
        label = "U+FFFD (caractère de remplacement)" if ch == "�" else f"U+{ord(ch):04X}"
        return (
            f"contient un caractère non ASCII {label} à la position {bad} : la valeur a été altérée avant "
            "d'arriver (ZIP collé tel quel dans un champ texte, mauvais encodage, éditeur de texte). "
            "Régénérez-la avec scripts/encode_bundle_for_render.py"
        )
    return "n'est pas du Base64 valide (caractères hors alphabet ou valeur tronquée)"


def validate_zip(data: bytes, source: str) -> bytes:
    if not data.startswith(ZIP_MAGIC) or not zipfile.is_zipfile(io.BytesIO(data)):
        raise BundleError(f"{source} : le contenu n'est pas un ZIP ({len(data)} octets).")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if REQUIRED_MEMBER not in archive.namelist():
            raise BundleError(f"{source} : ZIP sans {REQUIRED_MEMBER}, ce n'est pas un Secure Connect Bundle Astra.")
        if archive.testzip() is not None:
            raise BundleError(f"{source} : archive ZIP corrompue.")
    return data


def decode_b64_bundle(text: str, source: str) -> bytes:
    cleaned = _clean_b64_text(text)
    if not cleaned:
        raise BundleError(f"{source} est vide.")
    try:
        data = base64.b64decode(cleaned, validate=True)
    except ValueError:  # binascii.Error en est une sous-classe ; on ne rechaîne pas (pas de fuite)
        raise BundleError(f"{source} {_diagnose(cleaned)} (longueur {len(cleaned)}).") from None
    return validate_zip(data, source)


def read_bundle_file(path: Path | str) -> bytes:
    """Lit un fichier qui est soit un vrai ZIP, soit le Base64 d'un ZIP."""
    path = Path(path)
    raw = path.read_bytes()
    source = f"Fichier {path.name}"
    if raw.startswith(ZIP_MAGIC):
        return validate_zip(raw, source)
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise BundleError(
            f"{source} : encodé en UTF-16 (typique de PowerShell 5.1 avec '>'). "
            "Utilisez scripts/encode_bundle_for_render.py ou le ZIP d'origine."
        )
    # errors="replace" : un octet illisible devient U+FFFD, ce qui permet de le localiser dans le message.
    return decode_b64_bundle(raw.decode("utf-8", errors="replace"), source)


def load_bundle(b64_value: str | None, file_path: Path | str | None) -> LoadedBundle:
    """Variable Base64 en priorité ; sinon fichier. Une variable invalide n'est PAS ignorée en silence."""
    if b64_value and b64_value.strip():
        return LoadedBundle(
            decode_b64_bundle(b64_value, f"La variable {ENV_B64}"), f"variable {ENV_B64}"
        )
    if file_path:
        path = Path(file_path)
        if path.is_file():
            return LoadedBundle(read_bundle_file(path), f"fichier {path.name}")
        raise BundleError(
            f"Secure Connect Bundle introuvable : {path}. Sur un serveur, définissez la variable {ENV_B64}."
        )
    raise BundleError(
        f"Aucun Secure Connect Bundle configuré : définissez {ENV_B64} (serveur) "
        "ou ASTRA_DB_SECURE_CONNECT_BUNDLE (fichier local)."
    )
