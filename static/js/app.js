/* Comportements communs a toutes les pages. */
(function () {
  "use strict";
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const racine = document.documentElement;
  const icones = $("#script-app").dataset.icones;
  const icone = (nom) => `<svg class="ic" aria-hidden="true"><use href="${icones}#${nom}"></use></svg>`;
  const jeton = $('meta[name="csrf-token"]').content;
  const cookie = (nom, valeur) => { document.cookie = `${nom}=${valeur};path=/;max-age=31536000;samesite=lax`; };
  const texte = (balise, contenu) => { const e = document.createElement(balise); e.textContent = contenu; return e; };

  /* Appel au serveur : jeton CSRF, reponse JSON, erreurs lisibles. */
  async function appeler(url, options = {}) {
    const entetes = { "X-Requested-With": "fetch", Accept: "application/json", ...(options.headers || {}) };
    if (options.method && options.method !== "GET") entetes["X-CSRFToken"] = jeton;
    let reponse;
    try { reponse = await fetch(url, { credentials: "same-origin", ...options, headers: entetes }); }
    catch { throw new Error("Connexion au serveur impossible."); }
    const donnees = await reponse.json().catch(() => ({}));
    if (!reponse.ok) { const e = new Error(donnees.message || "Une erreur est survenue."); e.statut = reponse.status; e.donnees = donnees; throw e; }
    return donnees;
  }

  function toast(message, ton = "info") {
    const boite = texte("div", "");
    boite.className = `toast-cims ${ton}`;
    boite.innerHTML = icone({ success: "circle-check", danger: "circle-alert", warning: "triangle-alert" }[ton] || "info");
    const bouton = texte("button", "");
    bouton.type = "button"; bouton.setAttribute("aria-label", "Fermer"); bouton.innerHTML = icone("x");
    boite.append(texte("span", message), bouton);
    /* Une erreur reste affichee : on doit pouvoir la relire. Le reste s'efface apres six secondes. */
    const delai = 6000, fixe = ton === "danger" || ton === "warning";
    boite.classList.toggle("fixe", fixe);
    boite.style.setProperty("--delai", delai + "ms");
    const fermer = () => { boite.classList.add("part"); setTimeout(() => boite.remove(), 260); };
    let minuterie = fixe ? 0 : setTimeout(fermer, delai);
    boite.onmouseenter = () => clearTimeout(minuterie);
    boite.onmouseleave = () => { if (!fixe) minuterie = setTimeout(fermer, 2000); };
    bouton.onclick = fermer;
    $("#toasts").append(boite);
  }
  window.CIMS = { $, $$, appeler, toast, icone, texte, jeton };
  $$("template[data-toast]").forEach((t) => toast(t.content.textContent, t.dataset.toast));

  /* Theme */
  const nommer = () => $$("[data-theme-texte]").forEach((e) => { e.textContent = racine.dataset.bsTheme === "dark" ? "Mode clair" : "Mode sombre"; });
  nommer();
  document.addEventListener("theme-change", nommer);
  $$("[data-theme-bascule]").forEach((b) => b.addEventListener("click", () => {
    const suivant = racine.dataset.bsTheme === "dark" ? "light" : "dark";
    window.appliquerTheme(suivant);
    cookie("cims_theme", suivant);
    if ($("#menu")) appeler("/profil/theme", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ theme: suivant }) })
      .catch((e) => toast(e.message, "danger"));
  }));

  /* Menu lateral : tiroir sur petit ecran, reduction sur grand ecran */
  const petit = window.matchMedia("(max-width: 991px)");
  const fermerMenu = () => document.body.classList.remove("menu-ouvert");
  $("#basculer-menu")?.addEventListener("click", () => {
    if (petit.matches) return document.body.classList.toggle("menu-ouvert");
    const reduit = racine.dataset.menu !== "reduit";
    if (reduit) racine.dataset.menu = "reduit"; else delete racine.dataset.menu;
    cookie("cims_menu", reduit ? "reduit" : "ouvert");
  });
  $("[data-fermer-menu]")?.addEventListener("click", fermerMenu);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") fermerMenu(); });
  $(".menu-lien.actif")?.scrollIntoView({ block: "nearest" });

  /* Mots de passe */
  $$("[data-voir-mdp]").forEach((b) => b.addEventListener("click", () => {
    const champ = document.getElementById(b.dataset.voirMdp), visible = champ.type === "password";
    champ.type = visible ? "text" : "password";
    b.setAttribute("aria-pressed", visible);
    b.setAttribute("aria-label", visible ? "Masquer le mot de passe" : "Afficher le mot de passe");
  }));
  const REGLES = { longueur: (v) => v.length >= 10, minuscule: (v) => /[a-z]/.test(v), majuscule: (v) => /[A-Z]/.test(v), chiffre: (v) => /\d/.test(v), special: (v) => /[^A-Za-z0-9]/.test(v) };
  $$("[data-robustesse]").forEach((bloc) => {
    const champ = document.getElementById(bloc.dataset.robustesse);
    champ.addEventListener("input", () => {
      let score = 0;
      for (const [cle, test] of Object.entries(REGLES)) { const ok = test(champ.value); score += ok; $(`[data-regle="${cle}"]`, bloc).classList.toggle("ok", ok); }
      const force = !champ.value ? 0 : Math.max(1, score - 1);
      bloc.dataset.force = force; bloc.dataset.score = score;
      $("[data-niveau]", bloc).textContent = !champ.value ? "–" : bloc.closest(".connexion-page") ? ["Très faible", "Très faible", "Faible", "Moyenne", "Bonne", "Forte"][score] : ["–", "Faible", "Moyen", "Bon", "Solide"][force];
    });
  });

  /* Validation en temps reel ; le serveur refait toujours les controles */
  function controler(champ) {
    const boite = champ.closest(".champ");
    if (!boite || champ.disabled) return true;
    const v = champ.type === "password" ? champ.value : champ.value.trim();
    let erreur = "";
    if (champ.type === "file") {
      const f = champ.files[0];
      if (champ.required && !f) erreur = "Choisissez un fichier.";
      else if (f && f.size > (champ.dataset.max || 5) * 1048576 && !champ.accept.includes(".zip")) erreur = `Le fichier dépasse ${champ.dataset.max} Mo.`;
    } else if (champ.required && !v) erreur = "Ce champ est obligatoire.";
    else if (v && champ.type === "email" && !/^[^\s@]+@[^\s@]+\.[a-z]{2,}$/i.test(v)) erreur = "Adresse email invalide.";
    else if (v && champ.type === "tel" && !/^\+?[0-9][0-9 .-]{6,18}[0-9]$/.test(v)) erreur = "Numéro invalide.";
    else if (v && "fort" in champ.dataset && !Object.values(REGLES).every((r) => r(v))) erreur = "Le mot de passe ne respecte pas toutes les règles.";
    else if (v && champ.dataset.identique && v !== document.getElementById(champ.dataset.identique).value) erreur = "Les mots de passe sont différents.";
    else if (v && champ.minLength > 0 && v.length < champ.minLength) erreur = `${champ.minLength} caractères au minimum.`;
    else if (v && !champ.checkValidity()) erreur = champ.validationMessage;
    boite.classList.toggle("invalide", !!erreur);
    boite.classList.toggle("valide", !erreur && !!v && champ.type !== "file");
    champ.setAttribute("aria-invalid", !!erreur);
    const sortie = $("[data-erreur]", boite);
    if (sortie) sortie.textContent = erreur;
    return !erreur;
  }
  $$("form[data-valider]").forEach((f) => {
    f.noValidate = true;
    const champs = () => $$("input:not([type=hidden]):not([type=checkbox]):not([type=radio]), select, textarea", f).filter((c) => !c.closest("[hidden]"));
    champs().forEach((c) => {
      c.addEventListener("blur", () => { if (c.value) controler(c); });
      c.addEventListener("input", () => { if (c.closest(".champ")?.classList.contains("invalide") || c.dataset.identique) controler(c); });
      c.addEventListener("change", () => controler(c));
    });
    f.controle = () => champs().map((c) => controler(c)).every(Boolean);
    f.addEventListener("submit", (e) => {
      const fautes = champs().filter((c) => !controler(c));
      if (fautes.length) { e.preventDefault(); e.stopImmediatePropagation(); fautes[0].focus(); }
    });
  });

  /* Confirmation avant une action sensible */
  const modale = $("#confirmation");
  if (modale) {
    const fenetre = () => bootstrap.Modal.getOrCreateInstance(modale);
    let enCours = null;
    document.addEventListener("submit", (e) => {
      const f = e.target;
      if (!f.dataset.confirm || f.dataset.confirme) return;
      if (f.controle && !f.controle()) return;        // les champs a corriger sont montres avant toute confirmation
      e.preventDefault(); e.stopPropagation();
      enCours = f;
      $("#confirmation-texte").textContent = f.dataset.confirm;
      $("#confirmation-oui").className = "btn btn-" + (f.dataset.ton || "principal");
      fenetre().show();
    }, true);
    $("#confirmation-oui").addEventListener("click", () => {
      if (!enCours) return;
      enCours.dataset.confirme = "1"; fenetre().hide(); enCours.requestSubmit();
    });
    modale.addEventListener("shown.bs.modal", () => $("#confirmation-oui").focus());
  }

  /* Indicateur de chargement */
  document.addEventListener("submit", (e) => {
    if (e.defaultPrevented) return;
    if (e.target.method === "post") $("#progression")?.classList.add("active");
    const bouton = e.submitter || $("button[type=submit], button:not([type])", e.target);
    if (e.target.hasAttribute("data-attente") && bouton) setTimeout(() => { bouton.classList.add("occupe"); bouton.disabled = true; });
  });
  window.addEventListener("pageshow", () => { $("#progression")?.classList.remove("active"); $$(".btn.occupe").forEach((b) => { b.classList.remove("occupe"); b.disabled = false; }); });

  /* Fichiers : nom affiche et glisser-deposer */
  $$(".depot").forEach((zone) => {
    const champ = $("input", zone), nom = $("[data-nom-fichier]", zone), initial = nom.textContent;
    champ.addEventListener("change", () => { nom.textContent = champ.files[0]?.name || initial; });
    ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, () => zone.classList.add("survole")));
    ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, () => zone.classList.remove("survole")));
  });

  /* Fenetres preremplies par data-champs et data-action */
  function remplir(formulaire, valeurs) {
    for (const [nom, valeur] of Object.entries(valeurs)) {
      for (const c of $$(`[name="${nom}"]`, formulaire)) {
        if (c.type === "checkbox") c.checked = Array.isArray(valeur) ? valeur.map(String).includes(c.value) : !!valeur;
        else c.value = valeur ?? "";
        c.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    $$(".champ", formulaire).forEach((c) => c.classList.remove("invalide", "valide"));
  }
  document.addEventListener("show.bs.modal", (e) => {
    const source = e.relatedTarget, f = $("form", e.target);
    if (!source || !f) return;
    if (source.dataset.action) f.action = source.dataset.action;
    if (source.dataset.champs) { f.reset(); remplir(f, JSON.parse(source.dataset.champs)); }
    if (source.dataset.presence) { f.reset(); f.remplacer.value = "0"; remplir(f, JSON.parse(source.dataset.presence)); }
    for (const [cle, voulu] of [["siVide", false], ["siRempli", true]]) $$(`[data-${cle === "siVide" ? "si-vide" : "si-rempli"}]`, f).forEach((b) => { b.hidden = !!f.elements[b.dataset[cle]].value !== voulu; });
  });
  $$("[data-si-coche]").forEach((b) => {
    const c = b.closest("form").elements[b.dataset.siCoche], suivre = () => { b.hidden = !c.checked; };
    c.addEventListener("change", suivre); suivre();
  });

  /* Blocs lies a la valeur d'un champ : data-si-valeur="champ:a,b" (visible), data-requis-si (obligatoire) */
  function lier(b) {
    const visible = "siValeur" in b.dataset, [nom, liste] = (b.dataset.siValeur || b.dataset.requisSi).split(":"), voulus = liste.split(",");
    const f = b.closest("form"), c = f.elements[nom];
    const suivre = () => {
      const oui = voulus.includes(c.value);
      if (visible) b.hidden = !oui;
      $$("input, select, textarea", b).forEach((x) => { if (!visible || "requis" in x.dataset) x.required = oui; });
      const etoile = !visible && $(".requis", b); if (etoile) etoile.hidden = !oui;
      if (!oui) b.classList.remove("invalide");
    };
    f.addEventListener("change", suivre); f.addEventListener("reset", () => setTimeout(suivre)); suivre();
  }
  $$("[data-si-valeur], [data-requis-si]").forEach(lier);
  const aOuvrir = $("[data-ouvrir]");
  if (aOuvrir) window.addEventListener("load", () => aOuvrir.click());

  /* Detail d'une action du journal */
  const NOMS = { avant: "Avant", apres: "Après", rapport: "Rapport", employes: "Employés", sceau: "Sceau", mode: "Mode", normal: "Horaire normal", ramadan: "Horaire du Ramadan" };
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-detail]");
    if (!b) return;
    const lignes = [...JSON.parse(b.dataset.detail), ...Object.entries(JSON.parse(b.dataset.donnees)).map(([k, v]) => [NOMS[k] || k.replaceAll("_", " "), v])];
    $("#m-detail .fiche").replaceChildren(...lignes.map(([n, v]) => { const d = document.createElement("div"); d.append(texte("dt", n), texte("dd", v === true ? "Oui" : v === false ? "Non" : v === "" || v === null ? "–" : v)); return d; }));
    bootstrap.Modal.getOrCreateInstance($("#m-detail")).show();
  });

  /* Listes : filtres instantanes, sans recharger la page */
  function brancherListe() {
    const groupe = $("#groupe");
    if (!groupe) return;
    const cases = () => $$('input[name="ids"]:not(:disabled)');
    const compter = () => { const n = cases().filter((c) => c.checked).length; groupe.hidden = !n; $("[data-nb]", groupe).textContent = n; };
    cases().forEach((c) => c.addEventListener("change", compter));
    $("[data-tout]")?.addEventListener("change", (e) => { cases().forEach((c) => { c.checked = e.target.checked; }); compter(); });
    const lie = $("[data-si-geste]", groupe);
    groupe.geste.addEventListener("change", () => { lie.hidden = groupe.geste.value !== lie.dataset.siGeste; });
  }
  brancherListe();
  $$("form[data-instantane]").forEach((f) => {
    const cible = f.dataset.instantane, interne = f.closest(cible);
    let minuterie, numero = 0;
    const adresse = () => { const p = new URLSearchParams(new FormData(f)); [...p].forEach(([k, v]) => { if (!v) p.delete(k); }); const tri = new URLSearchParams(location.search); ["tri", "ordre"].forEach((k) => tri.has(k) && p.set(k, tri.get(k))); return location.pathname + (p.size ? "?" + p : ""); };
    const lancer = async () => {
      const url = adresse(), moi = ++numero;
      if (interne) { location.assign(url); return; }
      const zone = $(cible); zone.classList.add("charge");
      try {
        const page = new DOMParser().parseFromString(await (await fetch(url, { credentials: "same-origin" })).text(), "text/html");
        if (moi !== numero) return;
        const neuve = $(cible, page);
        if (!neuve) { location.assign(url); return; }
        zone.replaceWith(neuve); history.replaceState(null, "", url); brancherListe();
        const liens = $$(".page-actions a[download]"), nouveaux = $$(".page-actions a[download]", page);
        liens.forEach((l, i) => { if (nouveaux[i]) l.href = nouveaux[i].getAttribute("href"); });
        const puces = $(".puces"), autres = $(".puces", page); if (puces && autres && !puces.closest(cible)) puces.replaceWith(autres);
      } catch { toast("Le filtre n'a pas pu être appliqué.", "danger"); zone.classList.remove("charge"); }
    };
    f.addEventListener("input", (e) => { if (e.target.type !== "search" || interne) return; clearTimeout(minuterie); minuterie = setTimeout(lancer, 260); });
    f.addEventListener("change", (e) => { if (e.target.type !== "search" || interne) lancer(); });
    f.addEventListener("submit", (e) => { e.preventDefault(); lancer(); });
  });
  $$("form[data-auto]").forEach((f) => f.addEventListener("change", () => f.requestSubmit()));
  $$("[data-periode]").forEach((b) => b.addEventListener("click", () => {
    const f = b.closest("form"), a = new Date(), iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const j = (a.getDay() + 6) % 7;
    const [d, z] = { semaine: [new Date(a.getFullYear(), a.getMonth(), a.getDate() - j), new Date(a.getFullYear(), a.getMonth(), a.getDate() - j + 6)], mois: [new Date(a.getFullYear(), a.getMonth(), 1), new Date(a.getFullYear(), a.getMonth() + 1, 0)], annee: [new Date(a.getFullYear(), 0, 1), new Date(a.getFullYear(), 11, 31)] }[b.dataset.periode];
    f.debut.value = iso(d); f.fin.value = iso(z); f.requestSubmit();
  }));
  $("[data-imprimer]")?.addEventListener("click", () => window.print());

  /* Recherche globale */
  const champ = $("#recherche"), liste = $("#recherche-liste");
  if (champ) {
    let minuterie, actif = -1, numero = 0;
    const fermer = () => { liste.hidden = true; champ.setAttribute("aria-expanded", "false"); actif = -1; };
    const chercher = async () => {
      const q = champ.value.trim(), moi = ++numero;
      if (!q) return fermer();
      try {
        const lignes = await appeler("/api/recherche?q=" + encodeURIComponent(q));
        if (moi !== numero) return;
        liste.replaceChildren(...(lignes.length ? lignes.map((l, i) => {
          const a = document.createElement("a"); a.href = l.url; a.id = "resultat-" + i; a.setAttribute("role", "option"); a.innerHTML = icone(l.icone);
          const s = texte("span", ""); s.append(texte("strong", l.titre), texte("small", l.detail)); a.append(s); return a;
        }) : [texte("p", "Aucun résultat")]));
        liste.hidden = false; champ.setAttribute("aria-expanded", "true"); actif = -1;
      } catch (e) { toast(e.message, "danger"); }
    };
    champ.addEventListener("input", () => { clearTimeout(minuterie); minuterie = setTimeout(chercher, 180); });
    champ.addEventListener("focus", () => { if (champ.value) chercher(); });
    champ.addEventListener("keydown", (e) => {
      const liens = $$("a", liste);
      if (e.key === "Escape") return fermer();
      if (e.key === "Enter" && liens.length) { e.preventDefault(); return liens[Math.max(0, actif)].click(); }
      if (!["ArrowDown", "ArrowUp"].includes(e.key) || !liens.length) return;
      e.preventDefault(); actif = (actif + (e.key === "ArrowDown" ? 1 : -1) + liens.length) % liens.length;
      liens.forEach((l, i) => l.setAttribute("aria-selected", i === actif)); champ.setAttribute("aria-activedescendant", liens[actif].id); liens[actif].scrollIntoView({ block: "nearest" });
    });
    document.addEventListener("click", (e) => { if (!e.target.closest(".recherche")) fermer(); });
    document.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); champ.focus(); champ.select(); } });
  }

  /* Cloche de notifications, actualisee toutes les 30 secondes */
  const pastille = $("#pastille");
  if (pastille) {
    const zone = $("#notifs-liste"); let connues = null;
    const actualiser = async () => {
      if (document.hidden) return;
      try {
        const d = await appeler("/api/notifications");
        pastille.hidden = !d.non_lues; pastille.textContent = d.non_lues > 99 ? "99+" : d.non_lues;
        const compteur = $('[data-nb="activations"]');
        if (compteur && d.activations !== null) { compteur.textContent = d.activations; compteur.hidden = !d.activations; }
        const premiere = d.dernieres[0];
        if (connues !== null && premiere && premiere.id > connues && !premiere.lu) toast(premiere.titre);
        connues = premiere ? premiere.id : 0;
        zone.replaceChildren(...(d.dernieres.length ? d.dernieres.map((n) => {
          const a = document.createElement("a"); a.className = "notif" + (n.lu ? "" : " non-lue"); a.href = n.lien || "/notifications";
          a.append(texte("strong", n.titre), texte("span", n.message), texte("small", n.date));
          a.addEventListener("click", async (e) => { e.preventDefault(); if (!n.lu) await appeler(`/notifications/${n.id}/lire`, { method: "POST" }).catch(() => {}); location.assign(a.href); });
          return a;
        }) : [Object.assign(texte("p", "Aucune notification"), { className: "notifs-attente" })]));
      } catch (e) { if (e.statut === 401) location.reload(); }
    };
    actualiser(); setInterval(actualiser, 30000);
    document.addEventListener("visibilitychange", actualiser);
    $("#tout-lire").addEventListener("click", () => appeler("/notifications/tout-lire", { method: "POST" }).then(actualiser).catch((e) => toast(e.message, "danger")));
  }

  /* Apercu d'un email */
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-apercu-email]");
    if (!b) return;
    $("#m-apercu iframe").src = b.dataset.apercuEmail;
    bootstrap.Modal.getOrCreateInstance($("#m-apercu")).show();
  });

  /* Code a six chiffres : les cases alimentent un champ unique, envoye des que le code est complet */
  const zoneCode = $("[data-code]");
  if (zoneCode) {
    const cases = $$("input", zoneCode), reel = $("#code"), formulaire = zoneCode.closest("form");
    const placer = (chiffres, depart) => {
      chiffres.split("").slice(0, cases.length - depart).forEach((c, i) => { cases[depart + i].value = c; });
      cases[Math.min(depart + chiffres.length, cases.length - 1)].focus();
    };
    const recomposer = () => {
      reel.value = cases.map((c) => c.value).join("");
      cases.forEach((c) => c.toggleAttribute("data-rempli", !!c.value));
      if (reel.value.length === cases.length && !formulaire.dataset.parti) { formulaire.dataset.parti = "1"; formulaire.requestSubmit(); }
    };
    cases.forEach((c, i) => {
      c.addEventListener("focus", () => c.select());
      c.addEventListener("input", () => { const v = c.value.replace(/\D/g, ""); c.value = ""; if (v) placer(v, i); recomposer(); });
      c.addEventListener("keydown", (e) => {
        if (e.key === "Backspace" && !c.value && i) { e.preventDefault(); cases[i - 1].value = ""; cases[i - 1].focus(); recomposer(); }
        if (e.key === "ArrowLeft" && i) { e.preventDefault(); cases[i - 1].focus(); }
        if (e.key === "ArrowRight" && i < cases.length - 1) { e.preventDefault(); cases[i + 1].focus(); }
      });
      c.addEventListener("paste", (e) => { e.preventDefault(); placer(e.clipboardData.getData("text").replace(/\D/g, ""), 0); recomposer(); });
    });
    formulaire.addEventListener("submit", (e) => { if (reel.value.length < cases.length) { e.preventDefault(); e.stopPropagation(); toast(`Saisissez les ${cases.length} chiffres du code.`, "warning"); cases[reel.value.length].focus(); } });
    window.addEventListener("pageshow", () => { delete formulaire.dataset.parti; });
    cases[0].focus();
    const renvoi = $("[data-renvoi]"), libelle = $("[data-renvoi-libelle]"), initial = libelle.textContent, fin = Date.now() + renvoi.dataset.renvoi * 1000;
    const tic = () => {
      const reste = Math.ceil((fin - Date.now()) / 1000);
      renvoi.disabled = reste > 0;
      libelle.textContent = reste > 0 ? `Nouveau code dans ${reste} s` : initial;
      if (reste > 0) setTimeout(tic, 500);
    };
    tic();
  }

  /* Demande de compte : la page suit la decision de l'administrateur */
  const suivi = $("[data-activation]");
  if (suivi && suivi.dataset.activation === "attente") {
    const verifier = async (e) => {
      const bouton = e?.currentTarget;
      e?.preventDefault?.();
      if (!bouton && document.hidden) return;
      bouton?.classList.add("occupe");
      try {
        const d = await appeler(suivi.dataset.url);
        if (d.etat !== "attente") { location.reload(); return; }
        $("[data-verifie]", suivi).textContent = d.heure;
        if (bouton) toast("Votre demande est toujours en attente.");
      } catch (cause) {
        if (cause.statut === 401) { location.assign("/login"); return; }
        if (bouton) toast(cause.message, "danger");
      }
      bouton?.classList.remove("occupe");
    };
    $("[data-verifier]", suivi).addEventListener("click", verifier);
    setInterval(verifier, 8000);
    document.addEventListener("visibilitychange", () => verifier());
  }

  /* Connexion et inscription */
  $$("[data-demo]").forEach((b) => b.addEventListener("click", () => { $("#email").value = b.dataset.demo; $("#password").value = "admin123"; $("#password").focus(); }));
  const photo = $("[data-apercu]");
  if (photo) {
    const cible = document.getElementById(photo.dataset.apercu), retirer = $("#photo-retirer"), depart = cible.innerHTML;
    const initiales = () => { if (photo.files[0]) return; const l = ($("#prenom").value.trim()[0] || "") + ($("#nom").value.trim()[0] || ""); if (l) cible.textContent = l.toUpperCase(); else cible.innerHTML = depart; };
    photo.addEventListener("change", () => {
      const f = photo.files[0];
      if (f && (!/^image\/(jpeg|png|webp)$/.test(f.type) || f.size > 5242880)) { photo.value = ""; toast("Choisissez une image JPG, PNG ou WebP de 5 Mo maximum.", "danger"); }
      if (photo.files[0]) { const i = new Image(); i.alt = "Aperçu de votre photo"; i.src = URL.createObjectURL(photo.files[0]); cible.replaceChildren(i); } else initiales();
      retirer.hidden = !photo.files[0];
    });
    retirer.addEventListener("click", () => { photo.value = ""; retirer.hidden = true; cible.innerHTML = depart; initiales(); });
    ["#prenom", "#nom"].forEach((s) => $(s).addEventListener("input", initiales)); initiales();
  }

  /* Demande de conge : nombre de jours calcule par le serveur */
  const conge = $("form[data-jours]");
  if (conge) {
    const sortie = $("#jours-calcul"), type = conge.type_id, piece = $("input[type=file]", conge);
    const calculer = async () => {
      if (!conge.date_debut.value || !conge.date_fin.value) { sortie.hidden = true; return; }
      try { const d = await appeler(`/api/jours-ouvrables?debut=${conge.date_debut.value}&fin=${conge.date_fin.value}`); sortie.textContent = `${d.jours} jour(s) ouvrable(s)`; }
      catch (e) { sortie.textContent = e.message; }
      sortie.hidden = false;
    };
    [conge.date_debut, conge.date_fin].forEach((c) => c.addEventListener("change", calculer));
    type.addEventListener("change", () => { piece.required = "justificatif" in (type.selectedOptions[0]?.dataset || {}); });
  }
})();
