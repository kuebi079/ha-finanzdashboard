/* Finanzen-Tabellenkarte mit Datenquelle per Dienst: custom:finanzen-grid-card-q
 *
 * Wie finanzen-grid-card (erbt alles, auch die Erweiterungen von konto-card, umsatz-sort, fach-sync),
 * holt die Seiten aber nicht aus einem Sensor-Attribut, sondern per Dienst-Antwort:
 *   pyscript.finanzen_app_lesen(quelle, pfad)  ->  response.daten
 * Der Sensor (entity) liefert nur noch das Signal "es gibt neue Daten" (Zustand oder Attribut berechnet).
 *
 * Konfiguration wie bei finanzen-grid-card, zusätzlich:
 *   quelle: umsaetze | pruefen | fach | ...   (Name der Quelle in finanzen_app_lesen)
 *
 * Laufende Eingaben werden nicht überschrieben: Bei einem Treffer in einem Eingabefeld bleiben die neuen
 * Daten vorgemerkt und werden beim nächsten hass-Update übernommen.
 */
customElements.whenDefined("finanzen-grid-card").then((Basis) => {
  if (customElements.get("finanzen-grid-card-q")) return;

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  class FinanzenGridCardQ extends Basis {
    setConfig(config) {
      if (!config.quelle) throw new Error("quelle fehlt");
      super.setConfig(config);
      this._quelleKey = "";
      this._quelleDaten = null;
      this._quelleJson = "";
      this._quelleNeu = false;
      this._quelleZeigt = false;
    }

    get hass() {
      return this._hass;
    }

    set hass(hass) {
      const cfg = this._config;
      const st = hass.states[cfg.entity];
      this._hass = hass;
      if (!st) {
        super.hass = hass;   // Basis zeigt "Sensor … nicht gefunden"
        return;
      }
      const key = `${st.state}|${st.attributes.berechnet || ""}`;
      if (key !== this._quelleKey) {
        this._quelleKey = key;
        this._quelleLaden(hass);
      }
      if (!this._quelleDaten) {
        if (!this._quelleZeigt) {
          this._quelleZeigt = true;
          this._zeige('<div class="leer">Lade …</div>');
        }
        return;
      }
      if (!this._quelleNeu) return;
      // Basis-Setter liest st.attributes[pages]: dort die geladenen Daten einsetzen, ohne den States-Katalog zu kopieren
      const pages = cfg.pages || "seiten";
      const falsch = { ...st, attributes: { ...st.attributes, [pages]: this._quelleDaten } };
      const states = new Proxy(hass.states, { get: (t, p) => (p === cfg.entity ? falsch : t[p]) });
      const h2 = Object.create(hass, { states: { value: states } });
      super.hass = h2;
      this._hass = hass;
      if (this._json === this._quelleJson) this._quelleNeu = false;   // sonst wurde wegen einer laufenden Eingabe übersprungen
    }

    async _quelleLaden(hass) {
      const lauf = (this._quelleLauf = (this._quelleLauf || 0) + 1);
      try {
        const r = await hass.callWS({
          type: "call_service", domain: "pyscript", service: "finanzen_app_lesen",
          service_data: { quelle: this._config.quelle, pfad: this._config.pages || "seiten" },
          return_response: true,
        });
        if (lauf !== this._quelleLauf) return;   // eine neuere Anfrage hat diese überholt
        const res = r && r.response;
        if (!res || !res.ok) throw new Error((res && res.fehler) || "keine Antwort");
        this._quelleDaten = res.daten || [];
        this._quelleJson = JSON.stringify(this._quelleDaten);
        this._quelleNeu = true;
        this.hass = this._hass || hass;
      } catch (err) {
        if (lauf !== this._quelleLauf) return;
        const text = (err && (err.message || err.code)) || String(err);
        console.error("finanzen-grid-card-q: Daten nicht ladbar", err);
        if (!this._quelleDaten) this._zeige(`<div class="leer">Daten nicht ladbar: ${esc(text)}</div>`);
        setTimeout(() => { this._quelleKey = ""; }, 5000);   // erneuter Versuch beim nächsten hass-Update
      }
    }
  }

  customElements.define("finanzen-grid-card-q", FinanzenGridCardQ);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "finanzen-grid-card-q", name: "Finanzen Tabelle (Dienst)", description: "Wie die Finanz-Tabelle, Daten per Dienst-Antwort" });
});
