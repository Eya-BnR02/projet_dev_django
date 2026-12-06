/* Cloche de notifications : met à jour la pastille et la liste toutes les 30 s. */
(function () {
  const bell = document.getElementById("notif-bell");
  if (!bell) return;

  const api = bell.dataset.api;
  const delay = parseInt(bell.dataset.poll || "30000", 10);
  const badge = document.getElementById("notif-badge");
  const list = document.getElementById("notif-list");
  let dernierCompte = parseInt(badge.textContent || "0", 10) || 0;

  function esc(texte) {
    const d = document.createElement("div");
    d.textContent = texte == null ? "" : String(texte);
    return d.innerHTML;
  }

  function afficherListe(recentes) {
    if (!recentes.length) {
      list.innerHTML = '<p class="text-muted small text-center my-4">Aucune notification.</p>';
      return;
    }
    list.innerHTML = recentes.map(function (n) {
      return '<a class="ri-notif-item' + (n.lue ? "" : " is-new") + '" href="' + esc(n.url) + '">' +
        '<span class="ri-notif-ico">' + esc(n.icone) + "</span>" +
        '<span class="flex-grow-1"><span class="d-block fw-semibold small">' + esc(n.titre) + "</span>" +
        '<span class="d-block text-muted" style="font-size:.75rem">' + esc(n.il_y_a) + "</span></span></a>";
    }).join("");
  }

  function toast(notif) {
    if (!notif) return;
    let zone = document.getElementById("ri-toasts");
    if (!zone) {
      zone = document.createElement("div");
      zone.id = "ri-toasts";
      document.body.appendChild(zone);
    }
    const t = document.createElement("a");
    t.className = "ri-toast";
    t.href = notif.url;
    t.innerHTML = "<span>" + esc(notif.icone) + "</span><span><strong>" + esc(notif.titre) + "</strong></span>";
    zone.appendChild(t);
    setTimeout(function () { t.classList.add("bye"); setTimeout(function () { t.remove(); }, 400); }, 6000);
  }

  async function rafraichir() {
    try {
      const r = await fetch(api, { credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } });
      if (!r.ok) return;
      const d = await r.json();
      badge.textContent = d.non_lues > 99 ? "99+" : d.non_lues;
      badge.hidden = d.non_lues === 0;
      afficherListe(d.recentes);
      if (d.non_lues > dernierCompte) toast(d.recentes.find(function (n) { return !n.lue; }));
      dernierCompte = d.non_lues;
    } catch (e) { /* réseau coupé : on réessaiera */ }
  }

  rafraichir();
  setInterval(function () { if (!document.hidden) rafraichir(); }, delay);
  document.addEventListener("visibilitychange", function () { if (!document.hidden) rafraichir(); });
})();
