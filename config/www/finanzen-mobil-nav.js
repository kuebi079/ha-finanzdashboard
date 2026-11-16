/* Finanzen mobil: Navigation der Konto-Kachel im mobilen Dashboard.
 *
 * finanzen-konto-card.js navigiert fest nach /finanzen-dashboard/<Ansicht> (Konstante BASE).
 * Auf dem mobilen Dashboard (/finanzen-mobil/...) schreibt diese Datei solche Ziele auf das mobile
 * Dashboard um. Gleiche Ansichtsnamen (tage, pruefen, umsaetze, erfassen, wochen, ea, simulator, bank)
 * gibt es dort ebenfalls. Auf dem Desktop-Dashboard und überall sonst bleibt alles unverändert.
 *
 * Entfernen, sobald finanzen-konto-card.js die Basis aus der Adresse ableitet.
 */
(() => {
  if (window.__finanzenMobilNav) return;
  window.__finanzenMobilNav = true;
  const DESKTOP = "/finanzen-dashboard/";
  const MOBIL = "/finanzen-mobil/";
  const original = history.pushState.bind(history);
  history.pushState = function (state, title, url) {
    try {
      if (typeof url === "string" && url.startsWith(DESKTOP) && location.pathname.startsWith("/finanzen-mobil")) {
        url = MOBIL + url.slice(DESKTOP.length);
      }
    } catch (e) { /* Adresse unverändert weiterreichen */ }
    return original(state, title, url);
  };
})();
