/* Finanzen-Statistikkarte: custom:finanzen-statistik-card
 *
 * Umsätze nach Gegenparteien auswerten (Konten wählbar, ohne Umbuchungen): Auswahl per Suche und Mehrfachauswahl,
 * Stichwörter, Datumsbereich, Durchschnitte pro Woche/Monat/Quartal/Jahr, laufendes Jahr und 12 Monate rollierend.
 * Auswahlregeln lassen sich unter einem Namen speichern; beim Laden wird immer mit den aktuellen Buchungen gerechnet.
 *
 * Konfiguration: keine nötig (type: custom:finanzen-statistik-card).
 * Daten: Dienste pyscript.finanzen_stat_* (Dienst-Antwort, nichts im Sensor/Recorder).
 */
const ESC = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const EUR = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const eur = (n) => EUR.format(Number(n || 0));
const de = (iso) => (iso ? `${iso.slice(8, 10)}.${iso.slice(5, 7)}.${iso.slice(0, 4)}` : "");
const BESTELLLINK = (nr) => `https://www.amazon.de/your-orders/order-details?orderID=${encodeURIComponent(nr)}&ref=ppx_yo2ov_dt_b_fed_order_details`;
const LEER = () => ({ gegenparteien: [], stichwoerter: [], ausschluesse: [], verwendungszweck: false, konten: [], planung: false });

class FinanzenStatistikCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._regel = LEER();
    this._von = "";
    this._bis = "";
    this._geladen = "";      // Name der geladenen gespeicherten Statistik
    this._namen = [];
    this._konten = [];       // wählbare Konten [{id,name,typ,standard}]
    this._kombi = false;     // Auswahl kombinieren (Gegenparteien ergänzen statt ersetzen)
    this._vorschlaege = [];
    this._treffer = [];
    this._ergebnis = null;
    this._hinweis = "";      // Rückmeldung (Speichern usw.)
    this._frage = null;      // {art: "ueberschreiben"|"umbenennen", name}
    this._loeschenBereit = false;
    this._lauf = 0;
    this._baue();
  }

  setConfig() { /* keine Konfiguration nötig */ }

  set hass(hass) {
    const erst = !this._hass;
    this._hass = hass;
    if (erst) this._start();
  }

  getCardSize() { return 10; }
  getGridOptions() { return { columns: "full" }; }

  // ------------------------------------------------------------------ Dienste
  async _dienst(dienst, daten) {
    const r = await this._hass.callWS({
      type: "call_service", domain: "pyscript", service: `finanzen_stat_${dienst}`,
      service_data: daten || {}, return_response: true,
    });
    const res = r && r.response;
    if (!res) throw new Error("keine Antwort");
    if (res.ok === false) throw new Error(res.fehler || "Fehler");
    return res;
  }

  async _start() {
    try { this._konten = (await this._dienst("konten")).konten || []; } catch (e) { this._meldung(`Konten nicht ladbar: ${e.message}`, true); }
    this._regel.konten = this._standardKonten();
    this._zeichneKonten();
    await this._namenLaden();
    this._vorschlagLaden("");
  }

  _standardKonten() { return this._konten.filter((k) => k.standard).map((k) => k.id); }

  _neueRegel() { return { ...LEER(), konten: this._standardKonten() }; }

  async _namenLaden() {
    try { this._namen = (await this._dienst("liste")).namen || []; } catch (e) { this._meldung(`Statistiken nicht ladbar: ${e.message}`, true); }
    this._zeichneListe();
  }

  _vorschlagLaden(suche) {
    clearTimeout(this._tVorschlag);
    this._tVorschlag = setTimeout(async () => {
      try {
        const res = await this._dienst("gegenparteien", { suche, limit: 30, konten: this._regel.konten });
        this._vorschlaege = res.gegenparteien || [];
      } catch (e) { this._vorschlaege = []; this._meldung(`Gegenparteien nicht ladbar: ${e.message}`, true); }
      this._zeichneVorschlaege();
    }, 250);
  }

  _aktualisieren() {
    clearTimeout(this._tRechne);
    this._tRechne = setTimeout(() => this._rechne(), 250);
  }

  async _rechne() {
    const lauf = ++this._lauf;
    const r = this._regel;
    if (!r.gegenparteien.length && !r.stichwoerter.length) {
      this._treffer = []; this._ergebnis = null; this._umsaetze = null;
      this._zeichneTreffer(); this._zeichneErgebnis(); this._zeichneUmsaetze();
      return;
    }
    try {
      const daten = { regel: r, von: this._von || "", bis: this._bis || "" };
      const [t, e, u] = await Promise.all([this._dienst("trefferliste", { regel: r }), this._dienst("berechnen", daten),
        this._dienst("umsaetze", daten)]);
      if (lauf !== this._lauf) return;   // eine neuere Anfrage hat diese überholt
      this._treffer = t.treffer || [];
      this._ergebnis = e;
      this._umsaetze = u;
    } catch (err) {
      if (lauf !== this._lauf) return;
      this._treffer = []; this._umsaetze = null; this._ergebnis = { fehler: err.message };
    }
    this._zeichneTreffer(); this._zeichneErgebnis(); this._zeichneUmsaetze();
  }

  // ------------------------------------------------------------------ Aufbau
  _baue() {
    this.shadowRoot.innerHTML = `<style>
      :host { display:block; container-type:inline-size }
      ha-card { padding:16px }
      h2 { font-size:18px; margin:0 0 12px; font-weight:500 }
      h3 { font-size:15px; margin:16px 0 8px; font-weight:500; color:var(--primary-text-color) }
      .raster { display:grid; grid-template-columns:1fr; gap:16px 24px }
      @container (min-width:700px) { .raster { grid-template-columns:1fr 1fr } }
      .zeile { display:flex; gap:8px; align-items:center; flex-wrap:wrap }
      label.feld { display:flex; flex-direction:column; gap:4px; font-size:13px; color:var(--secondary-text-color); flex:1 1 140px; min-width:0 }
      input[type=text], input[type=date], select { font:inherit; font-size:16px; padding:8px 10px; box-sizing:border-box; width:100%;
        color:var(--primary-text-color); background:var(--card-background-color); border:1px solid var(--divider-color); border-radius:8px }
      button { font:inherit; font-size:14px; padding:8px 12px; border-radius:8px; cursor:pointer; border:1px solid var(--divider-color);
        background:var(--secondary-background-color); color:var(--primary-text-color) }
      button.haupt { background:var(--primary-color); color:var(--text-primary-color,#fff); border-color:var(--primary-color) }
      button.gefahr { color:var(--error-color,#c62828) }
      .chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:8px }
      .chip { display:inline-flex; align-items:center; gap:6px; padding:4px 10px; border-radius:16px; font-size:14px;
        background:var(--secondary-background-color); border:1px solid var(--divider-color); max-width:100%; word-break:break-word }
      .chip button { border:none; background:none; padding:0 2px; font-size:16px; line-height:1; color:var(--secondary-text-color) }
      .chip.aus { text-decoration:line-through; opacity:.8 }
      .vorschlaege { max-height:220px; overflow:auto; border:1px solid var(--divider-color); border-radius:8px; margin-top:4px }
      .vorschlaege:empty { display:none }
      .vorschlaege button { display:flex; justify-content:space-between; gap:8px; width:100%; text-align:left; border:none; border-radius:0;
        background:transparent; padding:10px 12px; border-bottom:1px solid var(--divider-color) }
      .vorschlaege button:last-child { border-bottom:none }
      .klein { font-size:13px; color:var(--secondary-text-color) }
      .rechts { text-align:right; white-space:nowrap }
      table { width:100%; border-collapse:collapse; font-size:14px }
      th, td { padding:6px 4px; border-bottom:1px solid var(--divider-color); text-align:left; vertical-align:top }
      th.rechts, td.rechts { text-align:right }
      td.name { word-break:break-word }
      input[type=checkbox] { width:20px; height:20px; accent-color:var(--primary-color) }
      .schalter { display:flex; align-items:center; gap:8px; margin-top:8px; font-size:14px }
      .ergebnis { background:var(--secondary-background-color); border-radius:12px; padding:12px }
      .gross { font-size:26px; font-weight:500 }
      .zwei { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:12px }
      @container (max-width:420px) { .zwei { grid-template-columns:1fr } }
      .hinweis { margin-top:8px; font-size:14px }
      .notiz { font-size:.9em; font-style:italic; overflow-wrap:anywhere }
      a.bestell { text-decoration:none }
      details.ums > summary { cursor:pointer; font-weight:600; margin:12px 0 4px }
      .u { display:grid; grid-template-columns:5.2em 6.5em 1fr; gap:4px 8px; padding:4px 0; border-top:1px solid var(--divider-color,#444) }
      .u .betrag { text-align:right; font-variant-numeric:tabular-nums }
      .u .text { min-width:0; overflow-wrap:anywhere }
      .luecke { margin-top:4px; color:var(--warning-color,#b26a00) }
      .hinweis.fehler, .fehler { color:var(--error-color,#c62828) }
      .ausblick { margin-top:12px; padding:10px 12px; border-radius:10px; border:1px dashed var(--info-color,#0288d1); background:rgba(2,136,209,.06) }
      .ausblick .titel { font-weight:600; color:var(--info-color,#0288d1) }
      .u.plan { border-left:3px solid var(--info-color,#0288d1); padding-left:6px; background:rgba(2,136,209,.06) }
      .u.plan .betrag, .u.plan b { font-style:italic }
      .marke { display:inline-block; padding:0 6px; border-radius:8px; font-size:12px; color:#fff; background:var(--info-color,#0288d1) }
      .marke.alt { background:var(--warning-color,#b26a00) }
      .badge { display:inline-block; padding:2px 8px; border-radius:10px; background:var(--primary-color); color:var(--text-primary-color,#fff); font-size:12px; margin-left:6px }
    </style>
    <ha-card>
      <h2>Statistik</h2>
      <div class="raster">
        <div class="links">
          <h3 style="margin-top:0">Gespeicherte Statistik</h3>
          <div class="zeile"><label class="feld">Laden<select id="liste"></select></label></div>
          <div class="zeile" style="margin-top:8px">
            <label class="feld">Name<input type="text" id="name" placeholder="z. B. Bäcker" autocomplete="off"></label>
          </div>
          <div class="zeile" style="margin-top:8px">
            <button class="haupt" id="speichern">Speichern</button>
            <button id="umbenennen">Umbenennen</button>
            <button class="gefahr" id="loeschen">Löschen</button>
          </div>
          <div id="frage"></div>
          <div id="hinweis" class="hinweis"></div>

          <h3>Konten</h3>
          <div class="chips" id="konten"></div>

          <h3>Gegenparteien wählen</h3>
          <input type="text" id="suche" placeholder="Gegenpartei suchen …" autocomplete="off">
          <div class="vorschlaege" id="vorschlaege"></div>
          <label class="schalter"><input type="checkbox" id="kombi"> Auswahl kombinieren (neue Gegenpartei ergänzt die bisherige)</label>
          <div class="chips" id="gewaehlt"></div>

          <h3>Stichwörter</h3>
          <div class="zeile"><input type="text" id="stichwort" placeholder="Stichwort, Enter zum Hinzufügen" autocomplete="off" style="flex:1">
            <button id="stichwortPlus">+</button></div>
          <div class="chips" id="stichwoerter"></div>
          <label class="schalter"><input type="checkbox" id="zweck"> auch im Verwendungszweck suchen</label>

          <h3>Zeitraum</h3>
          <div class="zeile">
            <label class="feld">Von<input type="date" id="von"></label>
            <label class="feld">Bis<input type="date" id="bis"></label>
          </div>
          <div class="klein" style="margin-top:4px">Leer: von der ersten Buchung der Auswahl bis heute.</div>
          <label class="schalter"><input type="checkbox" id="planung"> inkl. vorgemerkt &amp; geplant (Ausblick)</label>
          <div class="klein">Zählt nicht in Summe und Ø, sondern erscheint getrennt als „Ausblick“ – bis zum Bis-Datum, wenn es in der Zukunft liegt, sonst bis Jahresende.</div>
        </div>
        <div class="rechts-spalte">
          <h3 style="margin-top:0">Ergebnis</h3>
          <div id="ergebnis" class="ergebnis"></div>
          <h3>Treffer je Gegenpartei</h3>
          <div id="treffer"></div>
          <div class="chips" id="aussortiert"></div>
          <div id="umsaetze"></div>
        </div>
      </div>
    </ha-card>`;
    const r = this.shadowRoot;
    const $ = (id) => r.getElementById(id);
    $("suche").addEventListener("input", (e) => this._vorschlagLaden(e.target.value.trim()));
    $("suche").addEventListener("focus", () => this._vorschlagLaden($("suche").value.trim()));
    $("stichwort").addEventListener("keydown", (e) => { if (e.key === "Enter") this._stichwortPlus(); });
    $("stichwortPlus").addEventListener("click", () => this._stichwortPlus());
    $("kombi").addEventListener("change", (e) => { this._kombi = e.target.checked; });
    $("zweck").addEventListener("change", (e) => { this._regel.verwendungszweck = e.target.checked; this._aktualisieren(); });
    $("planung").addEventListener("change", (e) => { this._regel.planung = e.target.checked; this._aktualisieren(); });
    $("von").addEventListener("change", (e) => { this._von = e.target.value; this._aktualisieren(); });
    $("bis").addEventListener("change", (e) => { this._bis = e.target.value; this._aktualisieren(); });
    $("liste").addEventListener("change", (e) => this._ladenName(e.target.value));
    $("speichern").addEventListener("click", () => this._speichern(false));
    $("umbenennen").addEventListener("click", () => this._umbenennen());
    $("loeschen").addEventListener("click", () => this._loeschen());
    r.addEventListener("click", (e) => this._klick(e));
    r.addEventListener("change", (e) => {
      const t = e.target;
      if (t.dataset && t.dataset.treffer !== undefined && !t.checked) this._ausschluss(t.dataset.treffer);
      if (t.dataset && t.dataset.konto !== undefined) this._kontoWahl(t.dataset.konto, t.checked);
    });
    this._zeichneAlles();
  }

  _klick(e) {
    const el = e.target.closest("[data-aktion]");
    if (!el) return;
    const a = el.dataset.aktion, w = el.dataset.wert;
    if (a === "waehle") this._waehle(w);
    else if (a === "entferne") this._entferne("gegenparteien", w);
    else if (a === "entferneWort") this._entferne("stichwoerter", w);
    else if (a === "wieder") this._entferne("ausschluesse", w);
    else if (a === "ja") this._frageAntwort(true);
    else if (a === "nein") this._frageAntwort(false);
  }

  // ------------------------------------------------------------------ Eingaben
  _waehle(name) {
    if (!this._kombi) {   // neue Auswahl: alles Bisherige verwerfen, Konten und Zeitraum bleiben
      this._regel.gegenparteien = []; this._regel.stichwoerter = []; this._regel.ausschluesse = [];
    }
    if (!this._regel.gegenparteien.some((g) => g.toLowerCase() === name.toLowerCase())) this._regel.gegenparteien.push(name);
    this._regel.ausschluesse = this._regel.ausschluesse.filter((a) => a.toLowerCase() !== name.toLowerCase());
    this._zeichneChips(); this._zeichneVorschlaege(); this._aktualisieren();
  }

  _kontoWahl(id, an) {
    const k = new Set(this._regel.konten);
    if (an) k.add(id); else k.delete(id);
    if (!k.size) { this._meldung("Mindestens ein Konto muss gewählt sein.", true); this._zeichneKonten(); return; }
    this._regel.konten = this._konten.map((x) => x.id).filter((x) => k.has(x));
    this._zeichneKonten(); this._vorschlagLaden(this.shadowRoot.getElementById("suche").value.trim()); this._aktualisieren();
  }

  _stichwortPlus() {
    const feld = this.shadowRoot.getElementById("stichwort");
    const w = feld.value.trim();
    feld.value = "";
    if (!w || this._regel.stichwoerter.some((s) => s.toLowerCase() === w.toLowerCase())) return;
    this._regel.stichwoerter.push(w);
    this._zeichneChips(); this._aktualisieren();
  }

  _entferne(liste, wert) {
    this._regel[liste] = this._regel[liste].filter((x) => x !== wert);
    this._zeichneChips(); this._zeichneVorschlaege(); this._aktualisieren();
  }

  _ausschluss(name) {
    if (!this._regel.ausschluesse.includes(name)) this._regel.ausschluesse.push(name);
    this._zeichneChips(); this._aktualisieren();
  }

  // ------------------------------------------------------------------ Speichern, Laden, Löschen
  _meldung(text, fehler) {
    this._hinweis = text;
    const h = this.shadowRoot.getElementById("hinweis");
    h.textContent = text || "";
    h.className = "hinweis" + (fehler ? " fehler" : "");
  }

  async _ladenName(name) {
    this._loeschenBereit = false; this._frage = null; this._zeichneFrage();
    if (!name) { this._geladen = ""; this._regel = this._neueRegel(); this._von = ""; this._bis = ""; this._setzeFelder(); this._meldung(""); this._aktualisieren(); return; }
    try {
      const s = (await this._dienst("laden", { name })).statistik;
      this._geladen = s.name;
      this._regel = { ...this._neueRegel(), ...s.regel };
      if (!(s.regel.konten || []).length) this._regel.konten = this._standardKonten();
      this._von = s.von || ""; this._bis = s.bis || "";
      this._setzeFelder();
      this._meldung(`„${s.name}“ geladen, aktuelle Werte berechnet.`);
      this._aktualisieren();
    } catch (e) { this._meldung(e.message, true); }
  }

  async _speichern(ueberschreiben) {
    const name = this.shadowRoot.getElementById("name").value.trim();
    if (!name) { this._meldung("Bitte einen Namen eingeben.", true); return; }
    if (!this._regel.gegenparteien.length && !this._regel.stichwoerter.length) { this._meldung("Nichts zu speichern: keine Auswahl.", true); return; }
    try {
      const res = await this._dienst("speichern", { name, regel: this._regel, von: this._von || "", bis: this._bis || "", ueberschreiben });
      if (res.existiert && !res.gespeichert) { this._frage = { art: "ueberschreiben", name }; this._zeichneFrage(); return; }
      this._frage = null; this._zeichneFrage();
      this._geladen = name;
      this._meldung(`„${name}“ gespeichert.`);
      await this._namenLaden();
    } catch (e) { this._meldung(e.message, true); }
  }

  async _umbenennen() {
    const neu = this.shadowRoot.getElementById("name").value.trim();
    if (!this._geladen) { this._meldung("Erst eine gespeicherte Statistik laden.", true); return; }
    if (!neu) { this._meldung("Bitte den neuen Namen eingeben.", true); return; }
    try {
      const res = await this._dienst("umbenennen", { alt: this._geladen, neu });
      if (res.existiert && !res.umbenannt) { this._meldung(`„${neu}“ gibt es schon. Anderen Namen wählen.`, true); return; }
      this._geladen = neu;
      this._meldung(`Umbenannt in „${neu}“.`);
      await this._namenLaden();
    } catch (e) { this._meldung(e.message, true); }
  }

  async _loeschen() {
    if (!this._geladen) { this._meldung("Erst eine gespeicherte Statistik laden.", true); return; }
    const b = this.shadowRoot.getElementById("loeschen");
    if (!this._loeschenBereit) {
      this._loeschenBereit = true; b.textContent = "Wirklich löschen?";
      setTimeout(() => { this._loeschenBereit = false; b.textContent = "Löschen"; }, 4000);
      return;
    }
    this._loeschenBereit = false; b.textContent = "Löschen";
    const name = this._geladen;
    try {
      await this._dienst("loeschen", { name });
      this._geladen = ""; this._regel = this._neueRegel(); this._von = ""; this._bis = ""; this._setzeFelder();
      this._meldung(`„${name}“ gelöscht.`);
      await this._namenLaden();
      this._aktualisieren();
    } catch (e) { this._meldung(e.message, true); }
  }

  _frageAntwort(ja) {
    const f = this._frage;
    this._frage = null; this._zeichneFrage();
    if (ja && f && f.art === "ueberschreiben") this._speichern(true);
  }

  // ------------------------------------------------------------------ Zeichnen
  _zeichneAlles() {
    this._zeichneListe(); this._zeichneChips(); this._zeichneVorschlaege(); this._zeichneFrage(); this._zeichneTreffer(); this._zeichneErgebnis(); this._zeichneUmsaetze();
  }

  _setzeFelder() {
    const r = this.shadowRoot;
    r.getElementById("name").value = this._geladen;
    r.getElementById("von").value = this._von;
    r.getElementById("bis").value = this._bis;
    r.getElementById("zweck").checked = !!this._regel.verwendungszweck;
    r.getElementById("planung").checked = !!this._regel.planung;
    this._zeichneListe(); this._zeichneKonten(); this._zeichneChips(); this._vorschlagLaden(r.getElementById("suche").value.trim());
  }

  _zeichneListe() {
    const sel = this.shadowRoot.getElementById("liste");
    sel.innerHTML = `<option value="">– neue Statistik –</option>` +
      this._namen.map((n) => `<option value="${ESC(n)}"${n === this._geladen ? " selected" : ""}>${ESC(n)}</option>`).join("");
  }

  _zeichneKonten() {
    const an = new Set(this._regel.konten);
    this.shadowRoot.getElementById("konten").innerHTML = this._konten.map((k) =>
      `<label class="chip"><input type="checkbox" data-konto="${ESC(k.id)}"${an.has(k.id) ? " checked" : ""}> ${ESC(k.name)}</label>`).join("");
  }

  _zeichneVorschlaege() {
    const gewaehlt = this._regel.gegenparteien.map((g) => g.toLowerCase());
    const liste = this._vorschlaege.filter((v) => !gewaehlt.includes(v.name.toLowerCase()));
    this.shadowRoot.getElementById("vorschlaege").innerHTML = liste.map((v) =>
      `<button data-aktion="waehle" data-wert="${ESC(v.name)}"><span>${ESC(v.name)}</span><span class="klein">${v.anzahl}×</span></button>`).join("");
  }

  _zeichneChips() {
    const chip = (text, aktion, wert, extra) =>
      `<span class="chip ${extra || ""}">${ESC(text)}<button data-aktion="${aktion}" data-wert="${ESC(wert)}" aria-label="Entfernen">×</button></span>`;
    const r = this.shadowRoot;
    r.getElementById("gewaehlt").innerHTML = this._regel.gegenparteien.map((g) => chip(g, "entferne", g)).join("");
    r.getElementById("stichwoerter").innerHTML = this._regel.stichwoerter.map((s) => chip(`enthält „${s}“`, "entferneWort", s)).join("");
    r.getElementById("aussortiert").innerHTML = this._regel.ausschluesse.length
      ? `<span class="klein" style="width:100%">Aussortiert (zum Zurückholen tippen):</span>` +
        this._regel.ausschluesse.map((a) => chip(a, "wieder", a, "aus")).join("") : "";
  }

  _zeichneFrage() {
    const f = this._frage;
    this.shadowRoot.getElementById("frage").innerHTML = f
      ? `<div class="hinweis">„${ESC(f.name)}“ gibt es schon. Überschreiben? <button class="haupt" data-aktion="ja">Ja</button> <button data-aktion="nein">Nein</button></div>` : "";
  }

  _zeichneTreffer() {
    const t = this._treffer;
    const el = this.shadowRoot.getElementById("treffer");
    if (!this._regel.gegenparteien.length && !this._regel.stichwoerter.length) {
      el.innerHTML = `<div class="klein">Wähle Gegenparteien oder gib ein Stichwort ein.</div>`; return;
    }
    if (!t.length) { el.innerHTML = `<div class="klein">Keine Treffer.</div>`; return; }
    el.innerHTML = `<table><thead><tr><th></th><th>Gegenpartei</th><th class="rechts">Anzahl</th><th class="rechts">Summe</th></tr></thead><tbody>` +
      t.map((x) => `<tr><td><input type="checkbox" checked data-treffer="${ESC(x.name)}" aria-label="${ESC(x.name)} einbeziehen"></td>` +
        `<td class="name">${ESC(x.name)}</td><td class="rechts">${x.anzahl}</td><td class="rechts">${eur(-x.summe)}</td></tr>`).join("") +
      `</tbody></table><div class="klein" style="margin-top:4px">Haken entfernen = Gegenpartei aussortieren. Beträge: Ausgaben positiv.</div>`;
  }

  _zeichneUmsaetze() {
    const el = this.shadowRoot.getElementById("umsaetze");
    const u = this._umsaetze;
    const plan = (u && u.plan) || [];
    if (!u || ((!u.zeilen || !u.zeilen.length) && !plan.length)) { el.innerHTML = ""; return; }
    // Standard: auf breiter Karte (Desktop) ausgeklappt, schmal (Handy) eingeklappt; Wahl des Nutzers bleibt erhalten.
    const offen = this._listeOffen !== undefined ? this._listeOffen : this.getBoundingClientRect().width >= 700;
    const zeilen = u.zeilen.map((z) => `<div class="u"><div>${de(z.datum)}</div><div class="betrag">${eur(z.betrag)}</div>` +
      `<div class="text"><b>${ESC(z.gegenpartei)}</b>` +
      (z.bestellnr ? ` <a class="bestell" href="${BESTELLLINK(z.bestellnr)}" target="_blank" rel="noopener noreferrer" title="Bestellung ${ESC(z.bestellnr)} bei Amazon öffnen">🛒</a>` : "") +
      (z.verwendungszweck ? `<br><span class="klein">${ESC(z.verwendungszweck)}</span>` : "") +
      (z.notiz ? `<br><span class="notiz">📝 ${ESC(z.notiz)}</span>` : "") +
      `<br><span class="klein">${ESC(z.konto)}</span></div></div>`).join("");
    const planZeilen = plan.map((z) => `<div class="u plan"><div>${de(z.datum)}</div><div class="betrag">${eur(z.betrag)}</div>` +
      `<div class="text"><b>${ESC(z.gegenpartei)}</b><br><span class="marke${z.alt ? " alt" : ""}">${z.status}${z.alt ? " · evtl. veraltet" : ""}</span>` +
      ` <span class="klein">${ESC(z.konto)}</span></div></div>`).join("");
    const mehr = u.anzahl > u.angezeigt ? `<div class="klein">Es werden die neuesten ${u.angezeigt} von ${u.anzahl} Umsätzen angezeigt.</div>` : "";
    el.innerHTML = `<details class="ums"${offen ? " open" : ""}><summary>Einzelumsätze (${u.anzahl}${plan.length ? ` + ${plan.length} vorgemerkt/geplant` : ""})</summary>${planZeilen}${zeilen}${mehr}</details>`;
    el.querySelector("details").addEventListener("toggle", (ev) => { this._listeOffen = ev.target.open; });
  }

  _zeichneErgebnis() {
    const el = this.shadowRoot.getElementById("ergebnis");
    const e = this._ergebnis;
    if (!e) { el.innerHTML = `<div class="klein">Noch keine Auswahl.</div>`; return; }
    if (e.fehler) { el.innerHTML = `<div class="fehler">Berechnung nicht möglich: ${ESC(e.fehler)}</div>`; return; }
    const z = e.zeitraum, j = e.jahr_laufend, m = e.rollierend_12m;
    const art = e.art === "einnahmen" ? "Einnahmen (netto)" : "Ausgaben (netto)";
    const badge = e.hinweis ? `<span class="badge">${ESC(e.hinweis)}</span>` : "";
    const zeile = (l, v) => `<tr><td>${ESC(l)}</td><td class="rechts">${v}</td></tr>`;
    const l = e.daten_luecke || {};
    const luecke = (k) => (l[k] && e.daten_ab)
      ? `<div class="klein luecke">Daten erst ab ${de(e.daten_ab)} – der Durchschnitt teilt durch den vollen Zeitraum und ist daher zu niedrig.</div>` : "";
    const block = (titel, f, k) => `<div><div class="klein">${ESC(titel)}<br>${de(f.von)} – ${de(f.bis)}</div>
      <div class="gross">${eur(f.summe)}</div><table>${zeile("Ø pro Woche", eur(f.avg_woche))}${zeile("Ø pro Monat", eur(f.avg_monat))}</table>${luecke(k)}</div>`;
    el.innerHTML = `${e.meldung ? `<div class="hinweis fehler">${ESC(e.meldung)}</div>` : ""}
      <div class="klein">${ESC(art)} ${badge}<br>${de(z.von)} – ${de(z.bis)}<br>Konten: ${ESC((e.konten || []).join(", "))}</div>
      <div class="gross">${eur(z.summe)}</div>
      <table>${zeile("Buchungen", z.anzahl)}${zeile("Ø pro Woche", eur(z.avg_woche))}${zeile("Ø pro Monat", eur(z.avg_monat))}
        ${zeile("Ø pro Quartal", eur(z.avg_quartal))}${zeile("Ø pro Jahr", eur(z.avg_jahr))}</table>${luecke("zeitraum")}
      <div class="zwei">${block("Laufendes Jahr", j, "jahr_laufend")}${block("Letzte 12 Monate (rollierend)", m, "rollierend_12m")}</div>${this._ausblickHtml(e.ausblick, zeile)}`;
  }

  _ausblickHtml(a, zeile) {
    if (!a) return "";
    const v = a.vorgemerkt, g = a.geplant, j = a.jahr;
    const alt = v.alt ? `<div class="klein luecke">${v.alt} Vormerkung${v.alt > 1 ? "en" : ""} älter als 7 Tage – evtl. veraltet, bitte in „Geplant & vorgemerkt“ prüfen.</div>` : "";
    return `<div class="ausblick"><div class="titel">Ausblick (nicht in Summe und Ø oben)</div>
      <table>${zeile(`Vorgemerkt, noch nicht gebucht (${v.anzahl})`, eur(v.summe))}
        ${zeile(`Geplant ${de(g.von)} – ${de(g.bis)} (${g.anzahl})`, eur(g.summe))}</table>${alt}
      <div class="klein" style="margin-top:8px">Laufendes Jahr hochgerechnet bis ${de(j.bis)}</div>
      <div class="gross">${eur(j.summe)}</div>
      <div class="klein">Ist ${eur(j.ist)} + vorgemerkt/geplant ${eur(j.plan)}</div></div>`;
  }
}

if (!customElements.get("finanzen-statistik-card")) customElements.define("finanzen-statistik-card", FinanzenStatistikCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "finanzen-statistik-card", name: "Finanzen Statistik", description: "Umsätze nach Gegenparteien auswerten: Durchschnitte, Zeitraum, gespeicherte Statistiken" });
