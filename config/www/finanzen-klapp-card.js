/* Finanzen-Klappkarte: fasst Karten zu einem auf- und zuklappbaren Block zusammen.
 *
 * Konfiguration:
 *   type: custom:finanzen-klapp-card
 *   key: tage_vorschau        # eindeutiger Name, unter dem der Zustand (auf/zu) im Browser gemerkt wird
 *   open: true                # optional: Startzustand, wenn noch nichts gemerkt ist (Standard: aufgeklappt)
 *   cards: [ ... ]            # erste Karte = Kopfzeile (bleibt immer sichtbar, z. B. eine Überschrift),
 *                             # alle weiteren Karten werden beim Zuklappen ausgeblendet
 *
 * Der Pfeil links klappt auf und zu. Der Zustand gilt je Browser/Gerät (localStorage) und
 * überlebt ein Neuladen. Ausgeblendete Karten bleiben im Hintergrund aktuell.
 */
const PREFIX = "finanzen_klapp_";

class FinanzenKlappCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._kinder = [];
    this._offen = true;
  }

  setConfig(config) {
    if (!Array.isArray(config.cards) || config.cards.length < 1) throw new Error("cards fehlt (mindestens die Kopfkarte)");
    this._config = config;
    this._offen = config.open !== false;
    try {
      const v = localStorage.getItem(PREFIX + (config.key || ""));
      if (v === "0") this._offen = false;
      if (v === "1") this._offen = true;
    } catch (e) { /* ohne gemerkten Zustand weiter */ }
    this._baue();
  }

  async _baue() {
    const cfg = this._config;
    this.shadowRoot.innerHTML = `<style>
      :host { display:block }
      .kopf { display:flex; align-items:center; gap:4px }
      .kopfkarte { flex:1; min-width:0 }
      button.pfeil { flex:none; width:40px; height:40px; border:none; border-radius:50%; background:transparent;
        color:var(--primary-text-color); cursor:pointer; display:flex; align-items:center; justify-content:center; padding:0 }
      button.pfeil:hover { background:var(--secondary-background-color) }
      button.pfeil ha-icon { transition:transform .2s; --mdc-icon-size:26px }
      button.pfeil[aria-expanded="false"] ha-icon { transform:rotate(-90deg) }
      .inhalt { display:flex; flex-direction:column; gap:var(--row-gap,8px); margin-top:8px }
      .inhalt[hidden] { display:none }
      .fehler { padding:12px; color:var(--error-color,#c62828) }
    </style>
    <div class="kopf"><button class="pfeil" aria-label="Auf- oder zuklappen"><ha-icon icon="mdi:chevron-down"></ha-icon></button>
      <div class="kopfkarte"></div></div>
    <div class="inhalt"></div>`;
    const r = this.shadowRoot;
    const knopf = r.querySelector(".pfeil");
    knopf.addEventListener("click", () => this._umschalten());
    try {
      const helpers = await window.loadCardHelpers();
      this._kinder = cfg.cards.map((c) => {
        const el = helpers.createCardElement(c);
        if (this._hass) el.hass = this._hass;
        return el;
      });
      r.querySelector(".kopfkarte").appendChild(this._kinder[0]);
      const inhalt = r.querySelector(".inhalt");
      this._kinder.slice(1).forEach((el) => inhalt.appendChild(el));
    } catch (err) {
      r.querySelector(".inhalt").innerHTML = `<div class="fehler">Karten nicht ladbar: ${String((err && err.message) || err)}</div>`;
    }
    this._anwenden();
  }

  _anwenden() {
    const r = this.shadowRoot;
    const knopf = r.querySelector(".pfeil");
    const inhalt = r.querySelector(".inhalt");
    if (!knopf || !inhalt) return;
    knopf.setAttribute("aria-expanded", this._offen ? "true" : "false");
    inhalt.hidden = !this._offen;
  }

  _umschalten() {
    this._offen = !this._offen;
    try { localStorage.setItem(PREFIX + ((this._config && this._config.key) || ""), this._offen ? "1" : "0"); } catch (e) { /* ignorieren */ }
    this._anwenden();
    // Karten, die im zugeklappten Zustand nicht gemessen werden konnten, beim Aufklappen neu zeichnen lassen
    if (this._offen) window.dispatchEvent(new Event("resize"));
  }

  set hass(hass) {
    this._hass = hass;
    this._kinder.forEach((el) => { el.hass = hass; });
  }

  getCardSize() {
    return this._offen ? 6 : 1;
  }

  getGridOptions() {
    return { columns: "full" };
  }
}

customElements.define("finanzen-klapp-card", FinanzenKlappCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "finanzen-klapp-card", name: "Finanzen Klappkarte", description: "Block mit auf- und zuklappbarem Inhalt" });
