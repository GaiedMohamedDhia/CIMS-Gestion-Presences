"""Extrait de la planche Lucide les seules icones utilisees par l'application.

Usage : python scripts/preparer_icones.py chemin/vers/lucide-static/sprite.svg
"""
import re
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
MOT = r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*"


def utilisees(connues):
    """Tout mot entre guillemets, dans un fichier d'interface, qui porte le nom d'une icone Lucide."""
    noms = set()
    for motif in ("templates/**/*.html", "static/js/*.js", "cims/api/*.py"):
        for f in RACINE.glob(motif):
            noms |= set(re.findall(rf"[\"']({MOT})[\"']", f.read_text(encoding="utf-8")))
    return noms & connues


def main(source):
    symboles = dict(re.findall(r'<symbol id="([^"]+)">(.*?)</symbol>', Path(source).read_text(encoding="utf-8"), re.S))
    noms = sorted(utilisees(set(symboles)))
    corps = "\n".join(f'<symbol id="{n}" viewBox="0 0 24 24">{re.sub(chr(92) + "s+", " ", symboles[n]).strip()}</symbol>' for n in noms)
    cible = RACINE / "static" / "vendor" / "lucide" / "icones.svg"
    cible.write_text(f'<!-- Lucide 0.460.0, licence ISC -->\n<svg xmlns="http://www.w3.org/2000/svg">\n{corps}\n</svg>\n', encoding="utf-8")
    print(len(noms), "icones,", cible.stat().st_size, "octets")


if __name__ == "__main__":
    main(sys.argv[1])
