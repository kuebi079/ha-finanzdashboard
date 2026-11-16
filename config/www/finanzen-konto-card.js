/* Finanzen-Konto-Karte: Kachel mit Aktionsdialog.
 *
 * Konfiguration:
 *   type: custom:finanzen-konto-card
 *   konto: giro | gemeinschaft | tagesgeld | bargeld | frei | gesamt
 *   card: { ...Konfiguration einer Tile-Karte (Entität, Name, Icon …) }
 *
 * Beispiel (Übersicht):
 *   - type: custom:finanzen-konto-card
 *     konto: giro
 *     card:
 *       type: tile
 *       entity: sensor.finanzen_saldo_giro
 *       state_content: [state, stand]
 *
 * Ein Tipp auf die Kachel öffnet einen Dialog. Welche Aktionen er zeigt, steht in KONTEN
 * (Liste je Konto) und wird beim Öffnen gegen den Live-Zustand geprüft (zum Beispiel
 * Optionen der Auswahlfelder, Status der Bankverbindung): nur was für das Konto möglich ist.
 * Neue Aktion: Eintrag in AKTIONEN ergänzen und die ID in der Liste des Kontos nennen.
 *
 * ANPASSEN: Der Block KONTEN weiter unten beschreibt deine eigenen Konten. Die Schlüssel
 * (giro, gemeinschaft, …) sind frei wählbar und werden in `konto:` der Karte genutzt.
 *   label  = Name in den Auswahlfeldern (input_select.finanzen_buchung_konto / …_tag_konto)
 *   filter = Suchtext, mit dem die Tabellen (Prüfen, Umsätze) vorgefiltert werden
 *   tage   = Konto-ID in sensor.finanzen_tage (nur Girokonto/Gemeinschaftskonto)
 *   ing    = true: Hinweis zur Bankfreigabe wird eingeblendet (sensor.finanzen_bank_status)
 *
 * Girokonto und Gemeinschaftskonto (tage: Konto-ID in sensor.finanzen_tage): „Alle Buchungen“
 * öffnet im Dialog die Reiter „Geplant | Ist“. „Geplant“ zeigt eine Monatsliste, die aus der
 * Tagesvorschau berechnet wird (geplante Buchungen, Serien, Vormerkungen, Gegenbuchungen;
 * Kontostand je Monatsende). „Ist“ öffnet die Umsatzliste mit den Auswahlen „Konto“ und „Nur Ist“.
 *
 * Zusatz: Filter-Übergabe an die Tabellenkarte (finanzen-grid-card, Karten mit filter: true).
 * Der Dialog legt "Reiter|Filtertext" in sessionStorage ab, die Tabellenkarte wählt beim
 * nächsten Öffnen den Reiter und füllt das Suchfeld (einmalig).
 *
 * Zusatz: Umsatzliste (finanzen-grid-card mit konto_filter: true) bekommt die Auswahlen
 * „Alle Konten / Konto“ und „Ist + geplant / Nur Ist / Nur geplant“ (am Dateiende).
 */
const BASE = "/finanzen-dashboard/";   // ANPASSEN: URL-Pfad deines Dashboards
const FILTER_KEY = "finanzen_filter_handoff";
const ART_KEY = "finanzen_art_handoff";
const MONAT_KEY = "finanzen_monat_handoff";

const E = {
  tagKonto: "input_select.finanzen_tag_konto",
  tagOffset: "input_number.finanzen_tag_offset",
  buchungKonto: "input_select.finanzen_buchung_konto",
  pruefen: "sensor.finanzen_pruefen",
  bank: "sensor.finanzen_bank_status",
  tage: "sensor.finanzen_tage",
};

