"""Tests hors ligne du chargeur de bundle (faux ZIP, aucun secret, aucun réseau)."""
import base64
import io
import zipfile

import pytest

from src.infrastructure.database.bundle_loader import (
    ENV_B64, BundleError, decode_b64_bundle, load_bundle, read_bundle_file, to_base64, validate_zip)


def make_zip(members=None) -> bytes:
    members = members or {"config.json": b'{"demo": true}', "ca.crt": b"A" * 2000, "identity.jks": bytes(range(256)) * 10}
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()


ZIP = make_zip()
B64 = base64.b64encode(ZIP).decode("ascii")


@pytest.mark.parametrize("variant", [
    B64, B64 + "\n", B64 + "\r\n", "﻿" + B64, f'"{B64}"', f"'{B64}'", "  " + B64 + "  ",
    "\n".join(B64[i:i + 76] for i in range(0, len(B64), 76)),
])
def test_decode_accepts_common_copy_paste_variants(variant):
    assert decode_b64_bundle(variant, "x") == ZIP


def test_replacement_character_gives_precise_error_without_leaking():
    corrupted = B64[:100] + "�" + B64[100:]
    with pytest.raises(BundleError) as exc:
        decode_b64_bundle(corrupted, "La variable X")
    message = str(exc.value)
    assert "U+FFFD" in message and "position 100" in message and "altérée" in message
    assert B64[:20] not in message and B64[90:110] not in message


def test_binary_zip_pasted_as_text_is_detected():
    with pytest.raises(BundleError, match="non ASCII|pas un ZIP|Base64"):
        decode_b64_bundle(ZIP.decode("utf-8", errors="replace"), "x")


def test_utf16_file_is_rejected_explicitly(tmp_path):
    path = tmp_path / "bundle.txt"
    path.write_bytes(b"\xff\xfe" + B64.encode("utf-16-le"))
    with pytest.raises(BundleError, match="UTF-16"):
        read_bundle_file(path)


def test_file_can_be_real_zip_or_base64_text(tmp_path):
    real = tmp_path / "b.zip"
    real.write_bytes(ZIP)
    text = tmp_path / "b.txt"
    text.write_text(B64 + "\n", encoding="utf-8")
    bom = tmp_path / "bom.txt"
    bom.write_bytes(b"\xef\xbb\xbf" + B64.encode("ascii"))
    assert read_bundle_file(real) == read_bundle_file(text) == read_bundle_file(bom) == ZIP


def test_non_bundle_payloads_are_rejected():
    with pytest.raises(BundleError, match="pas un ZIP"):
        decode_b64_bundle(base64.b64encode(b"hello world").decode(), "x")
    with pytest.raises(BundleError, match="config.json"):
        validate_zip(make_zip({"autre.txt": b"x"}), "x")


def test_truncated_and_empty_values_are_rejected():
    with pytest.raises(BundleError):
        decode_b64_bundle(B64[:-37], "x")
    with pytest.raises(BundleError, match="vide"):
        decode_b64_bundle(" \n ", "x")


def test_load_bundle_priority_and_errors(tmp_path):
    other = make_zip({"config.json": b"{}"})
    path = tmp_path / "b.zip"
    path.write_bytes(other)
    from_env = load_bundle(B64, path)
    assert from_env.content == ZIP and ENV_B64 in from_env.source  # la variable l'emporte
    assert load_bundle("   ", path).content == other  # variable vide -> fichier
    with pytest.raises(BundleError, match=ENV_B64):
        load_bundle(None, tmp_path / "absent.zip")
    with pytest.raises(BundleError, match="Aucun"):
        load_bundle(None, None)
    with pytest.raises(BundleError):  # variable invalide : pas de repli silencieux sur le fichier
        load_bundle("@@@@", path)


def test_fingerprint_and_roundtrip():
    loaded = load_bundle(B64, None)
    assert len(loaded.fingerprint) == 8 and loaded.fingerprint in loaded.describe()
    assert to_base64(ZIP).startswith("UEsD") and decode_b64_bundle(to_base64(ZIP), "x") == ZIP
