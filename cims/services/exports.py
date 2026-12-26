"""Ecriture d'un tableau en CSV ou Excel ; les PDF passent par le service des documents."""
import csv
from io import BytesIO, StringIO

from flask import current_app, send_file
from flask_login import current_user
from openpyxl import Workbook
from openpyxl.drawing.image import Image as ImageExcel
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from ..extensions import db
from ..utils.fichiers import lire_prive
from ..utils.temps import maintenant
from .documents import rapport_tableau
from .reglages import reglage

MARINE, BLEU = "#102347", "#0866A0"
TYPES_MIME = {"csv": "text/csv; charset=utf-8", "pdf": "application/pdf",
              "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}


def _logo():
    return current_app.static_folder + "/images/logo-cims-email.png"


def neutraliser(valeur):
    """Un tableur execute les cellules qui commencent par = + - @ : on les transforme en texte."""
    if isinstance(valeur, str) and valeur and valeur[0] in "=+-@\t\r":
        return "'" + valeur
    return valeur


def vers_csv(rapport):
    flux = StringIO()
    ecrivain = csv.writer(flux, delimiter=";")
    ecrivain.writerow(rapport["colonnes"])
    ecrivain.writerows([[neutraliser(c) for c in ligne] for ligne in rapport["lignes"]])
    return flux.getvalue().encode("utf-8-sig")


def vers_xlsx(rapport):
    classeur = Workbook()
    feuille = classeur.active
    feuille.title = rapport["titre"][:31]
    largeur = len(rapport["colonnes"])
    image = ImageExcel(_logo())
    image.width = image.height = 74
    feuille.add_image(image, "A1")
    for n, (texte, police) in enumerate([
            (reglage("etablissement_nom"), Font(size=11, color="64748B")),
            (rapport["titre"], Font(size=16, bold=True, color=MARINE[1:])),
            (" · ".join(filter(None, [rapport["periode"], rapport["cible"]])), Font(size=11)),
            (f"Généré le {maintenant():%d/%m/%Y à %H:%M}", Font(size=9, color="64748B"))], start=1):
        feuille.cell(n, 2, texte).font = police
    for n, (nom, valeur) in enumerate(rapport["stats"], start=1):
        feuille.cell(6, n, nom).font = Font(size=9, color="64748B")
        feuille.cell(7, n, neutraliser(valeur)).font = Font(bold=True, size=12, color=BLEU[1:])
        feuille.cell(7, n).alignment = Alignment(horizontal="left")
    trait = Border(bottom=Side(style="thin", color="E2E8F0"))
    for c, nom in enumerate(rapport["colonnes"], start=1):
        case = feuille.cell(9, c, nom)
        case.font, case.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor=MARINE[1:])
        case.alignment = Alignment(vertical="center")
    for ligne_no, ligne in enumerate(rapport["lignes"], start=10):
        for c, valeur in enumerate(ligne, start=1):
            case = feuille.cell(ligne_no, c, neutraliser(valeur))
            case.border = trait
    for c in range(1, largeur + 1):
        contenu = [str(rapport["colonnes"][c - 1])] + [str(ligne[c - 1]) for ligne in rapport["lignes"]]
        feuille.column_dimensions[get_column_letter(c)].width = min(42, max(14, max(map(len, contenu)) + 3))
    feuille.row_dimensions[9].height = 22
    feuille.freeze_panes = "A10"
    if rapport["lignes"]:
        feuille.auto_filter.ref = f"A9:{get_column_letter(largeur)}{9 + len(rapport['lignes'])}"
    feuille.page_setup.orientation, feuille.page_setup.fitToWidth = "landscape", 1
    feuille.page_setup.fitToHeight = 0
    feuille.sheet_properties.pageSetUpPr.fitToPage = True
    sortie = BytesIO()
    classeur.save(sortie)
    return sortie.getvalue()


def telecharger(rapport, format_, nom):
    """Un PDF recoit une reference, la signature autorisee et un QR code, puis il est conserve."""
    if format_ == "pdf":
        document = rapport_tableau(rapport, current_user._get_current_object())
        db.session.commit()
        contenu = lire_prive("documents", document.fichier)
    else:
        contenu = {"csv": vers_csv, "xlsx": vers_xlsx}[format_](rapport)
    return send_file(BytesIO(contenu), mimetype=TYPES_MIME[format_], as_attachment=True,
                     download_name=f"cims_{nom}_{maintenant():%Y%m%d}.{format_}", max_age=0)
