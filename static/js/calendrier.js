(function () {
  "use strict";
  document.querySelectorAll("[data-calendrier]").forEach((zone) => {
    const petit = matchMedia("(max-width: 599px)").matches;
    new FullCalendar.Calendar(zone, {
      locale: "fr", firstDay: 1, height: "auto", initialDate: zone.dataset.date || undefined, timeZone: "Africa/Tunis",
      initialView: petit ? "listMonth" : "dayGridMonth", dayMaxEvents: 3,
      headerToolbar: { left: "prev,next today", center: "title", right: "dayGridMonth,listMonth" },
      buttonText: { listMonth: "Liste", dayGridMonth: "Mois", today: "Aujourd’hui" }, noEventsText: "Aucun événement", moreLinkText: (n) => `+${n} autre(s)`,
      events: { url: zone.dataset.calendrier, failure: () => CIMS.toast("Le calendrier n'a pas pu être chargé.", "danger") },
      eventDidMount: (i) => { i.el.title = [i.event.title, i.event.extendedProps.detail].filter(Boolean).join(" – "); },
    }).render();
  });
})();
