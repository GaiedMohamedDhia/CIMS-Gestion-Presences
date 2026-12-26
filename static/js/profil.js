/* Choix, recadrage et envoi de la photo de profil. */
(function () {
  "use strict";
  const { $, $$, appeler, toast } = window.CIMS, champ = $("#photo"), fenetre = $("#m-photo"), image = $("#photo-image"), bouton = $("#photo-envoyer");
  let outil = null;
  champ.addEventListener("change", () => {
    const f = champ.files[0];
    if (!f) return;
    if (!/^image\/(jpeg|png|webp)$/.test(f.type) || f.size > 5242880) { champ.value = ""; return toast("Choisissez une image JPG, PNG ou WebP de 5 Mo maximum.", "danger"); }
    image.src = URL.createObjectURL(f);
    bootstrap.Modal.getOrCreateInstance(fenetre).show();
  });
  fenetre.addEventListener("shown.bs.modal", () => { outil?.destroy(); outil = new Cropper(image, { aspectRatio: 1, viewMode: 1, dragMode: "move", autoCropArea: .9, checkOrientation: false, background: false }); });
  fenetre.addEventListener("hidden.bs.modal", () => { outil?.destroy(); outil = null; URL.revokeObjectURL(image.src); champ.value = ""; });
  $$("[data-photo]").forEach((b) => b.addEventListener("click", () => ({ "zoom+": () => outil.zoom(.1), "zoom-": () => outil.zoom(-.1), tourner: () => outil.rotate(90) })[b.dataset.photo]()));
  bouton.addEventListener("click", () => {
    const toile = outil?.getCroppedCanvas({ width: 400, height: 400, imageSmoothingQuality: "high", fillColor: "#fff" });
    if (!toile) return toast("Cette image ne peut pas être lue.", "danger");
    bouton.classList.add("occupe");
    toile.toBlob(async (b) => {
      const envoi = new FormData(); envoi.append("avatar", b, "photo.jpg");
      try { await appeler(bouton.dataset.url, { method: "POST", body: envoi }); location.reload(); }
      catch (e) { toast(e.message, "danger"); bouton.classList.remove("occupe"); }
    }, "image/jpeg", .92);
  });
})();
