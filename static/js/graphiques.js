/* Graphiques Chart.js. Couleurs lues dans la feuille de style, pour suivre le theme. */
(function () {
  "use strict";
  const { $, appeler, toast, texte } = window.CIMS, zone = $("#graphiques");
  if (!zone) return;
  const graphes = {};
  let donnees = null;
  const couleur = (nom) => getComputedStyle(document.documentElement).getPropertyValue(nom).trim();

  function dessiner(id, config, vide) {
    const toile = document.getElementById(id);
    if (!toile) return;
    graphes[id]?.destroy();
    $(".graphe-vide", toile.parentElement)?.remove();
    toile.hidden = vide;
    if (vide) { const p = texte("p", "Aucune donnée pour cette période"); p.className = "graphe-vide"; toile.parentElement.append(p); return; }
    toile.setAttribute("role", "img");
    toile.setAttribute("aria-label", resumer(config));
    graphes[id] = new Chart(toile, config);
  }
  const resumer = (c) => c.data.datasets.map((d) => `${d.label || "Valeurs"} : ` + c.data.labels.map((l, i) => `${l} ${d.data[i]}`).join(", ")).join(". ");

  function options(extra = {}) {
    const grille = { color: couleur("--bord") }, encre = couleur("--texte-2");
    return { responsive: true, maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, animation: { duration: matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 600 },
      plugins: { legend: { position: "bottom", labels: { color: encre, usePointStyle: true, pointStyle: "rectRounded", boxWidth: 9, boxHeight: 9, padding: 16 } }, tooltip: { backgroundColor: "#102347", padding: 11, cornerRadius: 9, titleColor: "#fff", bodyColor: "#E3EEF8", borderColor: "#34496D", borderWidth: 1 }, ...(extra.plugins || {}) },
      scales: extra.scales === null ? undefined : { x: { grid: { display: false }, ticks: { color: encre, maxRotation: 0, autoSkipPadding: 14 }, border: { color: couleur("--bord") }, ...(extra.x || {}) }, y: { beginAtZero: true, grid: grille, ticks: { color: encre, precision: 0, maxTicksLimit: 6 }, border: { display: false }, ...(extra.y || {}) } }, ...(extra.racine || {}) };
  }
  const barres = (g) => ({ type: "bar", data: { labels: g.etiquettes, datasets: [["À l’heure", g.a_lheure, "--serie-1"], ["En retard", g.retards, "--serie-3"], ["Absences", g.absences, "--serie-4"]].map(([label, data, c]) => ({ label, data, backgroundColor: couleur(c), borderColor: couleur("--surface"), borderWidth: 1, borderRadius: 4, maxBarThickness: 30 })) }, options: options({ x: { stacked: true }, y: { stacked: true } }) });
  const nul = (g) => ![...g.a_lheure, ...g.retards, ...g.absences].some(Boolean);

  const couper = (t) => { const i = t.length > 18 ? t.lastIndexOf(" ", Math.ceil(t.length * .6)) : -1; return i > 0 ? [t.slice(0, i), t.slice(i + 1)] : t; };
  function tout() {
    Chart.defaults.font.family = "Inter, system-ui, sans-serif"; Chart.defaults.font.size = 12;
    const d = donnees;
    document.querySelectorAll("[data-pas]").forEach((e) => { e.textContent = d.periode.pas === "jour" ? "Par jour" : "Par semaine (date du lundi)"; });
    dessiner("g-periode", barres(d.periode), nul(d.periode));
    dessiner("g-mois", barres(d.mois), nul(d.mois));
    const total = d.repartition.valeurs.reduce((a, b) => a + b, 0);
    dessiner("g-repartition", { type: "doughnut", data: { labels: d.repartition.etiquettes.map((e, i) => `${e} (${d.repartition.valeurs[i]})`), datasets: [{ label: "Jours", data: d.repartition.valeurs, backgroundColor: ["--serie-1", "--serie-3", "--serie-2", "--serie-4"].map(couleur), borderColor: couleur("--surface"), borderWidth: 3 }] }, options: options({ scales: null, racine: { cutout: "66%" }, plugins: { tooltip: { callbacks: { label: (c) => ` ${c.raw} jour(s), ${total ? Math.round(100 * c.raw / total) : 0} %` } } } }) }, !total);
    if (d.departements) dessiner("g-departements", { type: "bar", data: { labels: d.departements.etiquettes.map(couper), datasets: [{ label: "Taux de présence", data: d.departements.taux, backgroundColor: couleur("--serie-1"), borderRadius: 4, maxBarThickness: 18 }] }, options: options({ racine: { indexAxis: "y" }, plugins: { legend: { display: false }, tooltip: { callbacks: { label: (c) => ` ${String(c.raw).replace(".", ",")} %` } } }, x: { min: 0, max: 100, grid: { color: couleur("--bord") }, ticks: { color: couleur("--texte-2"), callback: (v) => v + " %" } }, y: { grid: { display: false } } }) }, !d.departements.taux.length);
    dessiner("g-retards", { type: "line", data: { labels: d.periode.etiquettes, datasets: [{ label: "Retards", data: d.periode.retards, borderColor: couleur("--serie-3"), backgroundColor: couleur("--serie-3") + "22", fill: true, borderWidth: 2, tension: 0, pointRadius: d.periode.etiquettes.length > 20 ? 0 : 4, pointHoverRadius: 6 }] }, options: options({ plugins: { legend: { display: false } } }) }, !d.periode.etiquettes.length);
  }

  const q = new URLSearchParams({ debut: zone.dataset.debut, fin: zone.dataset.fin });
  if (zone.dataset.departement) q.set("departement", zone.dataset.departement);
  appeler(`${zone.dataset.url}?${q}`).then((d) => { donnees = d; tout(); }).catch((e) => toast(e.message, "danger"));
  document.addEventListener("theme-change", () => { if (donnees) tout(); });
})();
