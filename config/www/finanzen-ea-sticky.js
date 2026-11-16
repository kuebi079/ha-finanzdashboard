/* finanzen-ea-sticky.js
 * Der Markdown-Renderer von Home Assistant entfernt style-Attribute. Darum
 * kann das Jinja-Template (E&A) die erste Spalte nicht selbst fixieren.
 * Dieses Skript setzt die Styles per JS auf Monatstabellen (Kopfzeile mit
 * "Jan" ... "Dez") innerhalb von Markdown-Karten:
 *   - erste Spalte klebt links (nur die Monate scrollen)
 *   - Kopfzeile klebt oben
 *   - Tabelle ist in einem horizontal scrollbaren Container
 * Zusätze für E&A:
 *   - Aufklappbare Tabellen (details mit id fin-ea-<Jahr>): der Zustand (auf/zu) wird im Browser gemerkt,
 *     auch wenn die Karte neu gezeichnet wird.
 *   - Positionen mit Link (href /finanzen-dashboard/tabellen#fin=<Jahr>|<Tabelle>) öffnen den Reiter Tabellen
 *     mit vorgewähltem Jahr und Tabelle (Übergabe per sessionStorage, siehe finanzen-fach-sync.js).
 */
(() => {
  if (window.__finEaSticky) return;
  window.__finEaSticky = true;
  const BG = "var(--card-background-color,#fff)";
  const BD = "var(--divider-color,#888)";
  const TAB_KEY = "finanzen_tab_handoff";
  const ZU_KEY = "finanzen_ea_zu_";
  const BASIS = "/finanzen-dashboard/";
  const LINK = "#fin=";

  function collect(root, out, sel) {
    root.querySelectorAll(sel).forEach((t) => out.push(t));
    root.querySelectorAll("*").forEach((e) => {
      if (e.shadowRoot) collect(e.shadowRoot, out, sel);
    });
  }

  function istMonatstabelle(t) {
    const kopf = t.querySelector("tr");
    if (!kopf) return false;
    const txt = [...kopf.children].map((c) => c.textContent.trim());
    return txt.includes("Jan") && txt.includes("Dez");
  }

  function fix(t) {
    if (t.dataset.finSticky === "1") return;
    t.dataset.finSticky = "1";
    let w = t.parentElement;
    if (!w || w.tagName !== "DIV" || w.children.length !== 1) {
      const n = document.createElement("div");
      t.parentElement.insertBefore(n, t);
      n.appendChild(t);
      w = n;
    }
    Object.assign(w.style, {
      overflow: "auto",
      maxHeight: "80vh",
      maxWidth: "100%",
      fontSize: "12px",
      webkitOverflowScrolling: "touch",
    });
    Object.assign(t.style, {
      width: "max-content",
      minWidth: "100%",
      borderCollapse: "separate",
      borderSpacing: "0",
    });
    t.querySelectorAll("tr").forEach((tr, i) => {
      [...tr.children].forEach((c, j) => {
        const s = c.style;
        s.whiteSpace = j === 0 ? "normal" : "nowrap";
        s.padding = j === 0 ? "2px 8px" : "2px 6px";
        if (j > 0) s.textAlign = "right";
        if (i === 0) {
          s.position = "sticky";
          s.top = "0";
          s.background = BG;
          s.borderBottom = "2px solid " + BD;
          s.zIndex = j === 0 ? "3" : "2";
        }
        if (j === 0) {
          s.position = "sticky";
          s.left = "0";
          s.background = BG;
          s.borderRight = "1px solid " + BD;
          s.minWidth = "7em";
          s.maxWidth = "9.5em";
          s.overflowWrap = "anywhere";
          if (i > 0) s.zIndex = "1";
        }
      });
    });
  }

  /* Aufklappbare E&A-Tabelle: gemerkten Zustand wiederherstellen, Änderungen merken */
  function klappbar(d) {
    if (d.dataset.finKlapp === "1") return;
    d.dataset.finKlapp = "1";
    try { if (localStorage.getItem(ZU_KEY + d.id) === "1") d.open = false; } catch (e) { /* ohne Speicher weiter */ }
    d.addEventListener("toggle", () => {
      try { localStorage.setItem(ZU_KEY + d.id, d.open ? "0" : "1"); } catch (e) { /* ohne Speicher weiter */ }
    });
    const s = d.querySelector("summary");
    if (s) {
      Object.assign(s.style, { cursor: "pointer", fontWeight: "600", fontSize: "1.1em", padding: "6px 0" });
    }
  }

  /* Ziel "Jahr|Tabelle" aus dem Link lesen (hinter #fin=, URL-kodiert) */
  function zielVon(a) {
    const href = a.getAttribute("href") || "";
    const i = href.indexOf(LINK);
    if (i < 0) return null;
    try { return decodeURIComponent(href.slice(i + LINK.length)); } catch (e) { return null; }
  }

  /* Link einer Position: Jahr und Tabelle für den Reiter Tabellen vormerken und dorthin wechseln */
  function verlinkt(a) {
    if (a.dataset.finLink === "1") return;
    a.dataset.finLink = "1";
    a.addEventListener("click", (e) => {
      const ziel = zielVon(a);
      if (!ziel) return;
      e.preventDefault();
      e.stopPropagation();
      try { sessionStorage.setItem(TAB_KEY, `${ziel}|${Date.now()}`); } catch (err) { /* ohne Vorwahl weiter */ }
      history.pushState(null, "", BASIS + "tabellen");
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
    }, true);
  }

  function scan() {
    const ts = [];
    collect(document, ts, "table");
    ts.forEach((t) => {
      try {
        if (istMonatstabelle(t)) fix(t);
      } catch (e) {}
    });
    const ds = [];
    collect(document, ds, 'details[id^="fin-ea-"]');
    ds.forEach((d) => { try { klappbar(d); } catch (e) {} });
    const as = [];
    collect(document, as, 'a[href*="/tabellen#fin="]');
    as.forEach((a) => { try { verlinkt(a); } catch (e) {} });
  }

  scan();
  setInterval(scan, 1000);
})();
