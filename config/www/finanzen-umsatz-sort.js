/* Finanzen: Datums-Sortierung für die Umsatzliste (finanzen-grid-card mit datum_sort: true, in der Demo-Konfiguration beim Reiter Umsätze).
 *
 * Fügt neben dem Suchfeld eine Auswahl „Datum: neueste zuerst / älteste zuerst“ hinzu.
 * Sortiert wird auf Datenebene (Zeilenliste der Seiten wird umgekehrt, die Sensordaten sind absteigend sortiert),
 * damit Tabelle, Konto-/Ist-Auswahl und Kategorie-Auswahl weiterhin zur richtigen Zeile gehören.
 * Standard ist immer „neueste zuerst“ (die Wahl gilt nur, solange die Seite geöffnet ist).
 * Beim ersten Öffnen und beim Öffnen aus dem Konto-Dialog (sessionStorage finanzen_monat_handoff) ist der aktuelle Monat vorgewählt.
 *
 * Zusatz: Filter „Jahr“ und „Monat“ (jeweils Mehrfachauswahl, ohne Auswahl = alle) in einer eigenen Zeile unter dem Suchfeld,
 * dazu „Dieser Monat“ und „Zurücksetzen“. Die Zeilen werden nur ausgeblendet (Attribut data-dm), Suche, Konto-Auswahl und
 * Sortierung arbeiten unabhängig davon weiter. Die Auswahl gilt je Karte, solange die Seite geöffnet ist.
 * Jeder Schritt ist abgesichert: ein Fehler hier darf die Tabelle nie leer lassen.
 */
