/* Pointage collectif : on selectionne, puis on marque present ou absent. */
(function () {
  "use strict";
  const { $, $$, appeler, toast, texte } = window.CIMS, liste = $("#c-liste"), choisis = new Set();
  const TONS = { absent: "danger", absence_non_justifiee: "danger", en_retard: "alerte", depart_anticipe: "alerte", present: "succes", conge: "info", teletravail: "info", autorise: "info", en_pause: "info", absence_justifiee: "info" };
  const fenetre = () => bootstrap.Modal.getOrCreateInstance($("#m-collectif"));
  let ouverte = Promise.resolve();
  let equipe = [], mode = "presence", numero = 0;
  const modifiable = (e) => e.saisie || e.absence_possible;
  const present = (e) => ["present", "en_retard", "depart_anticipe", "teletravail", "autorise", "en_pause"].includes(e.statut);
  const FILTRES = { a_saisir: modifiable, presents: present, absents: (e) => e.statut.startsWith("absen"), repos: (e) => ["repos", "ferie"].includes(e.statut) };
  const visibles = () => {
    const q = $("#c-recherche").value.trim().toLowerCase(), f = FILTRES[$("#c-statut").value];
    return equipe.filter((e) => e.statut !== "conge" && (!f || f(e)) && `${e.nom} ${e.matricule} ${e.departement}`.toLowerCase().includes(q));
  };

  function compter() {
    const possibles = visibles().filter(modifiable), pris = possibles.filter((e) => choisis.has(e.id)).length;
    $("#c-nb").textContent = choisis.size;
    $("#c-vider").hidden = !choisis.size;
    $$("[data-marquer]").forEach((b) => { b.disabled = !choisis.size; });
    $("#c-tout").checked = !!possibles.length && pris === possibles.length;
    $("#c-tout").indeterminate = pris > 0 && pris < possibles.length;
    $("#c-tout").disabled = !possibles.length;
  }
  function afficher() {
    const lignes = visibles();
    liste.replaceChildren(...lignes.map((e) => {
      const l = document.createElement("label"), c = document.createElement("input"), a = texte("span", e.initiales), i = texte("span", ""), b = texte("span", e.libelle);
      c.type = "checkbox"; c.value = e.id; c.disabled = !modifiable(e); c.checked = choisis.has(e.id);
      c.addEventListener("change", () => { choisis[c.checked ? "add" : "delete"](e.id); compter(); });
      a.className = `avatar teinte-${e.teinte}`; if (e.avatar) { const p = new Image(); p.src = e.avatar; p.alt = ""; a.replaceChildren(p); }
      i.className = "infos"; i.append(texte("strong", e.nom), texte("small", [e.matricule, e.departement].filter(Boolean).join(" · ")));
      b.className = "badge-cims ton-" + (TONS[e.statut] || "neutre");
      l.append(c, a, i, b); return l;
    }));
    if (!lignes.length) liste.append(Object.assign(texte("p", "Aucun employé ne correspond."), { className: "note" }));
    compter();
  }
  async function charger() {
    const moi = ++numero, q = new URLSearchParams({ date: $("#c-date").value });
    if ($("#c-departement").value) q.set("departement", $("#c-departement").value);
    try {
      const recu = await appeler("/api/employees?" + q);
      if (moi !== numero) return;
      equipe = recu; choisis.clear();
      const conges = equipe.filter((e) => e.statut === "conge"), n = $("#c-conges");
      $("#c-resume").textContent = `${equipe.filter(present).length} présent(s) · ${equipe.filter(modifiable).length} à saisir`;
      n.hidden = !conges.length; n.textContent = `En congé approuvé, hors pointage : ${conges.map((e) => e.nom).join(", ")}.`;
      afficher();
    } catch (e) { toast(e.message, "danger"); }
  }

  $$("[data-marquer]").forEach((b) => b.addEventListener("click", () => {
    mode = b.dataset.marquer;
    const pris = equipe.filter((e) => choisis.has(e.id)), bons = pris.filter((e) => (mode === "presence" ? e.saisie : e.absence_possible)), ecartes = pris.filter((e) => !bons.includes(e));
    if (!bons.length) return toast(mode === "absence" ? "Aucune absence n'est possible pour cette sélection (repos ou absence déjà enregistrée)." : "Ces personnes ont déjà une présence ou une absence enregistrée.", "warning");
    const correction = mode === "presence" && bons.some((e) => e.correction), motif = mode === "absence" || correction;
    $("#m-collectif-t").textContent = mode === "presence" ? `Marquer ${bons.length} présent(s)` : `Marquer ${bons.length} absent(s)`;
    $("#c-noms").textContent = bons.map((e) => e.nom).join(", ");
    $("#c-ignores").hidden = !ecartes.length; $("#c-ignores span").textContent = `Non concerné(s) : ${ecartes.map((e) => `${e.nom} (${e.libelle.toLowerCase()})`).join(", ")}.`;
    $$("[data-bloc]").forEach((x) => { x.hidden = x.dataset.bloc === "motif" ? !motif : x.dataset.bloc !== mode; });
    $('label[for="c-motif"]').firstChild.textContent = correction ? "Motif de la correction " : "Motif de l'absence ";
    $("#c-form").reset(); $("#c-heure").value = bons[0].heure || "08:30";
    $$(".champ", $("#c-form")).forEach((c) => c.classList.remove("invalide", "valide"));
    $("#c-confirmer").className = `btn btn-${mode === "presence" ? "principal" : "danger"}`;
    $("#c-confirmer").dataset.ids = JSON.stringify(bons.map((e) => e.id));
    ouverte = new Promise((ok) => $("#m-collectif").addEventListener("shown.bs.modal", ok, { once: true }));      // Bootstrap ignore une fermeture demandee pendant l'ouverture
    fenetre().show();
  }));
  $("#c-form").addEventListener("submit", async (e) => {
    if (e.defaultPrevented) return;
    e.preventDefault(); e.stopPropagation();
    const bouton = $("#c-confirmer"); bouton.classList.add("occupe"); bouton.disabled = true;
    try {
      const r = await appeler("/admin/bulk-attendance", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ mode, date: $("#c-date").value, time: $("#c-heure").value, depart: $("#c-depart").value, motif: $("#c-motif").value, commentaire: $("#c-commentaire").value, ids: JSON.parse(bouton.dataset.ids) }) });
      await ouverte; fenetre().hide(); toast(r.message, r.refus.length ? "warning" : "success"); bilan(r); await charger();
    } catch (err) { toast(err.message, "danger"); }
    bouton.classList.remove("occupe"); bouton.disabled = false;
  });
  function bilan(r) {
    const zone = $("#c-bilan"), contenu = $("[data-contenu]", zone), noms = (titre, l) => { const u = document.createElement("ul"); u.className = "note"; u.append(...l.map((x) => texte("li", x))); return [texte("h3", titre), u]; };
    contenu.replaceChildren(...(r.faits.length ? noms(`${r.reussis} ${mode === "presence" ? "présence(s) enregistrée(s)" : "absence(s) enregistrée(s), un rapport par personne"}`, r.faits) : []), ...(r.refus.length ? noms(`${r.refus.length} non traité(s)`, r.refus.map((x) => `${x.nom} : ${x.raison}`)) : []));
    zone.hidden = false; zone.scrollIntoView({ block: "nearest" });
  }
  $("#c-bilan-fermer").addEventListener("click", () => { $("#c-bilan").hidden = true; });
  $("#c-tout").addEventListener("change", (e) => { visibles().filter(modifiable).forEach((x) => choisis[e.target.checked ? "add" : "delete"](x.id)); afficher(); });
  $("#c-vider").addEventListener("click", () => { choisis.clear(); afficher(); });
  $("#c-recherche").addEventListener("input", afficher); $("#c-statut").addEventListener("change", afficher);
  ["#c-date", "#c-departement"].forEach((s) => $(s).addEventListener("change", charger));
  charger();
})();
