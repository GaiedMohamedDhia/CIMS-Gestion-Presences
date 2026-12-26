"""Mise en page commune a tous les PDF : en-tete CIMS, contenu, signature, QR code et pied de page."""
from io import BytesIO
from xml.sax.saxutils import escape

from flask import current_app
from PIL import Image as ImagePil
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..utils.temps import maintenant
from .reglages import reglage

MARINE, BLEU, TURQUOISE, GRIS = "#102347", "#0866A0", "#14B8BA", "#64748B"


def _c(hexa):
    return colors.HexColor(hexa)


NORMAL = ParagraphStyle("n", fontName="Helvetica", fontSize=8.8, leading=11.6, textColor=_c("#1E293B"))
DOUX = ParagraphStyle("d", parent=NORMAL, textColor=_c(GRIS))
PETIT = ParagraphStyle("p", parent=DOUX, fontSize=7.2, leading=9)
GRAS = ParagraphStyle("g", parent=NORMAL, fontName="Helvetica-Bold")
TITRE = ParagraphStyle("t", fontName="Helvetica-Bold", fontSize=17, leading=21, textColor=_c(MARINE))
SECTION = ParagraphStyle("s", fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=_c(BLEU))
CHIFFRE = ParagraphStyle("c", fontName="Helvetica-Bold", fontSize=13, leading=16, textColor=_c(BLEU))
CELLULE = ParagraphStyle("e", fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.white)


def _p(texte, style=NORMAL):
    return Paragraph(escape(str(texte)).replace("\n", "<br/>"), style)


def _largeurs(colonnes, lignes, totale):
    """Chaque colonne garde la place de son mot le plus long ; le reste suit la longueur des textes."""
    minima, poids = [], []
    for c, titre in enumerate(colonnes):
        mots = [m for ligne in lignes for m in str(ligne[c]).split()]
        long = max((stringWidth(m, "Helvetica", 8.8) for m in sorted(set(mots), key=len)[-12:]), default=0)
        minima.append(min(totale / 4, 13 + max(long, *(stringWidth(m, "Helvetica-Bold", 8.5) for m in str(titre).split() or [""]))))
        poids.append(min(34, max(len(str(ligne[c])) for ligne in [colonnes, *lignes])))
    reste = totale - sum(minima)
    if reste <= 0:
        return [totale * m / sum(minima) for m in minima]
    return [m + reste * p / sum(poids) for m, p in zip(minima, poids)]


def _qr(adresse, cote=24 * mm):
    code = QrCodeWidget(adresse, barLevel="M")
    x0, y0, x1, y1 = code.getBounds()
    dessin = Drawing(cote, cote, transform=[cote / (x1 - x0), 0, 0, cote / (y1 - y0), 0, 0])
    dessin.add(code)
    return dessin


def _ajuster(contenu, largeur, hauteur):
    with ImagePil.open(BytesIO(contenu)) as i:
        echelle = min(largeur / i.width, hauteur / i.height)
        return Image(BytesIO(contenu), i.width * echelle, i.height * echelle, mask="auto")


def _fiche(titre, lignes, largeur):
    corps = [[_p(n, DOUX), _p(valeur if valeur not in (None, "") else "–")] for n, valeur in lignes]
    table = Table(corps, colWidths=[largeur * .34, largeur * .66])
    table.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -2), .4, _c("#E2E8F0")),
                               ("BACKGROUND", (0, 0), (-1, -1), _c("#F8FAFC")), ("TOPPADDING", (0, 0), (-1, -1), 3.6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 3.6)]))
    return [_p(titre, SECTION), Spacer(1, 1.5 * mm), table, Spacer(1, 4 * mm)]