customElements.whenDefined("finanzen-grid-card").then((cls) => {
  const proto = cls.prototype;
  if (proto.__datumSortPatch || typeof proto._render !== "function") return;
  proto.__datumSortPatch = true;
  const original = proto._render;
  const MONAT_KEY = "finanzen_monat_handoff";
  const abgeleitet = new WeakMap(); // Originalliste -> umgekehrte Kopie
  const basisVon = new WeakMap();   // umgekehrte Kopie -> Originalliste

  /* Aktuellen Monat vorwählen; kommt das Jahr auf der Seite nicht vor, wird der Filter in datumFilter wieder aufgehoben */
  function aktuellerMonat(karte) {
    const jetzt = new Date();
    karte._dmJ = new Set([jetzt.getFullYear()]);
    karte._dmM = new Set([jetzt.getMonth() + 1]);
    karte._dmAuto = true;
  }

  function monatWunsch(karte) {
    let wert = null;
    try { wert = sessionStorage.getItem(MONAT_KEY); } catch (e) { /* ignorieren */ }
    if (wert) {
      try { sessionStorage.removeItem(MONAT_KEY); } catch (e) { /* ignorieren */ }
      if (Date.now() - Number(wert) < 30000) aktuellerMonat(karte);
    }
    if (!karte._dmInit) { karte._dmInit = true; aktuellerMonat(karte); }
  }

  proto._render = function () {
    const cfg = this._config;
    if (!cfg || !(cfg.datum_sort || cfg.konto_filter) || !Array.isArray(this._seiten) || !this._seiten.length) return original.call(this);
    try {
      monatWunsch(this);
      if (this._sortAuf === undefined) this._sortAuf = false;
      const basis = basisVon.get(this._seiten) || this._seiten;
      if (this._sortAuf) {
        let abg = abgeleitet.get(basis);
        if (!abg) {
          abg = basis.map((s) => ({ ...s, zeilen: (s.zeilen || []).slice().reverse() }));
          abgeleitet.set(basis, abg);
          basisVon.set(abg, basis);
        }
        this._seiten = abg;
      } else {
        this._seiten = basis;
      }
    } catch (err) {
      console.error("finanzen: Sortierung (Daten)", err);
    }
    original.call(this);
    try {
      const werk = this.shadowRoot.querySelector(".werkzeug");
      if (!werk) return;
      werk.insertAdjacentHTML("beforeend",
        '<select data-sort aria-label="Sortierung nach Datum" style="width:auto;flex:0 0 auto;padding:4px 6px;min-height:2em">' +
        `<option value="ab"${this._sortAuf ? "" : " selected"}>Datum: neueste zuerst</option>` +
        `<option value="auf"${this._sortAuf ? " selected" : ""}>Datum: älteste zuerst</option></select>`);
      const sel = werk.querySelector("select[data-sort]");
      sel.addEventListener("change", () => {
        this._sortAuf = sel.value === "auf";
        this._render();
      });
    } catch (err) {
      console.error("finanzen: Sortierung (Auswahl)", err);
    }
    try { datumFilter(this); } catch (err) { console.error("finanzen: Jahr-/Monatsfilter", err); }
  };

  const MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];
  const DATUM = /(\d{2})\.(\d{2})\.(\d{4})/;

  function datumFilter(karte) {
    const r = karte.shadowRoot;
    const s = karte._seiten && karte._seiten[karte._seite];
    const werk = r.querySelector(".werkzeug");
    if (!werk || !s || !Array.isArray(s.zeilen)) return;
    const zeilen = s.zeilen;
    const zeit = zeilen.map((z) => {
      const m = DATUM.exec(String((z && z.datum) || ""));
      return m ? { j: Number(m[3]), m: Number(m[2]) } : null;
    });
    const jahre = [...new Set(zeit.filter(Boolean).map((t) => t.j))].sort((a, b) => b - a);
    if (!jahre.length) return;
    if (!karte._dmJ) karte._dmJ = new Set();
    if (!karte._dmM) karte._dmM = new Set();
    karte._dmJ.forEach((j) => { if (!jahre.includes(j)) karte._dmJ.delete(j); });   // Jahr kommt auf dieser Seite nicht vor
    if (karte._dmAuto) {                                                              // Vorwahl ohne passendes Jahr: nichts filtern
      karte._dmAuto = false;
      if (!karte._dmJ.size) karte._dmM.clear();
    }
    const chip = (art, wert, text, an) =>
      `<button type="button" class="dmchip${an ? " aktiv" : ""}" data-art="${art}" data-wert="${wert}">${text}</button>`;
    const zeile = document.createElement("div");
    zeile.className = "dmfilter";
    zeile.innerHTML =
      "<style>.dmfilter{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:0 0 8px}" +
      ".dmfilter .gr{font-size:.85em;opacity:.75;margin:0 2px 0 6px}.dmfilter .gr:first-child{margin-left:0}" +
      ".dmchip{border:1px solid var(--divider-color);background:var(--card-background-color);color:var(--primary-text-color);" +
      "border-radius:14px;padding:3px 10px;cursor:pointer;font-size:.85em}" +
      ".dmchip.aktiv{background:var(--primary-color);color:var(--text-primary-color,#fff);border-color:var(--primary-color)}" +
      ".dmfilter .anz2{font-size:.85em;opacity:.75;margin-left:4px}" +
      "tr[data-dm]{display:none !important}.werkzeug .anz{display:none}" +
      "@container (max-width:560px){.dmchip{padding:6px 11px;font-size:.9em}}</style>" +
      '<span class="gr">Jahr</span>' + jahre.map((j) => chip("j", j, j, karte._dmJ.has(j))).join("") +
      '<span class="gr">Monat</span>' + MONATE.map((t, i) => chip("m", i + 1, t, karte._dmM.has(i + 1))).join("") +
      '<button type="button" class="dmchip" data-art="heute" title="Nur den aktuellen Monat zeigen">Dieser Monat</button>' +
      '<button type="button" class="dmchip" data-art="reset" title="Jahr- und Monatsfilter aufheben">Zurücksetzen</button>' +
      '<span class="anz2"></span>';
    werk.insertAdjacentElement("afterend", zeile);

    const rows = [...r.querySelectorAll("tbody tr[data-t]")].filter((tr) => !tr.classList.contains("summe"));
    const anwenden = () => {
      let n = 0;
      rows.forEach((tr, i) => {
        const t = zeit[i];
        const aktiv = karte._dmJ.size || karte._dmM.size;
        const ok = !aktiv || (t && (!karte._dmJ.size || karte._dmJ.has(t.j)) && (!karte._dmM.size || karte._dmM.has(t.m)));
        if (ok) { tr.removeAttribute("data-dm"); n += 1; } else tr.setAttribute("data-dm", "1");
      });
      zeile.querySelectorAll(".dmchip[data-art=j],.dmchip[data-art=m]").forEach((b) => {
        const menge = b.dataset.art === "j" ? karte._dmJ : karte._dmM;
        b.classList.toggle("aktiv", menge.has(Number(b.dataset.wert)));
      });
      zaehlen();
    };
    // Gemeinsame Zeilenzahl aus allen Filtern (Konto, Ist/geplant, Suche, Jahr, Monat); die Zahl der Konto-Auswahl wird ausgeblendet
    const zaehlen = () => {
      const sichtbar = rows.filter((tr) => !tr.hidden && !tr.hasAttribute("data-dm") && tr.style.display !== "none").length;
      const anz = zeile.querySelector(".anz2");
      if (anz) anz.textContent = sichtbar < rows.length ? `${sichtbar} von ${rows.length} Zeilen` : "";
    };
    werk.addEventListener("change", () => setTimeout(zaehlen, 0));
    werk.addEventListener("input", () => setTimeout(zaehlen, 0));
    zeile.addEventListener("click", (e) => {
      const b = e.target.closest(".dmchip");
      if (!b) return;
      const art = b.dataset.art;
      if (art === "reset") { karte._dmJ.clear(); karte._dmM.clear(); }
      else if (art === "heute") {
        const jetzt = new Date();
        karte._dmJ.clear(); karte._dmM.clear();
        karte._dmJ.add(jetzt.getFullYear()); karte._dmM.add(jetzt.getMonth() + 1);
        if (!jahre.includes(jetzt.getFullYear())) karte._dmJ.clear();
      } else {
        const menge = art === "j" ? karte._dmJ : karte._dmM;
        const w = Number(b.dataset.wert);
        if (menge.has(w)) menge.delete(w); else menge.add(w);
      }
      anwenden();
    });
    anwenden();
  }
});
