"""Essais dans un vrai navigateur (facultatif : pip install playwright, puis playwright install chromium).

Usage, avec une installation de demonstration neuve, lancee avec MAIL_MODE_APERCU=true (les codes sont lus dans l'apercu des emails) :
    python scripts/essais_navigateur.py http://127.0.0.1:5000 resultats.json
Ces essais creent des donnees : ne pas les lancer sur une base reelle.
"""
import json
import re
import struct
import sys
import tempfile
import time
import zlib
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = sys.argv[1].rstrip("/")
resultats, erreurs_js = [], []


def essai(numero, titre):
    def decorateur(f):
        ESSAIS.append((numero, titre, f))
        return f
    return decorateur


ESSAIS = []


def png(chemin, cote=300):
    """Image PNG fabriquee sans bibliotheque."""
    bloc = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))  # noqa: E731
    lignes = b"".join(b"\0" + b"".join(
        bytes((x * 255 // cote, y * 255 // cote, 160)) for x in range(cote)) for y in range(cote))
    chemin.write_bytes(b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", struct.pack(">IIBBBBB", cote, cote, 8, 2, 0, 0, 0))
                       + bloc(b"IDAT", zlib.compress(lignes)) + bloc(b"IEND", b""))
    return str(chemin)


def ouvrir(nav, email=None, **options):
    c = nav.new_context(viewport=options.pop("viewport", {"width": 1366, "height": 800}), locale="fr-FR", accept_downloads=True, **options)
    p = c.new_page()
    p.set_default_timeout(15000)
    p.on("pageerror", lambda e: erreurs_js.append(f"{p.url} : {e}"))
    p.on("console", lambda m: erreurs_js.append(f"{p.url} : {m.text}") if m.type == "error" and "status of 40" not in m.text else None)
    p.goto(BASE + "/login")
    if email:
        p.fill("#email", email)
        p.fill("#password", "admin123")
        p.click("form button[type=submit]")
        p.wait_for_url("**/dashboard")
    return p


def dernier_code(nav, adresse):
    """Code lu par l'administrateur dans l'apercu du dernier email ; possible en mode de test seulement."""
    a = ouvrir(nav, "admin@cims.tn")
    a.goto(BASE + "/admin/emails?search=" + adresse)
    chemin = a.locator("[data-apercu-email]").first.get_attribute("data-apercu-email")
    code = re.search(r">(\d{6})</td>", a.request.get(BASE + chemin).text())[1]
    a.context.close()
    return code


@essai(2, "Connexion : œil du mot de passe, erreur affichée, comptes de démonstration, redirection")
def connexion(nav, tmp):
    p = ouvrir(nav)
    p.fill("#password", "abc")
    p.click("[data-voir-mdp]")
    expect(p.locator("#password")).to_have_attribute("type", "text")
    p.fill("#email", "admin@cims.tn")
    p.click("form button[type=submit]")
    expect(p.locator(".alerte.danger")).to_contain_text("incorrect")
    p.click("summary")
    p.click('[data-demo="fatima@cims.tn"]')
    p.click("form button[type=submit]")
    p.wait_for_url("**/employee/dashboard")
    expect(p.locator(".toast-cims")).to_contain_text("Bienvenue")
    p.context.close()


@essai(5, "Inscription : validation en temps réel, robustesse, aperçu de la photo, code reçu, acceptation par l'administrateur")
def inscription(nav, tmp):
    adresse = f"nadia{int(time.time())}@essai.test"
    p = ouvrir(nav)
    p.goto(BASE + "/register")
    p.fill("#email", "pas-un-email")
    p.locator("#email").blur()
    expect(p.locator(".champ.invalide [data-erreur]").first).to_be_visible()
    p.fill("#password", "abc")
    expect(p.locator("[data-niveau]")).to_have_text("Très faible")
    for champ, valeur in (("prenom", "Nadia"), ("nom", "Exemple"), ("email", adresse), ("telephone", "+216 20 000 000"),
                          ("password", "Autre-Bateau42"), ("confirm_password", "Autre-Bateau42")):
        p.fill("#" + champ, valeur)
    expect(p.locator("[data-niveau]")).to_have_text("Forte")
    p.select_option("[name=genre]", "Femme")
    p.select_option("[name=department_id]", index=1)
    p.set_input_files("input[type=file]", png(tmp / "a.png"))
    expect(p.locator('img[alt="Aperçu de votre photo"]')).to_be_visible()
    p.click("form button[type=submit]")
    p.wait_for_url("**/verify-email")
    expect(p.locator("[data-renvoi]")).to_be_disabled()
    expect(p.locator("[data-renvoi-libelle]")).to_contain_text("Nouveau code dans")
    p.keyboard.type("12")
    p.keyboard.press("Backspace")
    p.keyboard.press("Backspace")
    code = dernier_code(nav, adresse)
    p.keyboard.type("0" * 6 if code != "0" * 6 else "1" * 6)     # le sixieme chiffre envoie le formulaire
    expect(p.locator(".alerte.danger")).to_contain_text("4 essai")
    expect(p.locator("[data-code] input").first).to_be_focused()
    p.keyboard.type(code)
    p.wait_for_url("**/activation")
    p.click("[data-verifier]")
    expect(p.locator(".toast-cims").last).to_contain_text("toujours en attente")
    a = ouvrir(nav, "admin@cims.tn")
    a.click('.menu a[href="/admin/activations"]')
    a.click("text=Accepter le compte")
    a.click("#confirmation-oui")
    expect(a.locator(".toast-cims").first).to_contain_text("est activé")
    a.context.close()
    expect(p.locator("h2").first).to_contain_text("est activé")      # la page s'actualise seule
    p.click("text=Se connecter")
    p.fill("#email", adresse)
    p.fill("#password", "Autre-Bateau42")
    p.click("form button[type=submit]")
    p.wait_for_url("**/employee/dashboard")
    p.context.close()


@essai(10, "Mot de passe oublié : code collé dans les cases, nouveau mot de passe, connexion")
def recuperation(nav, tmp):
    p = ouvrir(nav)
    p.click("text=Mot de passe oublié ?")
    p.fill("#email", "sami.exemple@cims.tn")
    p.click("form button[type=submit]")
    p.wait_for_url("**/forgot-password/code")
    code = dernier_code(nav, "sami.exemple@cims.tn")
    p.locator("[data-code] input").first.evaluate("""(c, t) => { const d = new DataTransfer(); d.setData("text", t);
        c.dispatchEvent(new ClipboardEvent("paste", { clipboardData: d, bubbles: true, cancelable: true })); }""", code)
    p.wait_for_url("**/forgot-password/new")
    p.fill("#password", "Autre-Bateau42")
    p.fill("#confirm_password", "Autre-Bateau42")
    p.click("form button[type=submit]")
    p.wait_for_url("**/login")
    expect(p.locator(".toast-cims").first).to_contain_text("Mot de passe modifié")
    p.fill("#email", "sami.exemple@cims.tn")
    p.fill("#password", "Autre-Bateau42")
    p.click("form button[type=submit]")
    p.wait_for_url("**/employee/dashboard")
    p.context.close()


@essai(6, "Profil : bannière ajoutée puis supprimée, présentation enregistrée")
def banniere(nav, tmp):
    p = ouvrir(nav, "ali@cims.tn")
    p.goto(BASE + "/profil")
    with p.expect_navigation():
        p.set_input_files("[name=banniere]", png(tmp / "c.png", 700))
    assert "banniere/image" in p.locator(".profil-couverture").get_attribute("style")
    p.goto(BASE + "/profil?onglet=informations")
    p.fill("#biographie", "Équipe réseau")
    p.click("text=Enregistrer")
    expect(p.locator(".profil-bio")).to_have_text("Équipe réseau")
    p.click('[aria-label="Supprimer la bannière"]')
    p.click("#confirmation-oui")
    expect(p.locator(".profil-couverture > svg")).to_be_visible()
    p.context.close()




@essai(7, "Photo de profil : choix, recadrage, rotation, envoi, affichage")
def photo(nav, tmp):
    p = ouvrir(nav, "ali@cims.tn")
    p.goto(BASE + "/profil")
    p.set_input_files("#photo", png(tmp / "b.png"))
    expect(p.locator(".cropper-crop-box")).to_be_visible()
    p.click('[data-photo="zoom+"]')
    p.click('[data-photo="tourner"]')
    with p.expect_navigation():
        p.click("#photo-envoyer")
    image = p.locator(".profil-photo img")
    expect(image).to_be_visible()
    p.wait_for_function("() => document.querySelector('.profil-photo img').naturalWidth === 400")
    p.context.close()


@essai(8, "Photo de profil : suppression avec confirmation, retour aux initiales")
def suppression(nav, tmp):
    p = ouvrir(nav, "ali@cims.tn")
    p.goto(BASE + "/profil")
    p.locator('form[action="/profil/avatar/supprimer"] button').click()
    expect(p.locator("#confirmation")).to_be_visible()
    p.click("#confirmation-oui")
    expect(p.locator(".profil-photo .avatar")).to_have_text("MA")
    p.context.close()


@essai(14, "Pointage de l'arrivée, pause, reprise puis départ depuis le tableau de bord")
def pointage(nav, tmp):
    p = ouvrir(nav, "fatima@cims.tn")
    avant = p.locator("#horloge small").first.text_content()
    expect(p.locator("#horloge small").first).not_to_have_text(avant)
    for geste in ("arrivee", "pause", "reprise", "depart"):
        bouton = p.locator(f'form[action="/employee/pointage/{geste}"] button')
        if geste == "pause":
            p.get_by_role("button", name="Commencer une pause").click()
            p.select_option("#m-pause [name=genre]", "autre")
            p.click("#m-pause button[type=submit]")
            expect(p.locator("#m-pause .champ.invalide")).to_be_visible()       # « autre » demande une precision
            p.fill("#m-pause [name=motif]", "Appel familial")
            bouton = p.locator("#m-pause button[type=submit]")
        if geste == "depart":
            bouton.click()
            bouton = p.locator("#confirmation-oui")
        with p.expect_navigation():
            bouton.click()
        expect(p.locator(".toast-cims.success").first).to_be_visible()
        if geste == "pause":
            avant = p.locator("[data-chrono]").text_content()
            expect(p.locator("[data-chrono]")).not_to_have_text(avant)
            a = ouvrir(nav, "admin@cims.tn")
            expect(a.locator("#direct")).to_contain_text("Fatima")
            expect(a.locator("#direct")).to_contain_text("Autre")
            a.context.close()
        p.set_viewport_size({"width": 360, "height": 780})
        p.wait_for_function("() => innerWidth === 360 && document.documentElement.scrollWidth <= 360", timeout=5000)     # aucun debordement
        p.set_viewport_size({"width": 1366, "height": 800})
    assert p.locator('.contenu form[action^="/employee/pointage/"] button:enabled').count() == 0, "aucun second pointage possible"
    p.context.close()


@essai(19, "Pointage collectif : présents sans motif, absents avec motif obligatoire, bilan nominatif")
def collectif(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/bulk-attendance")
    with p.expect_response("**/api/employees*"):
        p.fill("#c-date", "2026-01-02")
        p.locator("#c-date").dispatch_event("change")
    p.wait_for_timeout(300)
    lignes = p.locator("#c-liste label")
    total = lignes.count()
    p.fill("#c-recherche", "exemple")
    assert 0 < lignes.count() < total
    p.fill("#c-recherche", "")
    lignes.nth(0).click()
    lignes.nth(1).click()
    expect(p.locator("#c-nb")).to_have_text("2")
    p.click('[data-marquer="presence"]')
    expect(p.locator("#c-motif")).to_be_hidden()
    p.click("#c-confirmer")
    expect(p.locator(".toast-cims.success").first).to_contain_text("2 présence(s) enregistrée(s)")
    expect(p.locator("#c-bilan li")).to_have_count(2)
    p.wait_for_timeout(500)
    p.select_option("#c-statut", "a_saisir")
    lignes.nth(0).click()
    p.click('[data-marquer="absence"]')
    p.click("#c-confirmer")
    expect(p.locator("#m-collectif .champ.invalide")).to_contain_text("Motif")
    p.fill("#c-motif", "Aucune nouvelle ce jour-là")
    p.click("#c-confirmer")
    expect(p.locator("#c-bilan")).to_contain_text("1 absence(s) enregistrée(s), un rapport par personne")
    p.context.close()


@essai(49, "Signature : dessin à la souris, aperçu, autorisation, puis congé accepté avec PDF signé")
def signature(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/signature")
    p.fill("[name=fonction]", "Directrice des ressources humaines")
    z = p.locator("#toile").bounding_box()
    p.mouse.move(z["x"] + 40, z["y"] + 90)
    p.mouse.down()
    for x, y in ((90, 30), (130, 100), (170, 40), (230, 90), (300, 50)):
        p.mouse.move(z["x"] + x, z["y"] + y, steps=4)
    p.mouse.up()
    assert p.locator("#apercu-signature").get_attribute("src").startswith("data:image/png")
    if not p.locator("[name=autoriser]").is_checked():
        p.locator("label", has=p.locator("[name=autoriser]")).click()
    p.click("#f-signature .fin-form button")
    expect(p.locator(".toast-cims.success")).to_contain_text("enregistrée")
    p.goto(BASE + "/admin/leaves")
    p.get_by_role("button", name="Accepter").first.click()
    p.locator(".modal.show button[type=submit], .modal.show #confirmation-oui").first.click()
    expect(p.locator(".toast-cims.success")).to_contain_text("accepté")
    p.goto(BASE + "/admin/documents")
    expect(p.locator("#liste tbody tr").first).to_contain_text("Congé accepté")
    expect(p.locator("#liste tbody tr").first).to_contain_text("Signé")
    lien = p.locator('#liste a[href^="/admin/documents/"]').first.get_attribute("href")
    assert p.request.get(BASE + lien).body()[:4] == b"%PDF"
    p.context.close()


@essai(43, "Double pointage : terminal simulé, identifiant associé, comparaison et décision de l'administrateur")
def terminal(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/terminals")
    p.get_by_role("button", name="Ajouter").first.click()
    nom = f"Accueil {int(time.time()) % 100000}"
    p.fill(".modal.show [name=nom]", nom)
    p.select_option(".modal.show [name=genre]", "simulateur")
    expect(p.locator(".modal.show [name=adresse_ip]")).to_be_hidden()
    p.click(".modal.show button[type=submit]")
    expect(p.locator(".toast-cims.success")).to_be_visible()
    p.wait_for_url("**/admin/terminals/*")
    p.get_by_role("button", name="Associer").first.click()
    p.select_option(".modal.show [name=employee_id]", label="Karim Exemple")
    p.fill(".modal.show [name=identifiant]", "204")
    p.check(".modal.show [name=consentement]")
    p.click(".modal.show button[type=submit]")
    expect(p.locator(".toast-cims.success")).to_contain_text("associé")
    p.fill('form[action$="/simulate"] [name=heure]', "00:05")
    p.select_option('form[action$="/simulate"] [name=sens]', "arrivee")
    p.click('form[action$="/simulate"] button')
    expect(p.locator(".toast-cims").first).to_contain_text("préparé")
    p.get_by_role("button", name="Synchroniser").first.click()
    expect(p.locator(".toast-cims").first).to_contain_text("1 nouveau")
    p.goto(BASE + "/admin/verification")
    ligne = p.locator("#liste tr", has_text="Karim").first
    expect(ligne).to_contain_text("Pointage biométrique uniquement")
    ligne.get_by_role("link", name="Examiner").click()
    p.wait_for_url("**/admin/verification/*/*")
    f = p.locator('form[action$="/confirmer"]')
    f.locator("button").click()
    expect(f.locator(".champ.invalide")).to_be_visible()
    f.locator("[name=motif]").fill("Vu à son poste")
    f.locator("button").click()
    p.click("#confirmation-oui")
    expect(p.locator(".toast-cims.success")).to_be_visible()
    expect(p.locator("main, .contenu").first).to_contain_text("Présence validée manuellement")
    p.context.close()


@essai(46, "Dossier d'absence : bouton « Justifier mon absence », envoi, refus motivé, rapport PDF consulté par l'employé")
def absence(nav, tmp):
    a = ouvrir(nav, "admin@cims.tn")
    a.goto(BASE + "/admin/bulk-attendance")
    with a.expect_response("**/api/employees*"):
        a.fill("#c-date", "2026-01-06")
        a.locator("#c-date").dispatch_event("change")
    a.fill("#c-recherche", "leila")
    a.locator("#c-liste label").first.click()
    a.click('[data-marquer="absence"]')
    a.fill("#c-motif", "Aucun pointage reçu")
    a.click("#c-confirmer")
    expect(a.locator("#c-bilan")).to_contain_text("Leila")
    e = ouvrir(nav, "leila@cims.tn")
    e.locator("a", has_text="Justifier mon absence").first.click()
    e.wait_for_url("**/employee/absences*")
    if not e.locator(".modal.show").count():
        e.wait_for_timeout(600)
    if not e.locator(".modal.show").count():
        e.get_by_role("button", name="Justifier mon absence").first.click()
    e.fill(".modal.show [name=explication]", "Panne de transport")
    e.click(".modal.show button[type=submit]")
    expect(e.locator(".toast-cims.success")).to_contain_text("envoyée")
    a.goto(BASE + "/admin/absences?statut=en_attente&search=leila")
    a.locator("#liste tr", has_text="06/01/2026").locator("[data-bs-toggle=dropdown]").click()
    a.locator(".dropdown-menu.show").get_by_text("Refuser").click()
    a.click(".modal.show button[type=submit]")
    expect(a.locator(".modal.show .champ.invalide")).to_be_visible()
    a.locator(".modal.show [name=commentaire]").fill("Attestation à fournir")
    a.click(".modal.show button[type=submit]")
    expect(a.locator(".toast-cims.success")).to_be_visible()
    e.goto(BASE + "/employee/documents")
    lien = e.locator('a[href^="/mes-documents/"]').first.get_attribute("href")
    assert e.request.get(BASE + lien).body()[:4] == b"%PDF"
    a.context.close()
    e.context.close()


@essai(51, "Journal d'audit : filtres, fenêtre des détails, exports")
def journal(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/audit")
    p.fill("[name=search]", "connexion")
    p.wait_for_timeout(700)
    assert p.locator("#liste tbody tr").count()
    p.get_by_role("button", name="Détails").first.click()
    expect(p.locator(".modal.show")).to_contain_text("Connexion")
    p.locator(".modal.show .fermer").click()
    for format_, debut in (("csv", b"\xef\xbb\xbf"), ("xlsx", b"PK"), ("pdf", b"%PDF")):
        assert p.request.get(f"{BASE}/admin/audit/export.{format_}?search=connexion").body().startswith(debut)
    p.context.close()


@essai(24, "Demande d'autorisation, acceptation par l'administrateur, cloche de notification")
def autorisation(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/authorizations")
    ligne = p.locator("tr", has_text="Leila").first
    ligne.get_by_role("button", name="Accepter").click()
    p.locator(".modal.show button[type=submit], .modal.show #confirmation-oui").first.click()
    expect(p.locator(".toast-cims.success")).to_contain_text("acceptée")
    p.context.close()
    e = ouvrir(nav, "leila@cims.tn")
    expect(e.locator("#pastille")).to_be_visible()
    e.click("#cloche")
    expect(e.locator("#notifs-liste")).to_contain_text("autorisation acceptée")
    e.click("#tout-lire")
    expect(e.locator("#pastille")).to_be_hidden()
    e.context.close()


@essai(26, "Demande de congé : nombre de jours calculé, puis demande visible")
def conge(nav, tmp):
    p = ouvrir(nav, "leila@cims.tn")
    p.goto(BASE + "/employee/leaves")
    p.select_option("[name=type_id]", index=1)
    annee = time.localtime().tm_year + 1
    p.fill("[name=date_debut]", f"{annee}-06-07")
    p.fill("[name=date_fin]", f"{annee}-06-13")
    expect(p.locator("#jours-calcul")).to_contain_text("ouvrable")
    p.click("form[data-jours] .fin-form button, form[data-jours] .btn-principal")
    expect(p.locator(".toast-cims.success")).to_contain_text("Demande envoyée")
    p.context.close()


@essai(29, "Aperçu d'un email avec le logo, dans l'administration")
def email(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/employee/2")
    p.get_by_role("button", name="Écrire").click()
    p.locator(".modal.show [name=sujet]").fill("Réunion de service")
    p.locator(".modal.show [name=message]").fill("Rendez-vous lundi à 10 h.")
    p.locator(".modal.show button[type=submit]").click()
    expect(p.locator(".toast-cims")).to_contain_text("aperçu")
    p.goto(BASE + "/admin/emails")
    p.locator("[data-apercu-email]").first.click()
    cadre = p.frame_locator("#m-apercu iframe")
    expect(cadre.locator("body")).to_contain_text("Rendez-vous lundi")
    assert cadre.locator("img").first.evaluate("i => i.complete && i.naturalWidth > 0")
    p.context.close()


@essai(30, "Téléchargement du rapport mensuel en PDF")
def telechargement(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/reports?type=mensuel")
    p.get_by_role("button", name="Exporter").click()
    with p.expect_download() as d:
        p.get_by_role("link", name=re.compile("PDF")).click()
    assert Path(d.value.path()).read_bytes()[:5] == b"%PDF-"
    p.context.close()


@essai(32, "Recherche globale (Ctrl K) et filtre instantané des employés")
def recherche(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.keyboard.press("Control+k")
    p.keyboard.type("leila")
    expect(p.locator("#recherche-liste a").first).to_contain_text("Leila")
    p.keyboard.press("Enter")
    p.wait_for_url("**/admin/employee/*")
    p.goto(BASE + "/admin/employees")
    p.fill("[name=search]", "karim")
    expect(p.locator("#liste tbody tr")).to_have_count(1)
    assert "search=karim" in p.url
    p.check('#liste [name="ids"]')
    expect(p.locator("#groupe")).to_be_visible()
    p.context.close()


@essai(11, "Fenêtres de saisie : département créé puis modifié, champs préremplis")
def fenetres(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/departments")
    p.get_by_role("button", name="Ajouter").click()
    code = f"Q{int(time.time()) % 100000}"
    p.locator(".modal.show [name=nom]").fill("Qualité " + code)
    p.locator(".modal.show [name=code]").fill(code)
    p.locator(".modal.show button[type=submit]").click()
    expect(p.locator(".toast-cims.success")).to_be_visible()
    p.locator(".departement", has_text=code).get_by_role("button", name="Modifier").click()
    expect(p.locator(".modal.show [name=code]")).to_have_value(code)
    p.context.close()


@essai(36, "Mode sombre : bouton, conservation après rechargement et sur une autre session, contraste")
def sombre(nav, tmp):
    p = ouvrir(nav, "leila@cims.tn", color_scheme="light")
    assert p.locator("html").get_attribute("data-bs-theme") == "light"
    with p.expect_response("**/profil/theme"):
        p.locator("[data-theme-bascule]").first.click()
    p.reload()
    assert p.locator("html").get_attribute("data-bs-theme") == "dark"
    p.context.close()
    p = ouvrir(nav, "leila@cims.tn", color_scheme="light")
    assert p.locator("html").get_attribute("data-bs-theme") == "dark"
    p.evaluate("document.querySelectorAll('.toast-cims').forEach(t => t.remove())")
    p.wait_for_timeout(700)
    faibles = p.evaluate(CONTRASTE)
    assert not faibles, faibles[:5]
    with p.expect_response("**/profil/theme"):
        p.locator("[data-theme-bascule]").first.click()
    p.context.close()


CONTRASTE = """() => {
  const lire = c => { const m = c.match(/[\\d.]+/g).map(Number); return m.length < 4 ? [...m, 1] : m; };
  const lum = c => { const f = c.slice(0, 3).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; }); return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
  const sortie = [];
  for (const e of document.querySelectorAll('.contenu *, .barre *')) {
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim()) || !e.offsetParent || e.closest('.heros,.avatar,.btn,.fc-event,.vide-dessin,[aria-hidden=true]')) continue;
    let fond = null;
    for (let q = e; q; q = q.parentElement) { const s = getComputedStyle(q); if (s.backgroundImage !== 'none') { fond = 'degrade'; break; } const c = lire(s.backgroundColor); if (c[3] > .95) { fond = c; break; } }
    if (!fond || fond === 'degrade') continue;
    const s = getComputedStyle(e), a = lum(lire(s.color)), b = lum(fond), r = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    if (r < 4.5 && !e.closest('.fc-day-other,.inactif,:disabled')) sortie.push(e.textContent.trim().slice(0, 30) + ' ' + r.toFixed(2) + ' ' + e.className);
  }
  return sortie;
}"""

PAGES = {"admin@cims.tn": ["dashboard", "employees", "employee/2", "employee/add", "employees/import", "presences", "presences?vue=calendrier",
                           "bulk-attendance", "absences", "authorizations", "leaves", "departments", "schedules", "reports", "audit", "emails",
                           "settings", "settings?onglet=sauvegardes", "settings?onglet=horaires", "settings?onglet=presences", "verification", "verification?vue=a_traiter",
                           "breaks", "terminals", "administrators", "administrators/1", "signature", "documents", "reports?type=pauses"],
         "fatima@cims.tn": ["dashboard", "presences", "calendar", "absences", "authorizations", "leaves", "breaks", "documents"]}


@essai(37, "Adaptation : 42 pages en 360, 768 et 1366 px, sans débordement horizontal")
def adaptation(nav, tmp):
    ko = []
    for email, pages in PAGES.items():
        p = ouvrir(nav, email)
        prefixe = "/admin/" if "admin" in email else "/employee/"
        for page in [prefixe + x for x in pages] + ["/profil", "/notifications"]:
            p.goto(BASE + page)
            for largeur in (360, 768, 1366):
                p.set_viewport_size({"width": largeur, "height": 800})
                p.wait_for_timeout(60)
                if largeur == 360:
                    doubles = p.evaluate("[...document.querySelectorAll('[id]')].map(e => e.id).filter((x, i, l) => l.indexOf(x) !== i)")
                    ko += [f"{page} : identifiant répété {d}" for d in sorted(set(doubles))]
                for _ in range(10):         # le calendrier et les graphiques se recalent juste apres un redimensionnement
                    deborde = p.evaluate("document.documentElement.scrollWidth - innerWidth") > 1
                    if not deborde:
                        break
                    p.wait_for_timeout(100)
                if deborde:
                    ko.append(f"{page} à {largeur}px")
        p.context.close()
    assert not ko, ko


@essai(37, "Menu en tiroir sur téléphone, menu réduit conservé sur ordinateur")
def menu(nav, tmp):
    p = ouvrir(nav, "ali@cims.tn", viewport={"width": 390, "height": 844})
    p.click("#basculer-menu")
    p.wait_for_timeout(400)
    p.locator("#menu").get_by_role("link", name="Congés").click()
    p.wait_for_url("**/employee/leaves")
    p.context.close()
    p = ouvrir(nav, "ali@cims.tn")
    p.click("#basculer-menu")
    p.reload()
    assert p.locator("#menu").bounding_box()["width"] < 100
    p.context.close()


@essai(38, "Page 404 illustrée avec retour à l'accueil")
def page404(nav, tmp):
    p = ouvrir(nav, "ali@cims.tn")
    p.goto(BASE + "/adresse-inconnue")
    expect(p.locator("body")).to_contain_text("Page introuvable")
    p.locator("a.btn").click()
    p.wait_for_url("**/dashboard")
    p.context.close()


@essai(39, "Sauvegarde créée puis téléchargée depuis les paramètres")
def sauvegarde(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/settings?onglet=sauvegardes")
    p.get_by_role("button", name="Créer une sauvegarde").click()
    expect(p.locator(".toast-cims.success")).to_contain_text("Sauvegarde créée")
    with p.expect_download() as d:
        p.locator('a[href^="/admin/backups/"]').first.click()
    assert Path(d.value.path()).read_bytes()[:2] == b"PK"
    p.context.close()


@essai(40, "Restauration : mot de confirmation et mot de passe demandés, puis reconnexion")
def restauration(nav, tmp):
    p = ouvrir(nav, "admin@cims.tn")
    p.goto(BASE + "/admin/settings?onglet=sauvegardes")
    p.get_by_role("button", name="Restaurer", exact=True).first.click()
    p.locator(".modal.show [name=confirmation]").fill("RESTAURER")
    p.locator(".modal.show [name=password]").fill("admin123")
    p.locator(".modal.show button[type=submit]").click()
    if p.locator("#confirmation.show").count():
        p.click("#confirmation-oui")
    p.wait_for_url("**/login", timeout=20000)
    ouvrir(nav, "admin@cims.tn").context.close()
    p.context.close()


def main():
    choisis = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
    with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
        nav = pw.chromium.launch()
        for numero, titre, f in ESSAIS:
            if choisis and f.__name__ not in choisis:
                continue
            debut, erreur = time.time(), ""
            try:
                f(nav, Path(tmp))
            except Exception as e:  # noqa: BLE001 - chaque echec est consigne
                erreur = f"{type(e).__name__} : {str(e)[:500]}"
            resultats.append({"exigence": numero, "titre": titre, "reussi": not erreur, "erreur": erreur, "duree": round(time.time() - debut, 1)})
            print("OK   " if not erreur else "ECHEC", f.__name__, "-", titre, erreur)
        if not choisis or "console" in choisis:
            resultats.append({"exigence": None, "titre": "Aucune erreur JavaScript ni blocage de sécurité pendant les essais", "reussi": not erreurs_js,
                              "erreur": " | ".join(erreurs_js[:5]), "duree": 0})
        for e in erreurs_js[:10]:
            print("CONSOLE", e)
        nav.close()
    if len(sys.argv) > 2 and sys.argv[2] != "-":
        Path(sys.argv[2]).write_text(json.dumps(resultats, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.exit(0 if all(r["reussi"] for r in resultats) else 1)


if __name__ == "__main__":
    main()
