/* Zone de dessin de la signature : souris, stylet ou doigt. L'image part avec le formulaire. */
(function () {
  "use strict";
  const { $ } = window.CIMS, toile = $("#toile");
  if (!toile) return;
  const c = toile.getContext("2d"), sortie = $("#dessin"), apercu = $("#apercu-signature"), depart = apercu.getAttribute("src");
  let trace = null;
  c.lineWidth = 5; c.lineCap = c.lineJoin = "round"; c.strokeStyle = "#102347";
  const point = (e) => { const r = toile.getBoundingClientRect(); return [(e.clientX - r.left) * toile.width / r.width, (e.clientY - r.top) * toile.height / r.height]; };
  const montrer = (src) => { apercu.hidden = !src; if (src) apercu.src = src; };
  toile.addEventListener("pointerdown", (e) => { toile.setPointerCapture(e.pointerId); trace = point(e); c.beginPath(); c.moveTo(...trace); c.lineTo(trace[0] + .1, trace[1]); c.stroke(); });
  toile.addEventListener("pointermove", (e) => { if (!trace) return; trace = point(e); c.lineTo(...trace); c.stroke(); });
  ["pointerup", "pointercancel"].forEach((t) => toile.addEventListener(t, () => { if (!trace) return; trace = null; sortie.value = toile.toDataURL("image/png"); montrer(sortie.value); }));
  $("#effacer").addEventListener("click", () => { c.clearRect(0, 0, toile.width, toile.height); sortie.value = ""; montrer(depart); });
  $('input[name="signature"]').addEventListener("change", (e) => {
    const f = e.target.files[0];
    if (!f) return;
    c.clearRect(0, 0, toile.width, toile.height); sortie.value = "";        // le fichier choisi remplace le dessin
    const l = new FileReader(); l.onload = () => montrer(l.result); l.readAsDataURL(f);
  });
})();
