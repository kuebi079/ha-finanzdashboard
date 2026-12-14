/* Finanzen-Tabellenkarte: editierbare Tabellen aus Sensor-Attributen.
 *
 * Konfiguration:
 *   type: custom:finanzen-grid-card
 *   entity: sensor.finanzen_wochen
 *   pages: seiten            # Attribut mit der Liste der Seiten
 *   start: aktuell           # optional: Attribut mit dem Index der Startseite
 *   nav: arrows | tabs       # Blättern per Pfeilen oder Reitern
 *   columns: [...]           # Spalten, falls die Seite keine eigenen "spalten" mitbringt
 *   info: Text            # optionale Erklärung, eingeklappt über der Tabelle
 *   service: pyscript.xyz    # Dienst für Änderungen, falls die Seite keinen "dienst" mitbringt
 *
 * Seite:  {titel, tab?, hinweis?, spalten?, dienst?, zeilen: [...], summe?: {...}}
 * Spalte: {k, t, fmt: text|eur|eur0|eurk|num|pct, edit?: bool, color?: "diff", extra?: {..}, w?: "8em", dienst?: "domain.service"}
 * Seite: grp? (Gruppe, z. B. Jahr) wird als zusätzliche Reiterzeile angeboten
 * Spalte mit select:true zeigt eine Auswahl (Optionen der Seite: optionen [{v,t,w?}]; w:1 = erst nach „Weitere anzeigen …“; sonst die der ersten Seite); Dienst bekommt {..._key, kategorie}
 *          txt:true kürzt lange Texte mit …; Karte: filter:true (Suchfeld), toggle:{key,label} (Haken, wird als Dienstparameter mitgeschickt)
 * Zeile:  {<k>: Wert, _key: {..}, _cls?: "summe"|"muted"|"zw", _e?: {<k>: false}, _f?: {<k>: true},
 *          _q?: {<k>: "manuell"|"erledigt"|"offen"} (Zellfarbe), _t?: {<k>: Tooltip}, _c?: "diff" (Vorzeichenfarbe)}
 *         Geldbeträge (eur, eur0, eurk) und Prozent (pct) werden immer mit zwei Nachkommastellen angezeigt;
 *         num (Anzahlen, z. B. Raten) bleibt ohne erzwungene Nachkommastellen.
 * Änderung: Dienst bekommt {..._key, ...spalte.extra, betrag: <Eingabe>}
 */
const ZWEI = { minimumFractionDigits: 2, maximumFractionDigits: 2 };
const FMT = {
  eur: new Intl.NumberFormat("de-DE", ZWEI),
  eur0: new Intl.NumberFormat("de-DE", ZWEI),   // früher ohne Nachkommastellen; jetzt einheitlich mit zwei
  eurk: new Intl.NumberFormat("de-DE", ZWEI),   // früher 0 bis 2 Nachkommastellen; jetzt einheitlich mit zwei
  num: new Intl.NumberFormat("de-DE", { maximumFractionDigits: 2 }),
};

function fmt(v, f) {
  if (v === null || v === undefined || v === "") return "";
  if (typeof v === "number" && Math.abs(v) < 0.005) v = 0;
  if (f === "text" || typeof v === "string") return String(v);
  if (f === "pct") return FMT.eur.format(v) + " %";
  return (FMT[f] || FMT.eur).format(v);
}

function esc(s) {
  return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
}

class FinanzenGridCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._seite = null;
    this._json = "";
    this._grp = null;
  }

  setConfig(config) {
    if (!config.entity) throw new Error("entity fehlt");
    this._config = { pages: "seiten", nav: "arrows", ...config };
    this._json = "";
  }

  getCardSize() {
    return 8;
  }

  set hass(hass) {
    this._hass = hass;
    const st = hass.states[this._config.entity];
    if (!st) {
      this._zeige(`<div class="leer">Sensor ${esc(this._config.entity)} nicht gefunden.</div>`);
      return;
    }
    const seiten = st.attributes[this._config.pages];
    const json = JSON.stringify(seiten);
    if (json === this._json) return;
    if (this.shadowRoot.activeElement && this.shadowRoot.activeElement.tagName === "INPUT" &&
        this.shadowRoot.activeElement.dataset.dirty) return; // laufende Eingabe nicht überschreiben
    this._json = json;
    this._seiten = seiten || [];
    if (this._seite === null || this._seite >= this._seiten.length) {
      const s = this._config.start ? st.attributes[this._config.start] : 0;
      this._seite = Number.isInteger(s) ? s : 0;
    }
    this._render();
  }

  _zeige(html) {
    this.shadowRoot.innerHTML = `${this._css()}<ha-card>${html}</ha-card>`;
  }

  _css() {
    return `<style>
      :host { display:block }
      ha-card { padding:10px 10px 12px; overflow:hidden; container-type:inline-size }
      .kopf { display:flex; align-items:center; gap:8px; margin-bottom:8px; flex-wrap:wrap }
      .kopf .titel { flex:1; font-size:1.05em; font-weight:600; min-width:10em }
      button.nav { border:1px solid var(--divider-color); background:var(--card-background-color);
        color:var(--primary-text-color); border-radius:8px; padding:4px 12px; cursor:pointer; font-size:1em }
      button.nav:disabled { opacity:.35; cursor:default }
      .tabs { display:flex; gap:6px; flex-wrap:wrap; margin-bottom:8px }
      .tabs button { border:1px solid var(--divider-color); background:var(--card-background-color);
        color:var(--primary-text-color); border-radius:16px; padding:3px 12px; cursor:pointer; font-size:.9em }
      .tabs button.aktiv { background:var(--primary-color); color:var(--text-primary-color,#fff);
        border-color:var(--primary-color) }
      .wrap { overflow:auto; max-height:80vh }
      .wrap.fix { overflow-x:hidden }
      table { border-collapse:separate; border-spacing:0; width:100%; font-size:.9em }
      table.fix { table-layout:fixed; font-size:.9em }
      @container (min-width:1000px) { table.fix { font-size:.96em } }
      @container (min-width:561px) { table.fix input { width:7em } }
      @container (max-width:900px) { table.fix { font-size:.7em } table.fix td, table.fix th { padding-left:1px !important; padding-right:1px !important } }
      @container (max-width:700px) { table.fix { font-size:.6em } table.fix th:first-child, table.fix td:first-child { width:12% } }
      @container (max-width:560px) {
        ha-card { padding:6px 4px 10px }
        .wrap { max-height:75vh; -webkit-overflow-scrolling:touch }
        .wrap.fix { overflow-x:auto }
        table, table.fix { table-layout:auto; font-size:.9em; width:max-content; min-width:100% }
        th, td { white-space:nowrap; padding:6px 5px }
        td, th { max-width:none !important }
        table.fix th, table.fix td { padding:5px 5px !important; white-space:nowrap }
        table.fix th:first-child, table.fix td:first-child { width:8em; min-width:8em; max-width:8em; white-space:normal;
          box-shadow:2px 0 3px -2px var(--divider-color) }
        table.fix td.txt { text-overflow:clip; white-space:normal; min-width:9em }
        table.fix input { width:4.6em; min-width:0; height:2.2em; min-height:2.4em; font-size:inherit; border:1px solid var(--divider-color); border-radius:6px; padding:0 4px; letter-spacing:0; background:var(--secondary-background-color) }
        input, select { font-size:16px; min-height:2.3em }
        button.nav { padding:8px 16px }
        .tabs { flex-wrap:nowrap; overflow-x:auto; padding-bottom:4px; -webkit-overflow-scrolling:touch }
        .tabs button { white-space:nowrap; padding:8px 14px; flex:0 0 auto }
        .aktionen button, td button.kopie { padding:8px 12px; font-size:.95em }
        td button.kopie { padding:6px 10px }
        .werkzeug input.filter { min-width:8em }
      }
      th { position:sticky; top:0; z-index:2; background:var(--card-background-color); text-align:right;
        padding:4px 8px; border-bottom:2px solid var(--divider-color); white-space:nowrap }
      table.fix th { padding:4px 4px; overflow:hidden }
      td { padding:2px 8px; text-align:right; white-space:nowrap; border-bottom:1px solid var(--divider-color) }
      table.fix td { padding:2px 4px; overflow:hidden }
      th:first-child, td:first-child { text-align:left; position:sticky; left:0; z-index:1;
        background:var(--card-background-color) }
      table.fix th:first-child, table.fix td:first-child { width:11%; white-space:normal; overflow-wrap:anywhere; line-height:1.15 }
      th:first-child { z-index:3 }
      tr.summe td { font-weight:700; border-top:2px solid var(--divider-color) }
      tr.zw td { font-weight:600; background:var(--secondary-background-color) }
      tr.muted td { opacity:.65 }
      td.frozen { opacity:.55; font-style:italic }
      td.pos { color:var(--success-color,#2e7d32) } td.neg { color:var(--error-color,#c62828) }
      input { width:100%; min-width:4.5em; text-align:right; font:inherit; color:var(--primary-text-color);
        background:var(--secondary-background-color); border:1px solid var(--divider-color);
        border-radius:6px; padding:2px 6px; box-sizing:border-box }
      table.fix input { min-width:0; padding:0; letter-spacing:-.02em; height:1.7em; background:transparent; border:none;
        border-bottom:1px dashed var(--divider-color); border-radius:0 }
      input:focus { outline:2px solid var(--primary-color); background:var(--card-background-color) }
      input.fehler { border-color:var(--error-color,#c62828) }
      input.speichert { opacity:.5 }
      td.manuell input { border-color:var(--primary-color) }
      table.fix td.manuell input { border-bottom:2px solid var(--primary-color) }
      td.erledigt { background:color-mix(in srgb, var(--success-color,#2e7d32) 20%, transparent) }
      td.erledigt input { border-color:var(--success-color,#2e7d32); background:transparent }
      td.offen { background:color-mix(in srgb, var(--warning-color,#f9a825) 22%, transparent) }
      td.offen input { border-color:var(--warning-color,#f9a825); background:transparent }
      .werkzeug { display:flex; gap:12px; align-items:center; flex-wrap:wrap; margin:0 0 8px }
      .werkzeug input.filter { flex:1; min-width:12em; width:auto }
      .werkzeug label { display:flex; gap:6px; align-items:center; font-size:.9em }
      .werkzeug input[type=checkbox] { width:auto; min-width:0 }
      select { width:100%; font:inherit; color:var(--primary-text-color); background:var(--secondary-background-color);
        border:1px solid var(--divider-color); border-radius:6px; padding:2px 2px; box-sizing:border-box }
      table.fix td.txt { text-overflow:ellipsis }
      td.txt, th.txt { text-align:left }
      td.zwei2 .z1, td.zwei2 .z2 { display:block; overflow:hidden; text-overflow:ellipsis; white-space:nowrap }
      td.zwei2 .z1 { font-weight:500 } td.zwei2 .z2 { opacity:.7; font-size:.92em }
      @container (max-width:560px) { td.zwei2 .z1, td.zwei2 .z2 { max-width:15em } }
      .werkzeug input.filter { text-align:left }
      .hinweis { font-size:.82em; opacity:.75; margin:6px 0 0 }
      details.info { font-size:.85em; margin:0 0 8px; opacity:.9 } details.info summary { cursor:pointer; font-weight:600 }
      details.info p { margin:4px 0 0 }
      .aktionen { display:flex; gap:6px; flex-wrap:wrap; margin:8px 0 0 }
      .aktionen button, td button.kopie { border:1px solid var(--divider-color); background:var(--card-background-color);
        color:var(--primary-text-color); border-radius:8px; padding:3px 10px; cursor:pointer; font-size:.85em }
      td button.kopie { padding:1px 4px; font-size:.95em; white-space:nowrap }
      button.sicher { background:var(--warning-color,#f9a825) !important; color:#000 !important }
      .leer { padding:16px; opacity:.7 }
      .meldung { font-size:.85em; color:var(--error-color,#c62828); margin-top:6px }
    </style>`;
  }

  _spalten(seite) {
    return seite.spalten || this._config.columns || [];
  }

  _render() {
    const seiten = this._seiten;
    if (!seiten.length) {
      this._zeige('<div class="leer">Keine Daten.</div>');
      return;
    }
    const s = seiten[this._seite];
    const alle = this._spalten(s);
    const aktCol = alle.find((c) => c.aktion);
    const cols = alle.filter((c) => !c.aktion);
    let kopf;
    const gruppen = [...new Set(seiten.map((p) => p.grp).filter((g) => g !== undefined))];
    const gruppenKopf = gruppen.length > 1
      ? `<div class="tabs">${gruppen.map((g) => `<button data-grp="${esc(g)}" class="${g === s.grp ? "aktiv" : ""}">${esc(g)}</button>`).join("")}</div>`
      : "";
    if (this._config.nav === "tabs") {
      const sichtbar = seiten.map((p, i) => [p, i]).filter(([p]) => p.grp === s.grp);
      kopf = `${gruppenKopf}<div class="tabs">${sichtbar.map(([p, i]) =>
        `<button data-seite="${i}" class="${i === this._seite ? "aktiv" : ""}">${esc(p.tab || p.titel)}</button>`).join("")}</div>
        <div class="kopf"><div class="titel">${esc(s.titel || "")}</div></div>`;
    } else {
      kopf = `<div class="kopf"><button class="nav" data-schritt="-1" ${this._seite <= 0 ? "disabled" : ""}>‹</button>
        <div class="titel">${esc(s.titel || "")}${s.aktuell ? " · aktuelle Woche" : ""}</div>
        <button class="nav" data-schritt="1" ${this._seite >= seiten.length - 1 ? "disabled" : ""}>›</button></div>`;
    }
    const fix = cols.some((c) => c.w === "name");
    const th = cols.map((c) => `<th${c.txt ? ' class="txt"' : ""} ${c.w && c.w !== "name" ? `style="width:${c.w}"` : ""}>${esc(c.t)}</th>`).join("");
    const zeile = (z, cls) => `<tr class="${cls || z._cls || ""}" data-t="${esc(cols.map((c) => (typeof z[c.k] === "string" ? z[c.k] : "")).join(" ").toLowerCase())}">${cols.map((c, ci) => {
      const v = z[c.k];
      if (c.select) {
        const opts = s.optionen || (this._seiten[0] && this._seiten[0].optionen) || [];  // Seiten ohne eigene Optionen nutzen die der ersten
        // Optionen mit w:1 („Weitere“) erscheinen erst nach „Weitere anzeigen …“ (oder wenn sie die aktuelle Wahl sind)
        const mehr = !!this._weitere, hatWeitere = opts.some((o) => o.w);
        const sicht = opts.filter((o) => !o.w || mehr || o.v === v);
        return `<td class="sel"><select data-r="${z._i}" data-c="${ci}"><option value="">– wählen –</option>${sicht.map((o) =>
          `<option value="${esc(o.v)}"${o.v === v ? " selected" : ""}>${esc(o.t)}</option>`).join("")}${
          hatWeitere && !mehr ? '<option value="__weitere__">Weitere anzeigen …</option>' : ""}</select></td>`;
      }
      const bearbeitbar = c.edit && !(z._e && z._e[c.k] === false) && z._key && v !== undefined;
      const klassen = [];
      if (z._f && z._f[c.k]) klassen.push("frozen");
      if ((c.color === "diff" || z._c === "diff") && c.k !== "name" && typeof v === "number") klassen.push(v < 0 ? "neg" : v > 0 ? "pos" : "");
      if (z._q && z._q[c.k] && /^[a-z]+$/.test(z._q[c.k])) klassen.push(z._q[c.k]);
      const tip = z._t && z._t[c.k] ? ` title="${esc(z._t[c.k])}"` : (c.txt && v ? ` title="${esc(v)}"` : "");
      if (c.txt) klassen.push("txt");
      if (bearbeitbar) {
        return `<td class="${klassen.join(" ")}"${tip}><input data-r="${z._i}" data-c="${ci}" inputmode="decimal"
          value="${v === 0 ? "" : esc(fmt(v, c.fmt))}" placeholder="–"></td>`;
      }
      const kb = ci === 0 && aktCol && z.kopie
        ? ` <button class="kopie" data-kr="${z._i}" title="Werte dieser Zeile ins Folgejahr kopieren">${esc(aktCol.aktion.label)}</button>` : "";
      if (c.zwei && typeof v === "string") {   // zwei: true = Zeile 1 bis zum Zeilenumbruch, Zeile 2 danach
        const [z1, ...rest] = v.split("\n");
        const z2 = rest.join(" ");
        return `<td class="${klassen.join(" ")} zwei2" title="${esc([z1, z2].filter(Boolean).join(" – "))}"><span class="z1">${esc(z1)}</span>${z2 ? `<span class="z2">${esc(z2)}</span>` : ""}</td>`;
      }
      return `<td class="${klassen.join(" ")}"${tip}>${esc(fmt(v, c.fmt))}${kb}</td>`;
    }).join("")}</tr>`;
    s.zeilen.forEach((z, i) => { z._i = i; });
    const rows = s.zeilen.map((z) => zeile(z)).join("") + (s.summe ? zeile({ ...s.summe, [cols[0].k]: s.summe[cols[0].k] || "Summe" }, "summe") : "");
    const aktionen = (s.aktionen || []).length
      ? `<div class="aktionen">${s.aktionen.map((a, i) => `<button data-akt="${i}" title="${esc(a.tip || "")}">${esc(a.label)}</button>`).join("")}</div>` : "";
    const info = this._config.info
      ? `<details class="info"><summary>So funktioniert's</summary><p>${esc(this._config.info)}</p></details>` : "";
    const werkzeug = (this._config.filter || this._config.toggle)
      ? `<div class="werkzeug">${this._config.filter ? `<input class="filter" type="search" placeholder="Filter: Name, Verwendungszweck …" value="${esc(this._filter || "")}">` : ""}${
        this._config.toggle ? `<label><input type="checkbox" class="tog" ${this._tog ? "checked" : ""}> ${esc(this._config.toggle.label)}</label>` : ""}</div>` : "";
    this._zeige(`${info}${kopf}${werkzeug}<div class="wrap${fix ? " fix" : ""}"><table${fix ? ' class="fix"' : ""}><thead><tr>${th}</tr></thead><tbody>${rows}</tbody></table></div>
      ${aktionen}${s.hinweis ? `<p class="hinweis">${esc(s.hinweis)}</p>` : ""}<div class="meldung" id="meldung"></div>`);
    const r = this.shadowRoot;
    r.querySelectorAll("[data-schritt]").forEach((b) => b.addEventListener("click", () => {
      this._seite = Math.max(0, Math.min(seiten.length - 1, this._seite + Number(b.dataset.schritt)));
      this._render();
    }));
    r.querySelectorAll("[data-grp]").forEach((b) => b.addEventListener("click", () => {
      const ziel = seiten.findIndex((p) => p.grp === b.dataset.grp && p.tab === s.tab);
      const erste = seiten.findIndex((p) => p.grp === b.dataset.grp);
      this._seite = ziel >= 0 ? ziel : erste;
      this._render();
    }));
    r.querySelectorAll("[data-seite]").forEach((b) => b.addEventListener("click", () => {
      this._seite = Number(b.dataset.seite);
      this._render();
    }));
    const bestaetigen = (b, text, fn) => {
      b.addEventListener("click", () => {
        if (!b.classList.contains("sicher")) {
          const alt = b.textContent; b.dataset.alt = alt; b.textContent = text; b.classList.add("sicher");
          setTimeout(() => { if (b.isConnected && b.classList.contains("sicher")) { b.textContent = alt; b.classList.remove("sicher"); } }, 4000);
          return;
        }
        b.classList.remove("sicher"); b.textContent = b.dataset.alt; fn();
      });
    };
    r.querySelectorAll("[data-akt]").forEach((b) => {
      const a = s.aktionen[Number(b.dataset.akt)];
      bestaetigen(b, "Wirklich? Nochmal tippen", () => this._aufruf(a.dienst, a.daten));
    });
    r.querySelectorAll("[data-kr]").forEach((b) => {
      const z = s.zeilen[Number(b.dataset.kr)], c = aktCol.aktion;
      bestaetigen(b, "OK?", () => this._aufruf(c.dienst, { ...z._key, ...(c.extra || {}) }));
    });
    const fl = r.querySelector(".filter");
    const wende = () => {
      const q = (this._filter || "").toLowerCase().trim();
      r.querySelectorAll("tbody tr[data-t]").forEach((tr) => { tr.style.display = !q || tr.dataset.t.includes(q) ? "" : "none"; });
    };
    if (fl) {
      fl.addEventListener("input", () => { this._filter = fl.value; fl.dataset.dirty = "1"; wende(); });
      fl.addEventListener("blur", () => { delete fl.dataset.dirty; });
      wende();
    }
    const tg = r.querySelector(".tog");
    if (tg) tg.addEventListener("change", () => { this._tog = tg.checked; });
    r.querySelectorAll(".wrap select").forEach((sel) => sel.addEventListener("change", () => this._waehlen(sel, s, cols)));
    r.querySelectorAll(".wrap input").forEach((inp) => {
      inp.addEventListener("input", () => { inp.dataset.dirty = "1"; });
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") inp.blur(); });
      inp.addEventListener("change", () => this._speichern(inp, s, cols));
    });
  }

  async _aufruf(dienst, daten) {
    const [d, n] = dienst.split(".");
    const m = this.shadowRoot.getElementById("meldung");
    try {
      await this._hass.callService(d, n, daten);
      m.style.color = "var(--success-color,#2e7d32)"; m.textContent = "Kopiert.";
      setTimeout(() => { m.textContent = ""; m.style.color = ""; }, 3000);
    } catch (err) {
      m.textContent = (err && err.message) || "Kopieren fehlgeschlagen";
    }
    this._json = "";
  }

  async _waehlen(sel, seite, cols) {
    if (sel.value === "__weitere__") {   // nur die Liste erweitern, nichts speichern
      this._weitere = true;
      this._render();
      return;
    }
    const z = seite.zeilen[Number(sel.dataset.r)];
    const c = cols[Number(sel.dataset.c)];
    const dienst = (c.dienst || seite.dienst || this._config.service || "").split(".");
    if (dienst.length !== 2) return;
    const daten = { ...z._key, ...(c.extra || {}), [c.param || "kategorie"]: sel.value };
    if (this._config.toggle) daten[this._config.toggle.key] = !!this._tog;
    const m = this.shadowRoot.getElementById("meldung");
    sel.disabled = true;
    try {
      await this._hass.callService(dienst[0], dienst[1], daten);
      m.textContent = "";
    } catch (err) {
      sel.disabled = false;
      m.textContent = (err && err.message) || "Speichern fehlgeschlagen";
      return;
    }
    this._weitere = false;   // nach der Wahl wieder die kurze Liste
    this._json = "";
  }

  async _speichern(inp, seite, cols) {
    const z = seite.zeilen[Number(inp.dataset.r)];
    const c = cols[Number(inp.dataset.c)];
    const dienst = (c.dienst || seite.dienst || this._config.service || "").split(".");
    if (dienst.length !== 2) return;
    const roh = inp.value.trim();
    const text = roh.replace(/\./g, "").replace(",", ".").replace(/\s|€/g, "");
    if (roh !== "" && !isFinite(Number(text))) {
      inp.classList.add("fehler");
      this.shadowRoot.getElementById("meldung").textContent = `„${roh}“ ist keine Zahl.`;
      return;
    }
    inp.classList.remove("fehler");
    inp.classList.add("speichert");
    try {
      await this._hass.callService(dienst[0], dienst[1], { ...z._key, ...(c.extra || {}), betrag: roh === "" ? "" : text });
      this.shadowRoot.getElementById("meldung").textContent = "";
    } catch (err) {
      inp.classList.add("fehler");
      this.shadowRoot.getElementById("meldung").textContent = (err && err.message) || "Speichern fehlgeschlagen";
    }
    delete inp.dataset.dirty;
    inp.classList.remove("speichert");
    this._json = ""; // nächstes Sensor-Update neu zeichnen
  }
}

customElements.define("finanzen-grid-card", FinanzenGridCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "finanzen-grid-card", name: "Finanzen Tabelle", description: "Editierbare Finanz-Tabellen" });