/* ANPASSEN: deine Konten. Die Beispiele passen zur Demo-Datenbank (tools/demo_db.py). */
const KONTEN = {
  giro: { name: "Girokonto", label: "Girokonto", filter: "Girokonto", pruefenText: "Zu prüfende Buchungen", ing: true, tage: "giro",
    aktionen: ["tag", "pruefen", "buchungen", "serie", "erfassen", "saldo", "bank"] },
  gemeinschaft: { name: "Gemeinschaftskonto", label: "Gemeinschaftskonto", filter: "Gemeinschaftskonto", pruefenText: "Zu prüfende Buchungen", ing: true, tage: "gemeinschaft",
    aktionen: ["tag", "pruefen", "buchungen", "serie", "erfassen", "saldo", "bank"] },
  tagesgeld: { name: "Tagesgeld", label: "Tagesgeld", filter: "Tagesgeld", ing: true,
    aktionen: ["buchungen", "serie", "erfassen", "saldo", "bank"] },
  bargeld: { name: "Bargeld", label: "Bargeld", kassensturz: true,
    aktionen: ["erfassen", "saldo"] },
  frei: { name: "Frei verfügbar", label: "Gesamt",
    aktionen: ["wochen", "planwert", "ea"] },
  gesamt: { name: "Liquidität gesamt", label: "Gesamt",
    aktionen: ["ea"] },
};

const optionen = (h, ent) => (h.states[ent] && h.states[ent].attributes.options) || [];
const hat = (h, ent, label) => optionen(h, ent).includes(label);

function bankLaeuftAb(h) {
  const st = h.states[E.bank];
  if (!st) return null;
  const tage = st.attributes.tage_rest;
  if (st.attributes.zustand === "nicht_verbunden") return null;  // keine Bank eingerichtet: kein Hinweis
  if (st.attributes.zustand === "abgelaufen") return "Verbindung abgelaufen";
  if (typeof tage === "number" && tage <= 30) return `Freigabe läuft in ${tage} Tagen ab`;
  return null;
}

async function wahl(h, ent, option) {
  await h.callService("input_select", "select_option", { entity_id: ent, option });
}

function gehe(pfad) {
  history.pushState(null, "", BASE + pfad);
  window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
}

function filterUebergeben(tab, text) {
  try { sessionStorage.setItem(FILTER_KEY, `${tab || ""}|${text || ""}`); } catch (e) { /* ohne Filter weiter */ }
}

/* Auswahl „Nur Ist“ / „Nur geplant“ für die Umsatzliste (gilt 30 Sekunden, einmalig) */
function artUebergeben(wert) {
  try { sessionStorage.setItem(ART_KEY, `${wert}|${Date.now()}`); } catch (e) { /* ohne Filter weiter */ }
}

/* Aktionen: show(h, k) prüft den Live-Zustand, run(h, k) führt aus und navigiert.
 * panel(k) = true: die Aktion öffnet statt einer Seite eine Ansicht im Dialog.
 * ANPASSEN: die Pfade in gehe("…") müssen zu den Ansichten deines Dashboards passen. */
