/* Page « Planifier un entretien » : créneaux suggérés + champ lieu selon le type. */
(function () {
  var zone = document.getElementById("planif");
  if (!zone) return;
  var liste = document.getElementById("suggestions");
  var champDebut = document.getElementById("id_debut");
  var champDuree = document.getElementById("id_duree_minutes");
  var champType = document.getElementById("id_type");
  var blocLieu = document.getElementById("bloc-lieu");
  var choixCandidat = document.getElementById("candidat-choix");  // présent seulement depuis le calendrier

  function candidatureCourante() { return choixCandidat ? choixCandidat.value : zone.dataset.candidature; }

  function esc(t) { var d = document.createElement("div"); d.textContent = t; return d.innerHTML; }

  function charger() {
    if (!candidatureCourante()) {
      liste.innerHTML = '<p class="text-muted small mb-0">Choisissez d\'abord un candidat.</p>';
      return;
    }
    var url = zone.dataset.api + "?candidature=" + candidatureCourante() +
      "&duree=" + encodeURIComponent(champDuree.value) +
      (zone.dataset.exclure ? "&exclure=" + zone.dataset.exclure : "");
    liste.innerHTML = '<p class="text-muted small">Recherche des créneaux…</p>';
    fetch(url, { credentials: "same-origin" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        if (!d.creneaux || !d.creneaux.length) {
          liste.innerHTML = '<p class="text-muted small mb-0">Aucun créneau libre dans les 14 prochains jours. ' +
            'Ajoutez des disponibilités ou choisissez une date à la main.</p>';
          return;
        }
        var groupes = {};
        d.creneaux.forEach(function (c) { (groupes[c.jour] = groupes[c.jour] || []).push(c); });
        liste.innerHTML = Object.keys(groupes).map(function (jour) {
          return '<div class="mb-2"><div class="small fw-semibold text-capitalize mb-1">' + esc(jour) + "</div>" +
            groupes[jour].map(function (c) {
              return '<button type="button" class="ri-slot" data-valeur="' + esc(c.valeur) + '">' + esc(c.heure) + "</button>";
            }).join(" ") + "</div>";
        }).join("");
      })
      .catch(function () { liste.innerHTML = '<p class="text-danger small mb-0">Impossible de charger les suggestions.</p>'; });
  }

  liste.addEventListener("click", function (ev) {
    var b = ev.target.closest(".ri-slot");
    if (!b) return;
    champDebut.value = b.dataset.valeur;
    liste.querySelectorAll(".ri-slot").forEach(function (x) { x.classList.remove("active"); });
    b.classList.add("active");
  });
  champDuree.addEventListener("change", charger);
  if (choixCandidat) choixCandidat.addEventListener("change", charger);
  function majLieu() { blocLieu.style.display = champType.value === "visio" ? "none" : ""; }
  champType.addEventListener("change", majLieu);
  majLieu();
  charger();
})();
