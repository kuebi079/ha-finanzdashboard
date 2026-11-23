/* Finanzen: Feld "Händler / Notiz" mit Vorschlagsliste (Reiter Erfassen).
 *
 * Als Zeile in einer entities-Karte oder als eigene Karte:
 *   - type: custom:finanzen-haendler-card
 *     entity: input_text.finanzen_buchung_text
 *     name: Händler / Notiz            (optional)
 *
 * Freitext bleibt immer möglich. Beim Tippen erscheinen darunter bis zu 8 passende Gegenparteien aus den echten Bankumsätzen der
 * letzten 12 Monate (Dienst pyscript.finanzen_stat_haendler, häufigste zuerst, Umlaute egal: "bäcker" findet "BAECKER").
 * Ein Tipp auf einen Vorschlag übernimmt ihn. Der Wert steht immer im Helfer (input_text.set_value), pyscript.finanzen_erfassen liest ihn von dort.
 * Fehler beim Laden der Liste lassen das Feld als normales Textfeld weiterarbeiten.
 */
const CACHE_MS = 5 * 60 * 1000;
const MAX_TREFFER = 8;
const TAB_GRUND = { "ä": "a", "ö": "o", "ü": "u", "ß": "ss" };
const TAB_AE = { "ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss" };

const form = (text, tab) =>
  String(text || "").toLowerCase().replace(/[äöüß]/g, (c) => tab[c]).split(/\s+/).filter(Boolean).join(" ");

/* Wie _enthaelt() im Statistik-Modul: Teilstring in zwei Umlaut-Schreibweisen. */
const passt = (name, such) => {
  const s1 = form(such, TAB_GRUND);
  const s2 = form(such, TAB_AE);
  return (s1 && form(name, TAB_GRUND).includes(s1)) || (s2 && form(name, TAB_AE).includes(s2));
};

const beginnt = (name, such) => {
  const s1 = form(such, TAB_GRUND);
  const s2 = form(such, TAB_AE);
  return (s1 && form(name, TAB_GRUND).startsWith(s1)) || (s2 && form(name, TAB_AE).startsWith(s2));
};

/* Die Liste gilt für alle Instanzen (Desktop und mobil laden sie getrennt, je Seitenaufruf einmal). */
let _liste = null;
let _geladenUm = 0;
let _laufend = null;

const ladeListe = (hass) => {
  if (_liste && Date.now() - _geladenUm < CACHE_MS) return Promise.resolve(_liste);
  if (_laufend) return _laufend;
  _laufend = hass
    .callWS({ type: "call_service", domain: "pyscript", service: "finanzen_stat_haendler", service_data: {}, return_response: true })
    .then((antwort) => {
      const r = antwort && antwort.response;
      if (r && r.ok && Array.isArray(r.haendler)) {
        _liste = r.haendler;
        _geladenUm = Date.now();
      }
      return _liste || [];
    })
    .catch((err) => {
      console.warn("finanzen-haendler-card: Liste nicht geladen", err);
      return _liste || [];
    })
    .finally(() => {
      _laufend = null;
    });
  return _laufend;
};

class FinanzenHaendlerCard extends HTMLElement {
  setConfig(config) {
    if (!config || !config.entity) throw new Error("entity fehlt");
    this._config = config;
    this._baue();
    this._beschrifte();
  }

  set hass(hass) {
    this._hass = hass;
    this._abgleich();
  }

  getCardSize() {
    return 2;
  }

  disconnectedCallback() {
    clearTimeout(this._timer);
    clearTimeout(this._zu);
  }