const AKTIONEN = {
  tag: {
    icon: "mdi:calendar-clock",
    text: () => "Tagesvorschau",
    hint: () => "Kontostand je Tag mit geplanten Buchungen",
    show: (h, k) => hat(h, E.tagKonto, k.label),
    run: async (h, k) => {
      await wahl(h, E.tagKonto, k.label);
      await h.callService("input_number", "set_value", { entity_id: E.tagOffset, value: 0 });
      gehe("tage");
    },
  },
  pruefen: {
    icon: "mdi:tray-full",
    text: (h, k) => k.pruefenText || "Zu prüfende Buchungen",
    hint: (h) => {
      const n = h.states[E.pruefen] && h.states[E.pruefen].state;
      return n !== undefined ? `Offen insgesamt: ${n}. Liste gefiltert auf dieses Konto` : "Liste gefiltert auf dieses Konto";
    },
    show: (h, k) => !!h.states[E.pruefen] && !!k.filter,
    run: async (h, k) => { filterUebergeben("Zu prüfen", k.filter); gehe("pruefen"); },
  },
  buchungen: {
    icon: "mdi:format-list-bulleted-type",
    text: () => "Alle Buchungen",
    hint: (h, k) => (k.tage ? "Geplante Buchungen je Monat (Vorschau) und Ist-Umsätze, getrennt"
      : "Umsatzliste, gefiltert auf dieses Konto"),
    show: (h, k) => !!k.filter,
    panel: (k) => !!k.tage,
    run: async (h, k) => { filterUebergeben("", k.filter); monatUebergeben(); gehe("umsaetze"); },
  },
  serie: {
    icon: "mdi:repeat",
    text: () => "Serie / Buchung vormerken",
    hint: () => "Geplante oder wiederkehrende Buchung anlegen (Reiter Tage)",
    show: (h, k) => hat(h, E.buchungKonto, k.label),
    run: async (h, k) => { await wahl(h, E.buchungKonto, k.label); gehe("tage"); },
  },
  erfassen: {
    icon: "mdi:cash-plus",
    text: () => "Umsatz erfassen",
    hint: () => "Einzelne Buchung von Hand eintragen",
    show: (h, k) => hat(h, E.buchungKonto, k.label),
    run: async (h, k) => { await wahl(h, E.buchungKonto, k.label); gehe("erfassen"); },
  },
  saldo: {
    icon: "mdi:scale-balance",
    text: (h, k) => (k.kassensturz ? "Kassensturz" : "Kontostand anpassen"),
    hint: (h, k) => (k.kassensturz ? "Gezählten Bestand eintragen, Differenz wird gebucht" : "Heutigen Stand als Startwert setzen"),
    show: (h, k) => hat(h, E.buchungKonto, k.label),
    run: async (h, k) => { await wahl(h, E.buchungKonto, k.label); gehe("erfassen"); },
  },
  bank: {
    icon: "mdi:bank-refresh",
    text: () => "Bankverbindung erneuern",
    hint: (h) => bankLaeuftAb(h) || "",
    show: (h, k) => !!k.ing && bankLaeuftAb(h) !== null,
    run: async () => { gehe("bank"); },
  },
  wochen: {
    icon: "mdi:calendar-week",
    text: () => "Wochenbudget & Ist",
    hint: () => "Plan, Ist und Rest je Kategorie und Woche",
    show: () => true,
    run: async () => { gehe("wochen"); },
  },
  planwert: {
    icon: "mdi:table-edit",
    text: () => "Planwert korrigieren",
    hint: () => "Monatsbetrag einer Position ändern (Reiter Erfassen)",
    show: () => true,
    run: async () => { gehe("erfassen"); },
  },
  ea: {
    icon: "mdi:table-large",
    text: () => "Einnahmen & Ausgaben",
    hint: () => "Planwerte je Monat (E&A)",
    show: () => true,
    run: async () => { gehe("ea"); },
  },
};

const eur = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });
const eurPlus = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR", signDisplay: "exceptZero" });
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const ART = { geplant: "geplant", serie: "Serie", freitag: "Freitagssparen", tabelle: "aus Tabelle", direkt: "geplant",
  vorgemerkt: "vorgemerkt", gegenbuchung: "Gegenbuchung", manuell: "manuell", bank: "Bank" };
const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];

const heuteIso = () => {
  const jetzt = new Date();
  return `${jetzt.getFullYear()}-${String(jetzt.getMonth() + 1).padStart(2, "0")}-${String(jetzt.getDate()).padStart(2, "0")}`;
};

/* Die Umsatzliste soll beim Öffnen aus dem Dialog den aktuellen Monat zeigen (gilt 30 Sekunden, einmalig) */
function monatUebergeben() {
  try { sessionStorage.setItem(MONAT_KEY, String(Date.now())); } catch (e) { /* ohne Filter weiter */ }
}

/* Ist-Ansicht: gebuchte Bank- und manuelle Umsätze bis heute (neueste zuerst): alle von heute plus die zwei davor. */
function istLetzte(h, k) {
  const st = h.states[E.tage];
  const kt = st && st.attributes && st.attributes.konten && st.attributes.konten[k.tage];
  if (!kt || !Array.isArray(kt.tage)) return null;
  const heute = heuteIso();
  const alle = [];
  for (const t of kt.tage) {
    if (t.d > heute) continue;
    for (const p of (t.p || [])) {
      if (p.a === "bank" || p.a === "manuell") alle.push({ datum: t.d, text: p.t, betrag: p.b, art: p.a });
    }
  }
  alle.reverse();   // Tage stehen aufsteigend in der Vorschau
  return [...alle.filter((x) => x.datum === heute), ...alle.filter((x) => x.datum !== heute).slice(0, 2)];
}

/* Monatsliste für Girokonto/Gemeinschaftskonto aus der Tagesvorschau (sensor.finanzen_tage):
 * ab heute, ohne bereits gebuchte Bankumsätze; Saldo = Kontostand am letzten Tag des Monats. */
