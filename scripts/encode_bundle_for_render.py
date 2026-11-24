"""Prépare la valeur de ASTRA_DB_SECURE_CONNECT_BUNDLE_B64 pour Render, SANS l'afficher.

    python scripts/encode_bundle_for_render.py
        lit config/secure-connect-noise-monitoring.zip (ZIP réel ou Base64), vérifie que c'est un vrai
        bundle Astra, puis copie le Base64 dans le presse-papiers (Windows).
    python scripts/encode_bundle_for_render.py --bundle autre.zip
    python scripts/encode_bundle_for_render.py --out C:\\temp\\bundle.b64
        écrit un fichier ASCII HORS du dépôt Git (refusé s'il est dans le projet).

Évite les pièges d'encodage de PowerShell (UTF-16 avec '>', BOM, retours à la ligne).
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.infrastructure.database.bundle_loader import ENV_B64, BundleError, read_bundle_file, to_base64  # noqa: E402

DEFAULT_BUNDLE = ROOT / "config" / "secure-connect-noise-monitoring.zip"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bundle", type=Path, default=DEFAULT_BUNDLE)
    parser.add_argument("--out", type=Path, default=None, help="fichier de sortie hors du dépôt")
    args = parser.parse_args()

    bundle = args.bundle.resolve()
    try:
        content = read_bundle_file(bundle)
    except FileNotFoundError:
        print(f"Fichier introuvable : {bundle}")
        return 1
    except BundleError as exc:
        print(f"Bundle inutilisable : {exc}")
        print("Retéléchargez le Secure Connect Bundle depuis la console Astra DB et placez-le dans config/.")
        return 1

    encoded = to_base64(content)
    print(f"Bundle valide : {len(content)} octets -> Base64 de {len(encoded)} caractères "
          f"(début attendu UEsD, obtenu {encoded[:4]}).")

    if args.out:
        target = args.out.resolve()
        if target == ROOT or ROOT in target.parents:
            print("Refusé : n'écrivez pas ce fichier dans le dépôt Git (risque de commit d'un secret).")
            return 1
        target.write_text(encoded, encoding="ascii")
        print(f"Écrit dans {target} (ASCII, une seule ligne). Supprimez-le après usage.")
        return 0

    clip = shutil.which("clip")
    if not clip:
        print("Presse-papiers indisponible (commande 'clip' absente) : utilisez --out avec un dossier hors du projet.")
        return 1
    subprocess.run([clip], input=encoded.encode("ascii"), check=True)
    print(f"Copié dans le presse-papiers (contenu non affiché). Collez-le avec Ctrl+V dans Render, "
          f"variable {ENV_B64}.")
    print("Le presse-papiers contient maintenant un secret : copiez autre chose ensuite.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