  _baue() {
    if (this._wurzel) return;
    this._wurzel = this.attachShadow({ mode: "open" });
    this._wurzel.innerHTML = `
      <style>
        :host { display: block; padding: 6px 0; }
        label { display: block; font-size: 12px; color: var(--secondary-text-color); margin: 0 0 4px 2px; }
        .feld { position: relative; }
        input {
          box-sizing: border-box; width: 100%; font: inherit; font-size: 16px; color: var(--primary-text-color);
          background: var(--input-fill-color, var(--secondary-background-color, transparent));
          border: 1px solid var(--divider-color, #888); border-radius: 8px; padding: 10px 40px 10px 12px; min-width: 0;
        }
        input:focus { outline: none; border-color: var(--primary-color); }
        button.leer {
          position: absolute; right: 2px; top: 50%; transform: translateY(-50%); width: 36px; height: 36px; border: 0;
          background: none; color: var(--secondary-text-color); font-size: 16px; cursor: pointer; display: none;
        }
        .liste { display: none; margin-top: 4px; max-height: 15em; overflow-y: auto; border: 1px solid var(--divider-color, #888);
          border-radius: 8px; background: var(--card-background-color, transparent); }
        .liste.offen { display: block; }
        .kopf { font-size: 11px; color: var(--secondary-text-color); padding: 6px 12px 2px; text-transform: uppercase; letter-spacing: .04em; }
        .eintrag { display: flex; justify-content: space-between; align-items: center; gap: 8px; padding: 10px 12px; min-height: 20px;
          cursor: pointer; color: var(--primary-text-color); border-top: 1px solid var(--divider-color, #888); }
        .kopf + .eintrag { border-top: 0; }
        .eintrag:hover, .eintrag:active { background: var(--secondary-background-color); }
        .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
        .anzahl { flex: none; font-size: 12px; color: var(--secondary-text-color); }
      </style>
      <label></label>
      <div class="feld">
        <input type="text" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" enterkeyhint="done">
        <button class="leer" type="button" title="Leeren" aria-label="Leeren">✕</button>
      </div>
      <div class="liste" role="listbox"></div>`;
    this._label = this._wurzel.querySelector("label");
    this._eingabe = this._wurzel.querySelector("input");
    this._leer = this._wurzel.querySelector("button.leer");
    this._listeEl = this._wurzel.querySelector(".liste");

    this._eingabe.addEventListener("input", () => {
      this._planeSchreiben();
      this._zeigeListe();
      this._pruefeLeer();
    });
    this._eingabe.addEventListener("focus", () => {
      clearTimeout(this._zu);
      this._fokus = true;
      ladeListe(this._hass).then(() => this._zeigeListe());
      this._zeigeListe();
    });
    this._eingabe.addEventListener("blur", () => {
      this._fokus = false;
      this._schreibeJetzt();
      /* kurze Verzögerung, damit ein Tipp auf einen Vorschlag noch ankommt */
      this._zu = setTimeout(() => this._schliesse(), 200);
    });
    this._eingabe.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter") this._eingabe.blur();
      if (ev.key === "Escape") this._schliesse();
    });
    /* pointerdown abfangen: das Feld behält den Fokus, die Tastatur bleibt, bis der Eintrag übernommen ist */
    this._listeEl.addEventListener("pointerdown", (ev) => ev.preventDefault());
    this._listeEl.addEventListener("click", (ev) => {
      const el = ev.target.closest(".eintrag");
      if (!el) return;
      this._uebernehme(el.dataset.name);
    });
    this._leer.addEventListener("pointerdown", (ev) => ev.preventDefault());
    this._leer.addEventListener("click", () => {
      this._eingabe.value = "";
      this._schreibeJetzt(true);
      this._pruefeLeer();
      this._zeigeListe();
    });
  }

  _beschrifte() {
    const st = this._hass && this._hass.states[this._config.entity];
    this._label.textContent = this._config.name || (st && st.attributes.friendly_name) || "Händler / Notiz";
  }

  _stand() {
    const st = this._hass && this._hass.states[this._config.entity];
    if (!st || st.state === "unknown" || st.state === "unavailable") return "";
    return st.state;
  }

  _abgleich() {
    if (!this._eingabe) return;
    const st = this._hass.states[this._config.entity];
    if (st && st.attributes && st.attributes.max) this._eingabe.maxLength = Number(st.attributes.max);
    this._beschrifte();
    const stand = this._stand();
    /* Das Feld spiegelt den Helfer (z. B. leer nach "Erfassen"), außer eine eigene Eingabe steht aus oder eine eigene
       Schreibung ist noch unterwegs (dann kommen zuerst veraltete Zustände an, die ignoriert werden). */
    /* Wird der Helfer von außen geleert (Erfassen), gilt das immer: Eingabe verwerfen, nichts Ausstehendes mehr schreiben */
    if (stand === "" && this._vorher && this._vorher !== "") {
      clearTimeout(this._timer);
      this._ausstehend = false;
      this._erwartet = undefined;
    }
    this._vorher = stand;
    if (this._erwartet !== undefined && (stand === this._erwartet || Date.now() > this._erwartetBis)) this._erwartet = undefined;
    if (!this._ausstehend && this._erwartet === undefined && this._eingabe.value !== stand) {
      this._eingabe.value = stand;
      this._pruefeLeer();
    }
  }

  _planeSchreiben() {
    this._ausstehend = true;
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this._schreibeJetzt(), 400);
  }

  _schreibeJetzt(erzwingen) {
    clearTimeout(this._timer);
    if (!this._ausstehend && !erzwingen) return;
    this._ausstehend = false;
    const wert = this._eingabe.value;
    if (wert === this._stand() && !erzwingen) return;
    if (wert !== this._stand()) {
      this._erwartet = wert;
      this._erwartetBis = Date.now() + 3000;
    }
    this._hass.callService("input_text", "set_value", { entity_id: this._config.entity, value: wert }).catch((err) => {
      console.error("finanzen-haendler-card: Wert nicht gespeichert", err);
    });
  }

  _uebernehme(name) {
    this._eingabe.value = (name || "").slice(0, this._eingabe.maxLength > 0 ? this._eingabe.maxLength : undefined);
    this._ausstehend = true;
    this._schreibeJetzt(true);
    this._schliesse();
    this._pruefeLeer();
    this._eingabe.blur();
  }

  _pruefeLeer() {
    this._leer.style.display = this._eingabe.value ? "block" : "none";
  }

  _schliesse() {
    this._listeEl.classList.remove("offen");
    this._listeEl.textContent = "";
  }

  _zeigeListe() {
    if (!this._fokus || !_liste || !_liste.length) return this._schliesse();
    const such = this._eingabe.value.trim();
    let treffer;
    if (!such) {
      treffer = _liste.slice(0, MAX_TREFFER);
    } else {
      treffer = _liste.filter((h) => passt(h.name, such));
      /* Anfang des Namens zuerst, danach die Reihenfolge der Liste (häufigste zuerst) */
      treffer.sort((a, b) => Number(beginnt(b.name, such)) - Number(beginnt(a.name, such)));
      treffer = treffer.filter((h) => form(h.name, TAB_GRUND) !== form(such, TAB_GRUND)).slice(0, MAX_TREFFER);
    }
    if (!treffer.length) return this._schliesse();
    this._listeEl.textContent = "";
    const kopf = document.createElement("div");
    kopf.className = "kopf";
    kopf.textContent = such ? "Bekannte Händler" : "Häufigste Händler";
    this._listeEl.appendChild(kopf);
    treffer.forEach((h) => {
      const el = document.createElement("div");
      el.className = "eintrag";
      el.setAttribute("role", "option");
      el.dataset.name = h.name;
      const n = document.createElement("span");
      n.className = "name";
      n.textContent = h.name;
      const a = document.createElement("span");
      a.className = "anzahl";
      a.textContent = `${h.anzahl}×`;
      el.append(n, a);
      this._listeEl.appendChild(el);
    });
    this._listeEl.classList.add("offen");
  }
}

if (!customElements.get("finanzen-haendler-card")) {
  customElements.define("finanzen-haendler-card", FinanzenHaendlerCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "finanzen-haendler-card", name: "Finanzen: Händler / Notiz", description: "Textfeld mit Vorschlägen aus den Bankumsätzen" });
}