function tageAlsPlan(h, k) {
  const st = h.states[E.tage];
  const kt = st && st.attributes && st.attributes.konten && st.attributes.konten[k.tage];
  if (!kt || !Array.isArray(kt.tage)) return null;
  const jetzt = new Date();
  const heute = `${jetzt.getFullYear()}-${String(jetzt.getMonth() + 1).padStart(2, "0")}-${String(jetzt.getDate()).padStart(2, "0")}`;
  const monate = [];
  const nach = {};
  let bis = "";
  for (const t of kt.tage) {
    if (t.d < heute) continue;
    bis = t.d;
    const key = t.d.slice(0, 7);
    let m = nach[key];
    if (!m) {
      m = nach[key] = { label: `${MONATE[Number(key.slice(5, 7)) - 1]} ${key.slice(0, 4)}`, saldo: null, zugang: 0, abgang: 0, posten: [] };
      monate.push(m);
    }
    if (t.s !== null && t.s !== undefined) m.saldo = t.s;
    const geplant = (t.p || []).filter((p) => p.a !== "bank");
    geplant.forEach((p, i) => {
      if (p.b > 0) m.zugang += p.b; else m.abgang += p.b;
      m.posten.push({ datum: t.d, text: p.t, betrag: p.b, art: p.a,
        saldo: i === geplant.length - 1 && t.s !== undefined ? t.s : null });
    });
  }
  monate.forEach((m) => { m.zugang = Math.round(m.zugang * 100) / 100; m.abgang = Math.round(m.abgang * 100) / 100; });
  return { monate, bis, berechnet: st.attributes.berechnet };
}

const STIL = `
  .ov { position:fixed; inset:0; z-index:9999; background:rgba(0,0,0,.5); display:flex; align-items:center; justify-content:center }
  .box { background:var(--card-background-color,#fff); color:var(--primary-text-color,#212121); width:min(440px,calc(100% - 24px));
    max-height:85vh; overflow:auto; border-radius:16px; box-shadow:0 8px 32px rgba(0,0,0,.35); font-family:var(--paper-font-body1_-_font-family,inherit) }
  .box.breit { width:min(640px,calc(100% - 24px)) }
  .kopf { display:flex; align-items:flex-start; gap:12px; padding:16px 16px 12px; border-bottom:1px solid var(--divider-color,#ddd);
    position:sticky; top:0; background:var(--card-background-color,#fff); z-index:2 }
  .kopf .titel { flex:1 } .kopf .titel b { font-size:1.15em; display:block }
  .kopf .titel span { font-size:1.05em } .kopf .titel small { display:block; opacity:.7; margin-top:2px }
  button { font:inherit; color:inherit; cursor:pointer }
  .zu { border:none; background:transparent; font-size:1.4em; line-height:1; padding:4px 8px; border-radius:8px }
  .frage { padding:12px 16px 4px; opacity:.75; font-size:.9em }
  .row { display:flex; align-items:center; gap:14px; width:100%; text-align:left; padding:12px 16px; border:none;
    border-bottom:1px solid var(--divider-color,#ddd); background:transparent }
  .row:last-of-type { border-bottom:none }
  .row:hover, .zu:hover { background:var(--secondary-background-color,#f2f2f2) }
  .row:disabled { opacity:.5; cursor:default }
  .row ha-icon { color:var(--primary-color,#03a9f4); flex:none }
  .row .chev { color:var(--secondary-text-color,#727272); margin-left:auto }
  .row .t { display:flex; flex-direction:column; min-width:0 } .row .t b { font-weight:500 }
  .row .t small { opacity:.7; margin-top:2px }
  .meldung { padding:8px 16px 14px; color:var(--error-color,#c62828); font-size:.9em }
  .leer { padding:16px; opacity:.7 }
  .reiter { display:flex; gap:4px; padding:8px 12px 0; border-bottom:1px solid var(--divider-color,#ddd);
    position:sticky; top:62px; background:var(--card-background-color,#fff); z-index:1 }
  .reiter button { border:none; background:transparent; padding:8px 14px; border-bottom:3px solid transparent; opacity:.7 }
  .reiter button.an { border-bottom-color:var(--primary-color,#03a9f4); opacity:1; font-weight:500 }
  .zurueck { border:none; background:transparent; font-size:1.3em; padding:4px 8px; border-radius:8px }
  .hinweis { padding:10px 16px; font-size:.85em; opacity:.75; line-height:1.4 }
  details { border-bottom:1px solid var(--divider-color,#ddd) }
  summary { list-style:none; cursor:pointer; padding:10px 16px; display:grid; grid-template-columns:1fr auto; gap:2px 12px; align-items:baseline }
  summary::-webkit-details-marker { display:none }
  summary:hover { background:var(--secondary-background-color,#f2f2f2) }
  summary .mon { font-weight:500 } summary .sal { text-align:right; font-variant-numeric:tabular-nums; font-weight:500 }
  summary .zus { font-size:.82em; opacity:.75 }
  .pos { color:var(--success-color,#2e7d32) } .neg { color:var(--error-color,#c62828) }
  .p { display:grid; grid-template-columns:48px 1fr auto; gap:2px 10px; padding:6px 16px 6px 24px; font-size:.9em; align-items:baseline;
    background:var(--secondary-background-color,rgba(127,127,127,.06)) }
  .p .d { opacity:.7 } .p .x { min-width:0; overflow-wrap:anywhere } .p .x small { display:block; opacity:.65 }
  .p .b { text-align:right; font-variant-numeric:tabular-nums } .p .b small { display:block; opacity:.65 }
  .ist { padding:16px } .ist p { margin:0 0 12px; line-height:1.4 }
  .knopf { border:1px solid var(--primary-color,#03a9f4); background:transparent; border-radius:10px; padding:8px 14px; color:var(--primary-color,#03a9f4) }
  @media (max-width:600px) { .ov { align-items:flex-end } .box, .box.breit { width:100%; border-radius:16px 16px 0 0; max-height:88vh } }
`;

class FinanzenKontoCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._child = null;
  }

  setConfig(config) {
    if (!config.konto || !KONTEN[config.konto]) throw new Error(`konto fehlt oder unbekannt: ${config.konto}`);
    if (!config.card || !config.card.entity) throw new Error("card.entity fehlt");
    this._config = config;
    this._baue();
  }

  async _baue() {
    const cfg = {
      ...this._config.card,
      tap_action: { action: "fire-dom-event", finanzen_konto: this._config.konto },
      icon_tap_action: { action: "fire-dom-event", finanzen_konto: this._config.konto },
    };
    try {
      const helpers = await window.loadCardHelpers();
      const el = helpers.createCardElement(cfg);
      this._child = el;
      if (this._hass) el.hass = this._hass;
      this.shadowRoot.innerHTML = "<style>:host{display:block}</style>";
      this.shadowRoot.appendChild(el);
      this.removeEventListener("ll-custom", this._onCustom);
      this._onCustom = (ev) => {
        if (ev.detail && ev.detail.finanzen_konto === this._config.konto) {
          ev.stopPropagation();
          this._oeffne();
        }
      };
      this.addEventListener("ll-custom", this._onCustom);
    } catch (err) {
      this.shadowRoot.innerHTML = `<ha-card style="padding:12px">Kachel nicht ladbar: ${esc(err.message || err)}</ha-card>`;
    }
  }

  set hass(hass) {
    this._hass = hass;
    if (this._child) this._child.hass = hass;
  }

  getCardSize() { return 1; }

  getGridOptions() {
    const c = this._child;
    return (c && c.getGridOptions && c.getGridOptions()) || { columns: 6, rows: 1 };
  }

  _kopf(k, saldo, stand, zurueck) {
    return `<div class="kopf">${zurueck ? '<button class="zurueck" aria-label="Zurück">‹</button>' : ""}
      <div class="titel"><b>${esc(k.name)}</b><span>${esc(saldo)}</span>${stand ? `<small>${esc(stand)}</small>` : ""}</div>
      <button class="zu" aria-label="Schließen">✕</button></div>`;
  }

  /* Ansicht „Alle Buchungen“ von Giro- und Gemeinschaftskonto: Reiter Geplant | Ist */
  _planAnsicht(root, h, k, saldo, stand, zu, reiter) {
    const box = root.querySelector(".box");
    box.classList.add("breit");
    const d = tageAlsPlan(h, k);
    let koerper;
    if (reiter === "ist") {
      const letzte = istLetzte(h, k);
      if (letzte) {
        const heute = heuteIso();
        const zeilen = letzte.map((p) => `<div class="p"><span class="d">${p.datum.slice(8, 10)}.${p.datum.slice(5, 7)}.</span>
          <span class="x">${esc(p.text)}<small>${esc(ART[p.art] || p.art)}${p.datum === heute ? " · heute" : ""}</small></span>
          <span class="b ${p.betrag < 0 ? "neg" : "pos"}">${eurPlus.format(p.betrag)}</span></div>`).join("");
        koerper = `<div class="hinweis">Gebucht heute und die zwei Umsätze davor (neueste zuerst). Alles Weitere steht in der Umsatzliste.</div>
          ${zeilen || '<div class="leer">Noch keine gebuchten Umsätze in der Tagesvorschau.</div>'}
          <div class="ist"><button class="knopf" id="ist-oeffnen">Alle Umsätze in der Umsatzliste</button></div>`;
      } else {
        koerper = `<div class="ist"><p>Die bereits gebuchten Bankumsätze und manuellen Buchungen dieses Kontos stehen in der Umsatzliste,
          vorgefiltert auf „${esc(k.filter)}“ und „Nur Ist“ (ohne geplante und vorgemerkte Buchungen).</p>
          <button class="knopf" id="ist-oeffnen">Umsatzliste öffnen</button></div>`;
      }
    } else if (!d) {
      koerper = '<div class="leer">Für dieses Konto gibt es keine Tagesvorschau. Sie entsteht aus Umsätzen, Serien und geplanten Buchungen (sensor.finanzen_tage); beim Gemeinschaftskonto ohne eigene Buchungen fehlt sie.</div>';
    } else {
      const monate = d.monate.map((m, i) => {
        const zeilen = m.posten.map((p) => `<div class="p"><span class="d">${p.datum.slice(8, 10)}.${p.datum.slice(5, 7)}.</span>
          <span class="x">${esc(p.text)}<small>${esc(ART[p.art] || p.art)}</small></span>
          <span class="b ${p.betrag < 0 ? "neg" : "pos"}">${eurPlus.format(p.betrag)}<small>${p.saldo === null || p.saldo === undefined ? "" : eur.format(p.saldo)}</small></span></div>`).join("");
        return `<details${i === 0 ? " open" : ""}><summary><span class="mon">${esc(m.label)}</span>
          <span class="sal">${m.saldo === null ? "–" : eur.format(m.saldo)}</span>
          <span class="zus"><span class="pos">${eurPlus.format(m.zugang)}</span> · <span class="neg">${eurPlus.format(m.abgang)}</span></span>
          <span></span></summary>${zeilen || '<div class="p"><span></span><span class="x">keine geplanten Posten</span><span></span></div>'}</details>`;
      }).join("");
      const bis = d.bis ? `${d.bis.slice(8, 10)}.${d.bis.slice(5, 7)}.${d.bis.slice(0, 4)}` : "";
      const text = `Kontostand je Monatsende laut Tagesvorschau (bis ${esc(bis)}). Enthalten sind geplante Überweisungen, Serien, Vormerkungen
        und Gegenbuchungen; bereits gebuchte Bankumsätze stehen im Reiter „Ist“. Beim Posten steht der Kontostand am Tagesende.
        Reine Vorschau; die Prognose ändert sich dadurch nicht. Berechnet: ${esc(String(d.berechnet || ""))}`;
      koerper = `<div class="hinweis">${text}</div>${monate}`;
    }
    box.innerHTML = `${this._kopf(k, saldo, stand, true)}
      <div class="reiter"><button data-r="geplant" class="${reiter === "ist" ? "" : "an"}">Geplant</button>
      <button data-r="ist" class="${reiter === "ist" ? "an" : ""}">Ist</button></div>${koerper}`;
    root.querySelector(".zu").addEventListener("click", zu);
    root.querySelector(".zurueck").addEventListener("click", () => { zu(); this._oeffne(); });
    root.querySelectorAll(".reiter button").forEach((b) => b.addEventListener("click",
      () => this._planAnsicht(root, h, k, saldo, stand, zu, b.dataset.r)));
    const ist = root.getElementById("ist-oeffnen");
    if (ist) ist.addEventListener("click", () => {
      filterUebergeben("", k.filter);
      artUebergeben("ist");
      monatUebergeben();
      gehe("umsaetze");
      zu();
    });
  }

  _oeffne() {
    const h = this._hass;
    const k = KONTEN[this._config.konto];
    const ent = this._config.card.entity;
    const st = h.states[ent];
    const zahl = st ? Number(st.state) : NaN;
    const saldo = Number.isFinite(zahl) ? eur.format(zahl) : (st ? st.state : "–");
    const stand = st && st.attributes.stand ? String(st.attributes.stand) : "";
    const liste = k.aktionen
      .map((id) => AKTIONEN[id])
      .filter((a) => a && a.show(h, k));

    const host = document.createElement("div");
    host.setAttribute("data-finanzen-dialog", "");
    document.body.appendChild(host);
    const root = host.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${STIL}</style>
    <div class="ov"><div class="box" role="dialog" aria-modal="true" aria-label="${esc(k.name)}">
      ${this._kopf(k, saldo, stand, false)}
      <div class="frage">Was möchtest du tun?</div>
      ${liste.length ? liste.map((a, i) => {
        const hint = a.hint(h, k);
        return `<button class="row" data-i="${i}"><ha-icon icon="${a.icon}"></ha-icon>
          <span class="t"><b>${esc(a.text(h, k))}</b>${hint ? `<small>${esc(hint)}</small>` : ""}</span>
          <ha-icon class="chev" icon="mdi:chevron-right"></ha-icon></button>`;
      }).join("") : '<div class="leer">Für dieses Konto gibt es hier noch keine Aktionen.</div>'}
      <div class="meldung" id="meldung"></div>
    </div></div>`;

    const zu = () => { document.removeEventListener("keydown", taste); host.remove(); };
    const taste = (e) => { if (e.key === "Escape") zu(); };
    document.addEventListener("keydown", taste);
    root.querySelector(".zu").addEventListener("click", zu);
    root.querySelector(".ov").addEventListener("click", (e) => { if (e.target.classList.contains("ov")) zu(); });
    root.querySelectorAll(".row").forEach((b) => b.addEventListener("click", async () => {
      const a = liste[Number(b.dataset.i)];
      if (a.panel && a.panel(k)) {
        this._planAnsicht(root, h, k, saldo, stand, zu, "geplant");
        return;
      }
      root.querySelectorAll(".row").forEach((x) => { x.disabled = true; });
      try {
        await a.run(h, k);
        zu();
      } catch (err) {
        root.getElementById("meldung").textContent = (err && err.message) || "Aktion fehlgeschlagen";
        root.querySelectorAll(".row").forEach((x) => { x.disabled = false; });
      }
    }));
  }
}

customElements.define("finanzen-konto-card", FinanzenKontoCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "finanzen-konto-card", name: "Finanzen Konto-Kachel", description: "Konto-Kachel mit Aktionsdialog" });

/* Filter-Übergabe: finanzen-grid-card übernimmt beim Öffnen "Reiter|Filtertext" aus sessionStorage. */
customElements.whenDefined("finanzen-grid-card").then((cls) => {
  const proto = cls.prototype;
  const d = Object.getOwnPropertyDescriptor(proto, "hass");
  if (!d || !d.set || proto.__kontoFilterPatch) return;
  proto.__kontoFilterPatch = true;
  Object.defineProperty(proto, "hass", {
    configurable: true,
    enumerable: d.enumerable,
    get: d.get,
    set(h) {
      d.set.call(this, h);
      if (!this._config || !this._config.filter || !Array.isArray(this._seiten) || !this._seiten.length) return;
      let v = null;
      try { v = sessionStorage.getItem(FILTER_KEY); } catch (e) { /* ignorieren */ }
      if (!v) return;
      try { sessionStorage.removeItem(FILTER_KEY); } catch (e) { /* ignorieren */ }
      const i = v.indexOf("|");
      const tab = i >= 0 ? v.slice(0, i) : "";
      const text = i >= 0 ? v.slice(i + 1) : v;
      if (tab) {
        const idx = this._seiten.findIndex((p) => String(p.tab || "").startsWith(tab));
        if (idx >= 0) this._seite = idx;
      }
      this._filter = text;
      this._render();
    },
  });
});

/* Umsatzliste: Auswahl „Konto“ und „Ist / geplant“ (finanzen-grid-card mit konto_filter: true).
 * Die Zeilen werden nur ausgeblendet (hidden), das Suchfeld arbeitet unabhängig davon weiter.
 * Kommt über die Filter-Übergabe genau ein Kontoname als Suchtext an, wird er zur Konto-Auswahl.
 * Jeder Schritt ist abgesichert: ein Fehler hier darf die Tabelle nie leer lassen. */
customElements.whenDefined("finanzen-grid-card").then((cls) => {
  const proto = cls.prototype;
  if (proto.__kontoAuswahlPatch || typeof proto._render !== "function") return;
  proto.__kontoAuswahlPatch = true;
  const original = proto._render;
  const GEPLANT = /^(geplant|vorgemerkt)/i;

  function vorbereiten(karte) {
    const konten = [...new Set(karte._seiten.flatMap((p) => (p.zeilen || []).map((z) => z.konto)).filter(Boolean))]
      .sort((a, b) => a.localeCompare(b, "de"));
    const f = String(karte._filter || "").trim().toLowerCase();
    const treffer = f && konten.find((x) => x.toLowerCase() === f);
    if (treffer) { karte._kontoF = treffer; karte._filter = ""; }
    let art = null;
    try { art = sessionStorage.getItem(ART_KEY); } catch (e) { /* ignorieren */ }
    if (art) {
      try { sessionStorage.removeItem(ART_KEY); } catch (e) { /* ignorieren */ }
      const [wert, zeit] = art.split("|");
      if ((wert === "ist" || wert === "geplant") && Date.now() - Number(zeit) < 30000) karte._artF = wert;
    }
    return konten;
  }

  function auswahlEinbauen(karte, konten) {
    const r = karte.shadowRoot;
    const s = karte._seiten[karte._seite];
    const werk = r.querySelector(".werkzeug");
    if (!werk || !s) return;
    const wahlfeld = (id, titel, opts, aktuell) =>
      `<select data-auswahl="${id}" aria-label="${esc(titel)}" style="width:auto;flex:0 0 auto;padding:4px 6px;min-height:2em">${
        opts.map(([v, t]) => `<option value="${esc(v)}"${v === (aktuell || "") ? " selected" : ""}>${esc(t)}</option>`).join("")}</select>`;
    werk.insertAdjacentHTML("afterbegin",
      "<style>tr[hidden]{display:none !important}</style>" +
      wahlfeld("konto", "Konto", [["", "Alle Konten"], ...konten.map((x) => [x, x])], karte._kontoF) +
      wahlfeld("art", "Ist oder geplant", [["", "Ist + geplant"], ["ist", "Nur Ist (gebucht)"], ["geplant", "Nur geplant"]], karte._artF) +
      '<span class="anz" style="font-size:.85em;opacity:.75"></span>');

    const zeilen = s.zeilen || [];
    const rows = [...r.querySelectorAll("tbody tr[data-t]")].filter((tr) => !tr.classList.contains("summe"));
    const anwenden = () => {
      let n = 0;
      rows.forEach((tr, i) => {
        const z = zeilen[i];
        if (!z) return;
        const istGeplant = GEPLANT.test(String(z.art || ""));
        const ok = (!karte._kontoF || z.konto === karte._kontoF) &&
          (!karte._artF || (karte._artF === "geplant") === istGeplant);
        tr.hidden = !ok;
        if (ok) n += 1;
      });
      const anz = r.querySelector(".anz");
      if (anz) anz.textContent = karte._kontoF || karte._artF ? `${n} von ${rows.length} Zeilen` : "";
    };
    r.querySelectorAll("select[data-auswahl]").forEach((sel) => sel.addEventListener("change", () => {
      if (sel.dataset.auswahl === "konto") karte._kontoF = sel.value;
      else karte._artF = sel.value;
      anwenden();
    }));
    anwenden();
  }

  proto._render = function () {
    const cfg = this._config;
    if (!cfg || !cfg.konto_filter || !Array.isArray(this._seiten) || !this._seiten.length) return original.call(this);
    let konten = [];
    try { konten = vorbereiten(this); } catch (err) { console.error("finanzen: Konto-Auswahl (vorbereiten)", err); }
    original.call(this);
    try { auswahlEinbauen(this, konten); } catch (err) { console.error("finanzen: Konto-Auswahl (einbauen)", err); }
  };
});
