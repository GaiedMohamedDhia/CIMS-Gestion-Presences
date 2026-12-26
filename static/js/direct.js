/* Situation en direct : relue sur le serveur toutes les 15 secondes. Les chronometres avancent entre deux lectures. */
(function () {
  "use strict";
  const { $, $$, appeler, texte } = window.CIMS, zone = $("#direct");
  if (!zone) return;
  const lire = (t) => Date.parse(t + "Z"), deux = (n) => String(n).padStart(2, "0");
  let decalage = 0;
  const chrono = (debut) => { const s = Math.max(0, Math.floor((performance.now() + decalage - debut) / 1000)); return `${deux(Math.floor(s / 3600))}:${deux(Math.floor(s / 60) % 60)}:${deux(s % 60)}`; };
  const rien = (t) => Object.assign(texte("p", t), { className: "note" });

  function pauses(liste) {
    const cible = $("[data-pauses]", zone);
    if (!cible) return;
    if (!liste.length) return cible.replaceChildren(rien("Personne n'est en pause."));
    const ul = document.createElement("ul"); ul.className = "liste-simple";
    ul.append(...liste.map((p) => {
      const li = document.createElement("li"), qui = texte("div", ""), a = texte("span", p.initiales), t = texte("strong", "");
      a.className = `avatar teinte-${p.teinte}`; qui.className = "grandit";
      qui.append(texte("strong", p.nom), texte("small", `${p.motif} · depuis ${p.heure} · pause n° ${p.nombre} du jour`));
      t.className = "chrono"; t.dataset.debut = lire(p.debut); li.append(a, qui, t); return li;
    }));
    cible.replaceChildren(ul); battre();
  }
  function battre() { $$("[data-debut].chrono", zone).forEach((c) => { c.textContent = chrono(Number(c.dataset.debut)); }); }

  async function lireServeur() {
    if (document.hidden) return;
    try {
      const d = await appeler(zone.dataset.url);
      decalage = lire(d.serveur) - performance.now();
      const stats = { ...d.stats, au_travail: d.stats.au_travail - d.stats.en_pause };
      $$("[data-direct]").forEach((e) => { const v = String(stats[e.dataset.direct]); if (e.textContent !== v) { e.textContent = v; e.classList.add("change"); setTimeout(() => e.classList.remove("change"), 900); } });
      $("[data-heure]", zone).textContent = d.heure;
      pauses(d.pauses);
      $("[data-mouvements]", zone)?.replaceChildren(...(d.mouvements.length ? d.mouvements.map((m) => {
        const li = document.createElement("li"), g = texte("div", ""), b = texte("span", m.quoi);
        b.className = `badge-cims ton-${m.ton}`; g.append(texte("strong", m.nom), texte("small", m.heure)); li.append(g, b); return li;
      }) : [rien("Aucun mouvement aujourd'hui.")]));
    } catch (e) { if (e.statut === 401) location.reload(); }
  }
  lireServeur(); setInterval(lireServeur, 15000); setInterval(battre, 1000);
  document.addEventListener("visibilitychange", lireServeur);
})();
