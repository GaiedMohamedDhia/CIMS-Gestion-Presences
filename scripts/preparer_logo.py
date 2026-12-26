"""Prepare les declinaisons du logo CIMS a partir du fichier fourni.

Le logo n'est pas redessine : la version transparente est obtenue en isolant
les pixels blancs du fichier d'origine (symbole + texte), agrandis pour rester
nets sur les ecrans haute densite.

Usage : python scripts/preparer_logo.py chemin/vers/logo.jpeg
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

IMAGES = Path(__file__).resolve().parent.parent / "static" / "images"
ZONE = (78, 56, 440, 412)       # symbole, sigle et intitule complet
SYMBOLE = (86, 56, 412, 326)    # symbole et sigle, pour les petits formats
SEUIL_BAS, SEUIL_HAUT = 145, 215


def masque(image, zone, echelle=4):
    """Opacite deduite du canal rouge, faible dans tout le fond bleu-turquoise."""
    rouge = image.crop(zone).split()[0]
    rouge = rouge.resize((rouge.width * echelle, rouge.height * echelle), Image.LANCZOS)
    rouge = rouge.filter(ImageFilter.GaussianBlur(2.2))
    ecart = SEUIL_HAUT - SEUIL_BAS
    return rouge.point(lambda v: max(0, min(255, int((v - SEUIL_BAS) * 255 / ecart))))


def teinter(alpha, couleur):
    sortie = Image.new("RGBA", alpha.size, couleur + (0,))
    sortie.putalpha(alpha)
    return sortie


def arrondir(image, rayon):
    grand = Image.new("L", (image.width * 4, image.height * 4), 0)
    ImageDraw.Draw(grand).rounded_rectangle((0, 0, grand.width - 1, grand.height - 1), rayon * 4, fill=255)
    sortie = image.convert("RGBA")
    sortie.putalpha(grand.resize(image.size, Image.LANCZOS))
    return sortie


def main(source):
    IMAGES.mkdir(parents=True, exist_ok=True)
    original = Image.open(source).convert("RGB")
    original.save(IMAGES / "logo-cims-original.webp", lossless=True)
    net = original.resize((1000, 1000), Image.LANCZOS).filter(ImageFilter.UnsharpMask(1.4, 60, 2))
    arrondir(net, 110).resize((512, 512), Image.LANCZOS).save(IMAGES / "logo-cims-carre.png", optimize=True)
    arrondir(net, 110).resize((200, 200), Image.LANCZOS).save(IMAGES / "logo-cims-email.png", optimize=True)
    complet = masque(original, ZONE)
    teinter(complet, (255, 255, 255)).save(IMAGES / "logo-cims.png", optimize=True)
    teinter(complet, (16, 35, 71)).save(IMAGES / "logo-cims-marine.png", optimize=True)
    # Favicon : le symbole blanc d'origine sur le fond d'origine.
    fond = original.resize((256, 256), Image.LANCZOS).filter(ImageFilter.GaussianBlur(26))
    symbole = teinter(masque(original, SYMBOLE), (255, 255, 255))
    symbole.thumbnail((224, 224), Image.LANCZOS)
    icone = fond.convert("RGBA")
    icone.alpha_composite(symbole, ((256 - symbole.width) // 2, (256 - symbole.height) // 2))
    icone = arrondir(icone.convert("RGB"), 52)
    icone.save(IMAGES / "favicon.png", optimize=True)
    icone.save(IMAGES / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128)])
    for f in sorted(IMAGES.iterdir()):
        print(f.name, f.stat().st_size, "octets")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
