/* Page calendrier (FullCalendar v6, hébergé en local dans static/vendor/fullcalendar) */
document.addEventListener("DOMContentLoaded", function () {
  var el = document.getElementById("calendrier");
  if (!el || typeof FullCalendar === "undefined") return;
  var mobile = window.matchMedia("(max-width: 767px)").matches;
  var urlNouveau = el.dataset.nouveau;  // défini seulement pour un recruteur : il peut créer un entretien

  function local(d) {  // « 2026-11-24T10:00 » en heure locale, format attendu par le formulaire
    function z(n) { return (n < 10 ? "0" : "") + n; }
    return d.getFullYear() + "-" + z(d.getMonth() + 1) + "-" + z(d.getDate()) + "T" + z(d.getHours()) + ":" + z(d.getMinutes());
  }

  var cal = new FullCalendar.Calendar(el, {
    locale: "fr",
    initialView: mobile ? "listMonth" : "timeGridWeek",
    headerToolbar: mobile
      ? { left: "prev,next", center: "title", right: "today" }
      : { left: "prev,next today", center: "title", right: "timeGridDay,timeGridWeek,dayGridMonth,listMonth" },
    titleFormat: mobile ? { month: "long", year: "numeric" } : undefined,
    buttonText: { listMonth: "Planning" },
    firstDay: 1,
    height: "auto",
    nowIndicator: true,
    slotMinTime: "07:00:00",
    slotMaxTime: "20:00:00",
    allDaySlot: false,
    weekends: true,
    eventTimeFormat: { hour: "2-digit", minute: "2-digit", hour12: false },
    events: el.dataset.events,
    // Clic ou glissement sur un créneau libre (recruteur) -> formulaire « Nouvel entretien » prérempli
    selectable: !!urlNouveau,
    selectMirror: true,
    selectAllow: function (sel) { return sel.start.getTime() >= Date.now() + 30 * 60000; },  // pas dans le passé
    select: function (info) {
      var minutes = Math.round((info.end - info.start) / 60000);
      location.href = urlNouveau + "?debut=" + encodeURIComponent(local(info.start)) + "&duree=" + minutes;
    },
    slotDuration: "00:30:00",
    eventDidMount: function (info) {
      var p = info.event.extendedProps;
      if (p && p.statut) info.el.title = info.event.title + " — " + p.statut + " (" + p.type + ")";
    },
  });
  cal.render();
  window.addEventListener("resize", function () {
    var m = window.matchMedia("(max-width: 767px)").matches;
    if (m && cal.view.type !== "listMonth") cal.changeView("listMonth");
  });
})