def _bas(signature, reference, adresse, largeur, scelle):
    """Zone finale : signataire, image, cachet, reference et QR code."""
    if signature and signature.get("image"):
        texte = [_p("Signature", SECTION), _p(signature["nom"], GRAS), _p(signature["fonction"]), _p(f"Signé le {signature['date']:%d/%m/%Y à %H:%M}", DOUX)]
        image = _ajuster(signature["image"], 46 * mm, 22 * mm)
    else:
        texte = [_p("Signature", SECTION)]
        if signature:
            texte += [_p(signature["nom"], GRAS), _p(signature["fonction"])]
        texte.append(_p("Document non signé : aucune signature électronique n'est autorisée pour cet administrateur.", DOUX))
        image = ""
    cachet = _ajuster(signature["cachet"], 28 * mm, 26 * mm) if signature and signature.get("cachet") and signature.get("image") else ""
    zone = Table([[texte, image, cachet, [_qr(adresse)]]], colWidths=[largeur - 110 * mm, 48 * mm, 34 * mm, 28 * mm])
    zone.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEABOVE", (0, 0), (-1, 0), 1, _c(TURQUOISE)),
                              ("TOPPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (0, 0), 0), ("RIGHTPADDING", (-1, 0), (-1, 0), 0)]))
    note = f"Référence : {reference}. Le QR code ouvre la page de vérification du document."
    if signature and signature.get("image"):
        note += " La signature affichée est une image, pour usage interne."
    if scelle:
        note += f" {scelle}"
    return KeepTogether([Spacer(1, 7 * mm), zone, _p(note, PETIT)])


def fabriquer(titre, reference, adresse, sous_titre="", stats=(), fiches=(), colonnes=(), lignes=(), signature=None, scelle="", vide=True):
    sortie = BytesIO()
    page = landscape(A4) if len(colonnes) > 6 else A4
    doc = SimpleDocTemplate(sortie, pagesize=page, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=12 * mm, bottomMargin=17 * mm,
                            title=f"{titre} {reference}", author=reglage("etablissement_nom"), subject=reference)
    logo = current_app.static_folder + "/images/logo-cims-email.png"
    textes = [_p(reglage("etablissement_nom"), DOUX), _p(titre, TITRE)]
    if sous_titre:
        textes.append(_p(sous_titre))
    textes.append(_p(f"Référence {reference} · Généré le {maintenant():%d/%m/%Y à %H:%M}", DOUX))
    entete = Table([[Image(logo, 22 * mm, 22 * mm), textes]], colWidths=[27 * mm, doc.width - 27 * mm])
    entete.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("LINEBELOW", (0, 0), (-1, -1), 1.4, _c(TURQUOISE)), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    elements = [entete, Spacer(1, 5 * mm)]
    if stats:
        bloc = Table([[[_p(valeur, CHIFFRE), _p(n, DOUX)] for n, valeur in stats]], colWidths=[doc.width / len(stats)] * len(stats))
        bloc.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), _c("#F1F5F9")), ("TOPPADDING", (0, 0), (-1, -1), 7),
                                  ("BOTTOMPADDING", (0, 0), (-1, -1), 7), ("INNERGRID", (0, 0), (-1, -1), 3, colors.white)]))
        elements += [bloc, Spacer(1, 5 * mm)]
    for nom, contenu in fiches:
        elements += _fiche(nom, contenu, doc.width)
    if lignes:
        contenu = [[_p(c, CELLULE) for c in colonnes]] + [[_p(c) for c in ligne] for ligne in lignes]
        tableau = Table(contenu, colWidths=_largeurs(colonnes, lignes, doc.width), repeatRows=1)
        tableau.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), _c(MARINE)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, _c("#F8FAFC")]),
            ("LINEBELOW", (0, 1), (-1, -1), .4, _c("#E2E8F0")), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
        elements.append(tableau)
    elif colonnes and vide:
        elements.append(_p("Aucune donnée pour cette période."))
    elements.append(_bas(signature, reference, adresse, doc.width, scelle))
    pied = reglage("rapport_pied")

    def bas_de_page(toile, document):
        toile.saveState()
        toile.setFont("Helvetica", 7.5)
        toile.setFillColor(_c(GRIS))
        toile.drawString(14 * mm, 9 * mm, f"{pied[:100]} · {reference}")
        toile.drawRightString(page[0] - 14 * mm, 9 * mm, f"Page {document.page}")
        toile.restoreState()

    doc.build(elements, onFirstPage=bas_de_page, onLaterPages=bas_de_page)
    return sortie.getvalue()
