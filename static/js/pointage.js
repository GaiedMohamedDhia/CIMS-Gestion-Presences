/* Horloge et duree de travail. Affichage seulement : l'heure enregistree est celle du serveur. */
(function () {
  "use strict";
  const { $ } = window.CIMS, horloge = $("#horloge"), cadran = $(".cadran");
  if (!horloge) return;
  const lire = (t) => Date.parse(t + "Z"), deux = (n) => String(n).padStart(2, "0");
  const depart = performance.now(), serveur = lire(horloge.dataset.serveur);
  const debut = cadran.dataset.debut ? lire(cadran.dataset.debut) : null, pause = cadran.dataset.pause ? lire(cadran.dataset.pause) : null;
  function battre() {
    const ici = serveur + performance.now() - depart, h = new Date(ici);
    horloge.firstElementChild.firstChild.textContent = `${deux(h.getUTCHours())}:${deux(h.getUTCMinutes())}`;
    $("small", horloge).textContent = ":" + deux(h.getUTCSeconds());
    let minutes = Number(cadran.dataset.final || 0);
    if (debut) minutes = Math.max(0, ((cadran.dataset.remuneree ? ici : pause || ici) - debut) / 60000 - Number(cadran.dataset.pauses));
    const chrono = $("[data-chrono]");
    if (chrono) { const s = Math.max(0, Math.floor((ici - pause) / 1000)); chrono.textContent = `${deux(Math.floor(s / 3600))}:${deux(Math.floor(s / 60) % 60)}:${deux(s % 60)}`; }
    if (debut) $("[data-duree]", cadran).textContent = `${Math.floor(minutes / 60)} h ${deux(Math.floor(minutes % 60))}`;
    $(".avance", cadran).style.strokeDasharray = `${Math.min(100, 100 * minutes / Number(cadran.dataset.attendu))} 100`;
  }
  battre(); setInterval(battre, 1000);
})();
