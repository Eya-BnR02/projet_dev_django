/* Réseau social — comportements légers. Tout fonctionne aussi sans JavaScript (formulaires classiques). */
(function () {
  "use strict";

  // ---- J'aime en AJAX : on met à jour le bouton sans recharger la page ----
  document.addEventListener("submit", function (e) {
    var form = e.target.closest("form[data-rs-like]");
    if (!form) return;
    e.preventDefault();
    var bouton = form.querySelector("button");
    if (bouton.disabled) return;
    bouton.disabled = true;
    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      credentials: "same-origin",
      headers: { "X-Requested-With": "XMLHttpRequest", Accept: "application/json" },
    })
      .then(function (r) {
        if (!r.ok) throw new Error("http " + r.status);
        return r.json();
      })
      .then(function (data) {
        bouton.classList.toggle("is-on", data.aime);
        bouton.setAttribute("aria-pressed", data.aime ? "true" : "false");
        bouton.querySelector(".rs-ico").textContent = data.aime ? "♥" : "♡";
        bouton.querySelector(".rs-label").textContent = data.aime ? "Vous aimez" : "J'aime";
        var carte = form.closest("[data-rs-post]");
        var compteur = carte && carte.querySelector("[data-rs-likes]");
        if (compteur) {
          compteur.textContent = data.nb + " j'aime";
          compteur.hidden = data.nb === 0;
        }
        bouton.classList.remove("pop");
        void bouton.offsetWidth; // relance l'animation
        if (data.aime) bouton.classList.add("pop");
      })
      .catch(function () {
        form.submit(); // repli : envoi classique (la page se recharge)
      })
      .then(function () {
        bouton.disabled = false;
      });
  });

  // ---- Confirmation avant suppression ----
  document.addEventListener("submit", function (e) {
    var message = e.target.getAttribute && e.target.getAttribute("data-confirm");
    if (message && !window.confirm(message)) e.preventDefault();
  });

  // ---- « Commenter » : place le curseur dans le champ du commentaire ----
  document.addEventListener("click", function (e) {
    var lien = e.target.closest("[data-rs-focus]");
    if (!lien) return;
    var champ = document.getElementById(lien.getAttribute("data-rs-focus"));
    if (champ) {
      e.preventDefault();
      champ.scrollIntoView({ block: "center", behavior: "smooth" });
      champ.focus({ preventScroll: true });
    }
  });

  // ---- Composer : compteur, aperçu d'image, sélection d'amis ----
  var zone = document.querySelector("[data-rs-composer]");
  if (!zone) return;

  var texte = zone.querySelector(".rs-textarea");
  var compteur = zone.querySelector(".rs-count");
  function majCompteur() {
    if (!texte || !compteur) return;
    var max = parseInt(texte.getAttribute("maxlength"), 10) || 2000;
    var reste = max - texte.value.length;
    compteur.textContent = texte.value.length + " / " + max;
    compteur.classList.toggle("is-near", reste < 150);
  }
  if (texte) {
    texte.addEventListener("input", majCompteur);
    majCompteur();
  }

  var fichier = document.getElementById("rs-image");
  var apercu = zone.querySelector("[data-rs-preview]");
  var bouton = zone.querySelector("[data-rs-pick-image]");
  if (fichier && apercu && bouton) {
    var img = apercu.querySelector("img");
    var url = null;
    var vider = function () {
      fichier.value = "";
      if (url) URL.revokeObjectURL(url);
      url = null;
      apercu.hidden = true;
      bouton.classList.remove("is-on");
    };
    bouton.addEventListener("click", function () { fichier.click(); });
    fichier.addEventListener("change", function () {
      var f = fichier.files && fichier.files[0];
      if (!f) return vider();
      if (f.size > 5 * 1024 * 1024) {
        window.alert("Image trop lourde : 5 Mo maximum.");
        return vider();
      }
      if (url) URL.revokeObjectURL(url);
      url = URL.createObjectURL(f);
      img.src = url;
      apercu.hidden = false;
      bouton.classList.add("is-on");
    });
    apercu.querySelector("button").addEventListener("click", vider);
  }

  var basculeAmis = zone.querySelector("[data-rs-pick-friends]");
  var panneau = zone.querySelector("[data-rs-friends]");
  if (basculeAmis && panneau) {
    var cases = panneau.querySelectorAll("input[type=checkbox]");
    var libelle = basculeAmis.querySelector(".rs-label");
    var majAmis = function () {
      var n = panneau.querySelectorAll("input[type=checkbox]:checked").length;
      libelle.textContent = n ? "Identifier (" + n + ")" : "Identifier des amis";
      basculeAmis.classList.toggle("is-on", n > 0);
    };
    basculeAmis.addEventListener("click", function () {
      panneau.hidden = !panneau.hidden;
      var filtre = panneau.querySelector("[data-rs-filter]");
      if (!panneau.hidden && filtre) filtre.focus();
    });
    cases.forEach(function (c) { c.addEventListener("change", majAmis); });
    var filtre = panneau.querySelector("[data-rs-filter]");
    if (filtre) {
      filtre.addEventListener("input", function () {
        var q = filtre.value.trim().toLowerCase();
        panneau.querySelectorAll(".rs-friend-opt").forEach(function (opt) {
          opt.hidden = q !== "" && opt.textContent.toLowerCase().indexOf(q) === -1;
        });
      });
    }
    if (panneau.querySelector("input:checked")) panneau.hidden = false; // erreur de formulaire : on garde la sélection visible
    majAmis();
  }
})();
