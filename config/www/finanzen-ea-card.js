/* finanzen-ea-card.js
 * E&A-Tabelle (Planwerte eines Jahres) als eigene Karte: zeichnet sensor.finanzen_ea_<Jahr> selbst.
 *   - Zeilen ohne Fach-Tabelle: Plan-Werte antippen = ändern (nur aktueller und künftige Monate)
 *   - Name einer freien Zeile antippen = Zeile ab einem Monat entfernen
 *   - "+ Zeile" legt eine neue Kategorie an (nicht in den Gruppen Umlagen und Umbuchungen)
 *   - Zeilen mit Fach-Tabelle sind gesperrt; der Name ist ein Link auf die Tabelle
 * Karte: type: custom:finanzen-ea-card, jahr: 2027 (optional tabellen_pfad: "/finanzen-dashboard/tabellen")
 * Dienste: pyscript.finanzen_ea_planwert, pyscript.finanzen_ea_loeschen, pyscript.finanzen_kategorie_zwischen
 */
(() => {
  const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
  const MONATE_LANG = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
    "Oktober", "November", "Dezember"];
  const GRUPPEN_WAHL = [["fixkosten", "Fixkosten"], ["rueckstellung", "Rückstellungen"],
    ["sparen", "Sparen & Anlegen"], ["kredit", "Kredite"], ["erstattung", "Erstattungen"],
    ["variabel", "Variable Ausgaben"], ["einnahme", "Einnahmen"]];
  const TAB_KEY = "finanzen_tab_handoff";
  const ZU_KEY = "finanzen_ea_zu_fin-ea-";

  /* ---------- reine Hilfsfunktionen (mit node getestet) ---------- */
  function eur2(v) {
    if (v === null || v === undefined || v === "" || Number.isNaN(Number(v))) return "–";
    const n = Math.round(Number(v) * 100) / 100;
    const [i, d] = Math.abs(n).toFixed(2).split(".");
    return (n < 0 ? "-" : "") + i.replace(/\B(?=(\d{3})+(?!\d))/g, ".") + "," + d;
  }

  function summe2(werte) {
    return eur2((werte || []).reduce((s, w) => s + (w === null || w === undefined ? 0 : Number(w)), 0));
  }

  /* Betrag aus deutscher Eingabe ("1.234,5", "-100", "700,456"); ungültig oder leer = null */
  function parseBetrag(text) {
    if (text === null || text === undefined) return null;
    let s = String(text).replace(/€/g, "").replace(/\s/g, "");
    if (!s) return null;
    if (s.includes(",")) s = s.replace(/\./g, "").replace(",", ".");
    else if (/^-?\d{1,3}(\.\d{3})+$/.test(s)) s = s.replace(/\./g, "");
    if (!/^-?\d+(\.\d+)?$/.test(s)) return null;
    return Math.round(parseFloat(s) * 100) / 100;
  }

  /* Monat ist editierbar, wenn er nicht vor dem aktuellen Monat liegt */
  function monatErlaubt(jahr, monat, heute) {
    return jahr * 12 + monat >= heute.getFullYear() * 12 + heute.getMonth() + 1;
  }

  const proWoche = (v) => (typeof v === "number" ? v / 4.33 : null);

  /* Zeilenmodell wie das Jinja-Makro ea_tabelle(jahr) */
  function baueModell(zeilen, k, ziele, jahr) {
    const rows = [];
    for (const z of zeilen || []) {
      if (["variabel", "umbuchung"].includes(z.gruppe)) continue;
      if (Number(jahr) === 2026 && z.summe_plan === 0) continue;
      rows.push({art: "pos", id: z.id, name: z.name, werte: z.plan, jahrWert: eur2(z.summe_plan),
        ziel: ziele && ziele[z.id] !== undefined ? `${jahr}|${ziele[z.id]}` : ""});
    }
    rows.push({art: "kenn", name: "Summe fixe Ausgaben", werte: k.fixkosten, jahrWert: summe2(k.fixkosten), fett: true});
    rows.push({art: "kenn", name: "Aus Gehalt frei verfügbar", werte: k.frei_verfuegbar,
      jahrWert: summe2(k.frei_verfuegbar), fett: true});
    if (k.spielraum) rows.push({art: "kenn", name: "Spielraum nach Fixkosten (inkl. persönliches Budget)", werte: k.spielraum,
      jahrWert: summe2(k.spielraum), fett: true});
    rows.push({art: "kenn", name: "Wochenbudget", werte: k.wochenbudget, jahrWert: "", kursiv: true});
    for (const z of zeilen || []) {
      if (z.gruppe === "variabel" && z.summe_plan) {
        rows.push({art: "var", id: z.id, name: `${z.name} (pro Woche)`, werte: z.plan.map(proWoche), monatlich: z.plan,
          jahrWert: "", kursiv: true, ziel: ziele && ziele[z.id] !== undefined ? `${jahr}|${ziele[z.id]}` : ""});
      }
    }
    rows.push({art: "kenn", name: "Variable Ausgaben pro Woche", werte: k.variabel_plan.map(proWoche), jahrWert: "",
      fett: true, kursiv: true});
    rows.push({art: "kenn", name: "Rest pro Woche", werte: k.rest.map(proWoche), jahrWert: "", fett: true, kursiv: true});
    rows.push({art: "kenn", name: "Variable Ausgaben gesamt (Monat)", werte: k.variabel_plan,
      jahrWert: summe2(k.variabel_plan)});
    rows.push({art: "kenn", name: "Rest nach variablen Ausgaben (Monat)", werte: k.rest, jahrWert: summe2(k.rest),
      fett: true});
    return rows;
  }

  const api = {eur2, summe2, parseBetrag, monatErlaubt, baueModell, MONATE, MONATE_LANG, GRUPPEN_WAHL};
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof customElements === "undefined") return;
  if (customElements.get("finanzen-ea-card")) return;

  const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));

  const STYLE = `
    :host { display:block; }
    details { padding: 0 8px 8px; }
    summary { cursor:pointer; font-weight:600; font-size:1.1em; padding:6px 0; }
    p.hinweis { margin:4px 0 8px; font-size:12px; color:var(--secondary-text-color); }
    .wrap { overflow:auto; max-height:80vh; max-width:100%; font-size:12px; -webkit-overflow-scrolling:touch; }
    table { width:max-content; min-width:100%; border-collapse:separate; border-spacing:0;
            border-top:1px solid var(--divider-color,#888); border-left:1px solid var(--divider-color,#888); }
    th, td { padding:2px 6px; white-space:nowrap; text-align:right;
             border-bottom:1px solid var(--divider-color,#888); border-right:1px solid var(--divider-color,#888); }
    th { position:sticky; top:0; z-index:2; background:var(--card-background-color,#fff);
         border-bottom:2px solid var(--divider-color,#888); }
    th.n, td.n { position:sticky; left:0; text-align:left; white-space:normal; min-width:7em; max-width:9.5em;
         overflow-wrap:anywhere; background:var(--card-background-color,#fff); border-right:1px solid var(--divider-color,#888); padding:2px 8px; }
    th.n { z-index:3; } td.n { z-index:1; }
    td.alt { color:var(--secondary-text-color); }
    td.edit { cursor:pointer; background:rgba(127,127,127,.08); }
    td.edit:active { background:var(--secondary-background-color,#eee); }
    td.n.frei { cursor:pointer; }
    a.lnk { color:var(--primary-color,#03a9f4); }
    button { font:inherit; }
    .neu { margin:0 0 8px; padding:4px 10px; border:1px solid var(--divider-color,#888); border-radius:6px;
           background:var(--secondary-background-color,#eee); color:var(--primary-text-color); cursor:pointer; }
    dialog { border:none; border-radius:12px; padding:16px; max-width:min(92vw,380px); width:100%;
             background:var(--card-background-color,#fff); color:var(--primary-text-color); font-size:14px; }
    dialog::backdrop { background:rgba(0,0,0,.5); }
    dialog h3 { margin:0 0 8px; font-size:16px; }
    dialog label { display:block; margin:8px 0 2px; }
    dialog input[type=text], dialog select { width:100%; box-sizing:border-box; padding:8px; font-size:16px;
             border:1px solid var(--divider-color,#888); border-radius:6px;
             background:var(--card-background-color,#fff); color:var(--primary-text-color); }
    dialog .opt label { display:flex; gap:8px; align-items:center; margin:6px 0; }
    dialog .info { font-size:12px; color:var(--secondary-text-color); margin:6px 0; }
    dialog .fehler { color:var(--error-color,#c00); font-size:13px; margin:8px 0; min-height:1em; }
    dialog .knoepfe { display:flex; gap:8px; justify-content:flex-end; margin-top:12px; }
    dialog .knoepfe button { padding:8px 14px; border-radius:6px; border:1px solid var(--divider-color,#888);
             background:var(--secondary-background-color,#eee); color:var(--primary-text-color); cursor:pointer; }
    dialog .knoepfe button.ok { background:var(--primary-color,#03a9f4); color:var(--text-primary-color,#fff); border-color:var(--primary-color,#03a9f4); }
    dialog .knoepfe button.gefahr { background:var(--error-color,#c00); color:#fff; border-color:var(--error-color,#c00); }
    dialog button:disabled { opacity:.5; }
  `;

  class FinanzenEaCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({mode: "open"});
      this._sig = "";
      this._offen = false;
      this._ausstehend = false;
      this.shadowRoot.addEventListener("click", (e) => this._klick(e));
    }

    setConfig(cfg) {
      if (!cfg || !cfg.jahr) throw new Error("finanzen-ea-card: 'jahr' fehlt");
      this._cfg = {tabellen_pfad: "/finanzen-dashboard/tabellen", ...cfg};
      this._jahr = Number(cfg.jahr);
      this._sig = "";
      if (this._hass) this._aktualisieren();
    }

    getCardSize() { return 12; }

    set hass(h) {
      this._hass = h;
      this._aktualisieren();
    }

    _daten() {
      const s = this._hass && this._hass.states[`sensor.finanzen_ea_${this._jahr}`];
      const z = this._hass && this._hass.states["sensor.finanzen_fach_ziele"];
      return {
        zeilen: s && s.attributes.zeilen, k: s && s.attributes.kennzahlen,
        ziele: (z && z.attributes.ziele) || {},
      };
    }

    _aktualisieren() {
      if (!this._cfg || !this._hass) return;
      const d = this._daten();
      const heute = new Date();
      const sig = JSON.stringify([d.zeilen, d.k, d.ziele, heute.getFullYear(), heute.getMonth()]);
      if (sig === this._sig) return;
      if (this._offen) { this._ausstehend = true; return; }
      this._sig = sig;
      this._zeichnen(d);
    }

    _zeichnen(d) {
      const wrapAlt = this.shadowRoot.querySelector(".wrap");
      const pos = wrapAlt ? {l: wrapAlt.scrollLeft, t: wrapAlt.scrollTop} : null;
      const heute = new Date();
      const jahr = this._jahr;
      let html = `<style>${STYLE}</style><ha-card>`;
      if (!d.zeilen || !d.k) {
        html += `<div style="padding:16px">Keine Daten für ${jahr} (sensor.finanzen_ea_${jahr}).</div></ha-card>`;
        this.shadowRoot.innerHTML = html;
        return;
      }
      this._zeilen = d.zeilen;
      const rows = baueModell(d.zeilen, d.k, d.ziele, jahr);
      let zu = false;
      try { zu = localStorage.getItem(ZU_KEY + jahr) === "1"; } catch (e) { /* ohne Speicher weiter */ }
      html += `<details id="fin-eacard-${jahr}" ${zu ? "" : "open"}><summary>Einnahmen &amp; Ausgaben ${jahr}</summary>`;
      html += `<p class="hinweis">Planwerte in €. Auf einen Wert in einer freien Zeile tippen, um ihn zu ändern; ` +
        `auf den Namen tippen, um die Zeile zu entfernen. Positionen mit Link kommen aus einer Tabelle (gesperrt).</p>`;
      if (jahr * 12 + 12 >= heute.getFullYear() * 12 + heute.getMonth() + 1) {
        html += `<button class="neu" data-neu="1">+ Zeile</button>`;
      }
      html += `<div class="wrap"><table data-fin-sticky="1"><tr><th class="n">Position</th>`;
      MONATE.forEach((m) => { html += `<th>${m}</th>`; });
      html += `<th>Jahr</th></tr>`;
      for (const r of rows) {
        const frei = (r.art === "pos" || r.art === "var") && !r.ziel;
        const auf = (r.fett ? "<b>" : "") + (r.kursiv ? "<i>" : "");
        const zuTag = (r.kursiv ? "</i>" : "") + (r.fett ? "</b>" : "");
        let name = esc(r.name);
        if (r.ziel) name = `<a class="lnk" href="${esc(this._cfg.tabellen_pfad)}" data-ziel="${esc(r.ziel)}" title="Zur Tabelle">${name}</a>`;
        html += `<tr><td class="n${frei ? " frei" : ""}"${frei ? ` data-zeile="${esc(r.id)}"` : ""}>${auf}${name}${zuTag}</td>`;
        r.werte.forEach((v, i) => {
          const m = i + 1;
          const edit = frei && monatErlaubt(jahr, m, heute);
          const alt = (r.art === "pos" || r.art === "var") && !monatErlaubt(jahr, m, heute);
          html += `<td class="${edit ? "edit" : ""}${alt ? " alt" : ""}"` +
            `${edit ? ` data-zeile="${esc(r.id)}" data-m="${m}"` : ""}>${auf}${eur2(v)}${zuTag}</td>`;
        });
        html += `<td><b>${r.kursiv ? "<i>" : ""}${esc(r.jahrWert)}${r.kursiv ? "</i>" : ""}</b></td></tr>`;
      }
      html += `</table></div></details></ha-card>`;
      this.shadowRoot.innerHTML = html;
      const root = this.shadowRoot;
      const det = root.querySelector("details");
      det.addEventListener("toggle", () => {
        try { localStorage.setItem(ZU_KEY + jahr, det.open ? "0" : "1"); } catch (e) { /* ohne Speicher weiter */ }
      });
      const wrap = root.querySelector(".wrap");
      if (pos && wrap) {
        const setzen = () => { wrap.scrollLeft = pos.l; wrap.scrollTop = pos.t; };
        setzen();
        requestAnimationFrame(() => { setzen(); requestAnimationFrame(setzen); });
      }
    }

    _klick(e) {
      const t = e.target;
      const a = t.closest && t.closest("a.lnk");
      if (a) { e.preventDefault(); this._zurTabelle(a.dataset.ziel); return; }
      if (t.closest && t.closest("[data-neu]")) { this._dialogNeu(); return; }
      const td = t.closest && t.closest("td[data-zeile]");
      if (!td) return;
      const zeile = this._zeilen.find((z) => z.id === td.dataset.zeile);
      if (!zeile) return;
      if (td.dataset.m) this._dialogAendern(zeile, Number(td.dataset.m));
      else this._dialogEntfernen(zeile);
    }

    _zurTabelle(ziel) {
      try { sessionStorage.setItem(TAB_KEY, `${ziel}|${Date.now()}`); } catch (e) { /* ohne Vorwahl weiter */ }
      history.pushState(null, "", this._cfg.tabellen_pfad);
      window.dispatchEvent(new CustomEvent("location-changed", {detail: {replace: false}}));
    }

    /* ---------- Dialoge ---------- */
    _dialog(inhalt, speichern, okText = "Speichern", okKlasse = "ok") {
      const dlg = document.createElement("dialog");
      dlg.innerHTML = `<form method="dialog">${inhalt}<div class="fehler"></div><div class="knoepfe">` +
        `<button type="button" data-abbruch>Abbrechen</button><button type="submit" class="${okKlasse}">${okText}</button></div></form>`;
      this.shadowRoot.appendChild(dlg);
      this._offen = true;
      let beendet = false;
      const zu = () => {
        if (beendet) return;
        beendet = true;
        this._offen = false;
        dlg.remove();
        if (this._ausstehend) { this._ausstehend = false; this._sig = ""; this._aktualisieren(); }
      };
      dlg.addEventListener("close", zu);
      dlg.querySelector("[data-abbruch]").addEventListener("click", () => { dlg.close(); zu(); });
      dlg.querySelector("form").addEventListener("submit", async (e) => {
        e.preventDefault();
        const fehler = dlg.querySelector(".fehler");
        const ok = dlg.querySelector("button.ok, button.gefahr");
        fehler.textContent = "";
        try {
          ok.disabled = true;
          await speichern(dlg);
          dlg.close();
          zu();
        } catch (err) {
          fehler.textContent = (err && err.message) || String(err);
          ok.disabled = false;
        }
      });
      dlg.showModal();
      return dlg;
    }

    _folgejahrHatWerte(id) {
      const s = this._hass.states[`sensor.finanzen_ea_${this._jahr + 1}`];
      const z = s && s.attributes.zeilen && s.attributes.zeilen.find((x) => x.id === id);
      return !!z && z.plan.some((v) => v !== null && v !== undefined);
    }

    _dialogAendern(zeile, monat) {
      const jahr = this._jahr;
      const wert = zeile.plan[monat - 1];
      const variabel = zeile.gruppe === "variabel";
      const folge = this._folgejahrHatWerte(zeile.id);
      const mn = MONATE_LANG[monat - 1];
      this._dialog(`
        <h3>${esc(zeile.name)} · ${mn} ${jahr}</h3>
        <div class="info">Aktuell: ${wert === null || wert === undefined ? "kein Wert" : eur2(wert) + " € pro Monat"}${
          variabel ? " (angezeigt wird pro Woche, Monatsbetrag ÷ 4,33)" : ""}</div>
        <label for="betrag">Neuer Monatsbetrag in €</label>
        <input type="text" id="betrag" inputmode="decimal" autocomplete="off" value="${wert === null || wert === undefined ? "" : eur2(wert)}">
        <div class="opt">
          <label><input type="radio" name="geltung" value="ab" checked> ab ${mn} bis Dezember ${jahr}</label>
          <label><input type="radio" name="geltung" value="nur"> nur ${mn} ${jahr}</label>
          ${folge ? `<label><input type="checkbox" id="fj"> Auch ${jahr + 1} überschreiben (alle Monate)</label>` : ""}
        </div>
        <div class="info">Folgejahre ohne eigene Werte übernehmen die Änderung automatisch.</div>`,
      async (dlg) => {
        const betrag = parseBetrag(dlg.querySelector("#betrag").value);
        if (betrag === null) throw new Error("Bitte einen Betrag eingeben, z. B. 700,00");
        const bis = dlg.querySelector("input[name=geltung]:checked").value === "ab";
        const fj = bis && !!(dlg.querySelector("#fj") && dlg.querySelector("#fj").checked);
        await this._hass.callService("pyscript", "finanzen_ea_planwert", {
          jahr, monat, kategorie: zeile.id, betrag, bis_jahresende: bis, folgejahre: fj});
      });
    }

    _monatsOptionen(jahr) {
      const heute = new Date();
      let opt = "";
      for (let m = 1; m <= 12; m++) {
        if (monatErlaubt(jahr, m, heute)) opt += `<option value="${m}">${MONATE_LANG[m - 1]} ${jahr}</option>`;
      }
      return opt;
    }

    _dialogEntfernen(zeile) {
      const jahr = this._jahr;
      this._dialog(`
        <h3>Zeile entfernen</h3>
        <div class="info">„${esc(zeile.name)}“ wird ab dem gewählten Monat und in allen späteren Jahren aus dem Plan entfernt.
          Vergangene Monate und Ist-Werte bleiben.</div>
        <label for="ab">Entfernen ab</label>
        <select id="ab">${this._monatsOptionen(jahr)}</select>`,
      async (dlg) => {
        await this._hass.callService("pyscript", "finanzen_ea_loeschen", {
          jahr, monat: Number(dlg.querySelector("#ab").value), kategorie: zeile.id});
      }, "Entfernen", "gefahr");
    }

    _hoechstesJahr() {
      const jahre = Object.keys(this._hass.states).map((k) => /^sensor\.finanzen_ea_(\d{4})$/.exec(k))
        .filter(Boolean).map((m) => Number(m[1]));
      return Math.max(this._jahr, ...jahre);
    }

    _dialogNeu() {
      const jahr = this._jahr;
      this._dialog(`
        <h3>Neue Zeile</h3>
        <label for="name">Name</label>
        <input type="text" id="name" autocomplete="off">
        <label for="gruppe">Gruppe</label>
        <select id="gruppe">${GRUPPEN_WAHL.map(([k, n]) => `<option value="${k}">${esc(n)}</option>`).join("")}</select>
        <label for="betrag">Monatsbetrag in €</label>
        <input type="text" id="betrag" inputmode="decimal" autocomplete="off">
        <label for="ab">Ab</label>
        <select id="ab">${this._monatsOptionen(jahr)}</select>
        <div class="info">Der Betrag gilt ab dem gewählten Monat bis ${this._hoechstesJahr()} (Folgejahre ohne eigene Werte
          übernehmen ihn automatisch). Ist-Werte erscheinen erst, wenn du Buchungen dieser Zeile zuordnest.</div>`,
      async (dlg) => {
        const name = dlg.querySelector("#name").value.trim();
        if (name.length < 2) throw new Error("Bitte einen Namen eintragen");
        const betrag = parseBetrag(dlg.querySelector("#betrag").value);
        if (betrag === null || betrag < 0) throw new Error("Bitte einen Betrag von 0 oder mehr eingeben, z. B. 700,00");
        const gruppe = dlg.querySelector("#gruppe").value;
        const gleiche = this._zeilen.filter((z) => z.gruppe === gruppe);
        const nach = (gleiche.length ? gleiche : this._zeilen).slice(-1)[0];
        if (!nach) throw new Error("Keine Zeile gefunden, hinter der eingefügt werden kann");
        await this._hass.callService("pyscript", "finanzen_kategorie_zwischen", {
          name, gruppe, nach: nach.id, betrag, ab_jahr: jahr, ab_monat: Number(dlg.querySelector("#ab").value),
          bis_jahr: this._hoechstesJahr()});
      });
    }
  }

  customElements.define("finanzen-ea-card", FinanzenEaCard);
  window.customCards = window.customCards || [];
  window.customCards.push({type: "finanzen-ea-card", name: "Finanzen E&A",
    description: "E&A-Planwerte mit Bearbeiten, Entfernen und neuen Zeilen"});
})();
