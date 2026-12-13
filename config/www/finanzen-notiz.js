/* Finanzen: Notizen je Buchung (Umsatzliste und Prüfen) – Zusatz für finanzen-grid-card.
 *
 * Gilt für die Karten mit entity sensor.finanzen_umsaetze und sensor.finanzen_pruefen (keine neue Konfiguration nötig).
 * - Fügt eine Spalte „Notiz“ ein: Warenkorb-Symbol (Link zur Bestellung) und Notiztext.
 *   Position: direkt hinter der Spalte mit zwei Zeilen (Spalte mit zwei: true), sonst am Ende der Tabelle.
 * - Tippen auf eine Zeile (nicht auf Auswahl oder Link) öffnet einen Dialog zum Bearbeiten der Notiz.
 *   Gespeichert wird über pyscript.finanzen_buchung_notiz (nur die Notiz, keine Neuberechnung).
 * - Die Notizen kommen aus sensor.finanzen_buchung_notizen ({buchung_id: text}).
 * - Das Suchfeld der Tabelle findet auch Notizen (der Suchtext der Zeile wird um die Notiz ergänzt).
 * - Amazon-Link: nur bei Zeilen, in denen Amazon/AMZN und eine Bestellnummer (###-#######-#######) vorkommen.
 *   Die Nummer wird nicht gespeichert, der Link entsteht beim Anzeigen aus dem Buchungstext.
 * Nur Bank- und manuelle Buchungen haben eine Notiz; geplante Einträge und Serien nicht.
 * Einmalige Vormerkungen (Zeile mit _key.art "geplant" und aufteilbar/teile) öffnen denselben Dialog ohne Notizfeld, nur mit dem
 *   Abschnitt „Aufteilen“ (finanzen-aufteilen.js, Dienste finanzen_geplant_teil*).
 * Jeder Schritt ist abgesichert: ein Fehler hier darf die Tabelle nie leer lassen.
 */
customElements.whenDefined("finanzen-grid-card").then((cls) => {
  const proto = cls.prototype;
  if (proto.__notizPatch || typeof proto._render !== "function") return;
  proto.__notizPatch = true;

  const SENSOR = "sensor.finanzen_buchung_notizen";
  const KARTEN = ["sensor.finanzen_umsaetze", "sensor.finanzen_pruefen"];
  const MARKE = /amazon|amzn/i;
  const BESTELLNR = /(?:^|\D)(\d{3}-\d{7}-\d{7})(?!\d)/;
  const EUR = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const bestelllink = (nr) => `https://www.amazon.de/your-orders/order-details?orderID=${nr}&ref=ppx_yo2ov_dt_b_fed_order_details`;

  const istZielkarte = (k) => !!(k && k._config && KARTEN.includes(k._config.entity));

  /* ID der Buchung: Prüfen liefert _key.buchung_id, die Umsatzliste _key {art: "buchung", id} */
  function buchungsId(z) {
    const k = z && z._key;
    if (!k) return null;
    if (k.buchung_id) return Number(k.buchung_id);
    if (k.art === "buchung" && k.id) return Number(k.id);
    return null;
  }

  /* Nummer der Vormerkung, wenn die Zeile eine aufteilbare (oder schon aufgeteilte) einmalige Vormerkung ist */
  function geplantId(z) {
    const k = z && z._key;
    if (!k || k.art !== "geplant" || !k.id) return null;
    if (!(z.aufteilbar || (Array.isArray(z.teile) && z.teile.length))) return null;
    return Number(k.id);
  }

  function bestellnummer(z) {
    if (!z) return null;
    const t = [z.text, z.name, z.zweck].filter(Boolean).join(" ");
    if (!MARKE.test(t)) return null;
    const m = BESTELLNR.exec(t);
    return m ? m[1] : null;
  }

  function notizen(karte) {
    const st = karte._hass && karte._hass.states[SENSOR];
    const basis = (st && st.attributes && st.attributes.notizen) || {};
    const neu = { ...basis, ...(karte._nzLokal || {}) };   // _nzLokal: eben gespeichert, bis der Sensor nachzieht
    Object.keys(neu).forEach((key) => { if (!neu[key]) delete neu[key]; });
    return neu;
  }

  const STIL =
    "th[data-nz]{text-align:left}" +
    "td.nz{text-align:left;white-space:nowrap;cursor:pointer}" +
    "td.nz .nzin{display:flex;align-items:center;gap:4px;max-width:16em}" +
    "td.nz a{text-decoration:none;flex:0 0 auto}" +
    "td.nz .nztext{flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}" +
    "td.nz .nzleer{opacity:.3;font-size:.9em}" +
    "tr[data-nzid],tr[data-gid]{cursor:pointer}" +
    "@container (max-width:560px){td.nz .nzin{max-width:11em}}";

  function notizSpalte(karte) {
    if (!istZielkarte(karte) || !Array.isArray(karte._seiten) || !karte._seiten.length) return;
    const r = karte.shadowRoot;
    const s = karte._seiten[karte._seite];
    const tabelle = r && r.querySelector("table");
    if (!s || !Array.isArray(s.zeilen) || !tabelle) return;
    r.querySelectorAll("[data-nz]").forEach((e) => e.remove());   // idempotent: alte Spalte und Stil zuerst entfernen
    const ids = s.zeilen.map(buchungsId);
    const gids = s.zeilen.map(geplantId);
    if (!ids.some(Boolean) && !gids.some(Boolean)) return;
    const kopf = tabelle.querySelector("thead tr");
    const tbody = tabelle.querySelector("tbody");
    if (!kopf || !tbody) return;
    const rows = [...tbody.querySelectorAll("tr[data-t]")].filter((tr) => !tr.classList.contains("summe"));
    if (rows.length !== s.zeilen.length) return;   // Tabelle und Daten passen nicht zusammen: nichts anfassen
    const cols = (s.spalten || (karte._config && karte._config.columns) || []).filter((c) => !c.aktion);

    const huelle = r.querySelector("ha-card") || tabelle.parentNode;
    huelle.insertAdjacentHTML("afterbegin", `<style data-nz>${STIL}</style>`);

    const pos = cols.findIndex((c) => c.zwei);   // Notiz direkt hinter der zweizeiligen Spalte, sonst am Ende
    const th = document.createElement("th");
    th.setAttribute("data-nz", "");
    th.className = "txt";
    th.textContent = "Notiz";
    if (pos >= 0 && kopf.children[pos]) kopf.children[pos].insertAdjacentElement("afterend", th);
    else kopf.appendChild(th);

    const notiz = notizen(karte);
    rows.forEach((tr, i) => {
      const id = ids[i];
      if (tr.dataset.t0 === undefined) tr.dataset.t0 = tr.dataset.t || "";   // ursprünglicher Suchtext der Zeile
      const td = document.createElement("td");
      td.setAttribute("data-nz", "");
      td.className = "txt nz";
      let zusatz = "";
      if (id) {
        const text = notiz[String(id)] || "";
        const nr = bestellnummer(s.zeilen[i]);
        td.innerHTML = '<div class="nzin">' +
          (nr ? `<a href="${bestelllink(nr)}" target="_blank" rel="noopener noreferrer" title="Bestellung ${esc(nr)} bei Amazon öffnen">🛒</a>` : "") +
          (text ? `<span class="nztext" title="${esc(text)}">${esc(text)}</span>` : '<span class="nzleer" title="Notiz hinzufügen">＋</span>') +
          "</div>";
        tr.setAttribute("data-nzid", String(id));
        zusatz = text.toLowerCase();
      } else {
        tr.removeAttribute("data-nzid");
      }
      if (gids[i]) tr.setAttribute("data-gid", String(gids[i]));
      else tr.removeAttribute("data-gid");
      tr.dataset.t = tr.dataset.t0 + (zusatz ? " " + zusatz : "");
      if (pos >= 0 && tr.children[pos]) tr.children[pos].insertAdjacentElement("afterend", td);
      else tr.appendChild(td);
    });

    // Das Suchfeld wurde schon vor der Notiz-Spalte angewendet: mit dem erweiterten Suchtext erneut anwenden
    const q = String(karte._filter || "").toLowerCase().trim();
    if (q) {
      rows.forEach((tr) => { tr.style.display = tr.dataset.t.includes(q) ? "" : "none"; });
      const werk = r.querySelector(".werkzeug");
      if (werk) werk.dispatchEvent(new Event("input"));   // Zeilenzähler der Jahr-/Monatsfilter aktualisieren
    }

    if (!tbody.__nzKlick) {
      tbody.__nzKlick = true;
      tbody.addEventListener("click", (e) => {
        if (e.target.closest("select, input, button, a, textarea, option, label")) return;
        const tr = e.target.closest("tr[data-nzid], tr[data-gid]");
        if (!tr) return;
        const aktuell = karte._seiten && karte._seiten[karte._seite];
        const jetzt = [...tbody.querySelectorAll("tr[data-t]")].filter((x) => !x.classList.contains("summe"));
        const z = aktuell && aktuell.zeilen[jetzt.indexOf(tr)];
        const id = buchungsId(z);
        if (id) { dialog(karte, z, id, false); return; }
        const gid = geplantId(z);
        if (gid) dialog(karte, z, gid, true);
      });
    }
  }

  const DIALOG_STIL = `
    .ov { position:fixed; inset:0; z-index:9999; background:rgba(0,0,0,.5); display:flex; align-items:center; justify-content:center }
    .box { background:var(--card-background-color,#fff); color:var(--primary-text-color,#212121); width:min(480px,calc(100% - 24px));
      max-height:88vh; overflow:auto; border-radius:16px; box-shadow:0 8px 32px rgba(0,0,0,.35); font-family:var(--paper-font-body1_-_font-family,inherit) }
    .kopf { display:flex; align-items:flex-start; gap:12px; padding:16px 16px 12px; border-bottom:1px solid var(--divider-color,#ddd) }
    .titel { flex:1; min-width:0 } .titel b { font-size:1.15em; display:block } .titel span { display:block; opacity:.8 }
    .titel small { display:block; opacity:.7; margin-top:4px; overflow-wrap:anywhere }
    button, textarea { font:inherit; color:inherit }
    button { cursor:pointer }
    .zu { border:none; background:transparent; font-size:1.4em; line-height:1; padding:4px 8px; border-radius:8px }
    .zu:hover { background:var(--secondary-background-color,#f2f2f2) }
    .amazon { display:flex; align-items:center; gap:10px; padding:12px 16px; text-decoration:none; color:var(--primary-color,#03a9f4);
      border-bottom:1px solid var(--divider-color,#ddd) }
    .amazon small { opacity:.7; margin-left:auto; color:var(--primary-text-color,#212121) }
    .amazon:hover { background:var(--secondary-background-color,#f2f2f2) }
    .feld { padding:14px 16px 4px } .feld label { display:block; font-size:.85em; opacity:.75; margin-bottom:6px }
    textarea { width:100%; box-sizing:border-box; resize:vertical; min-height:4.5em; font-size:16px; padding:8px 10px; border-radius:8px;
      border:1px solid var(--divider-color,#ccc); background:var(--secondary-background-color,#f7f7f7) }
    textarea:focus { outline:2px solid var(--primary-color,#03a9f4) }
    .meldung { padding:4px 16px 0; min-height:1.2em; color:var(--error-color,#c62828); font-size:.9em }
    .aktion { display:flex; justify-content:flex-end; gap:8px; padding:12px 16px 16px }
    .knopf { border:1px solid var(--divider-color,#bbb); background:transparent; border-radius:10px; padding:9px 18px }
    .knopf.primaer { background:var(--primary-color,#03a9f4); border-color:var(--primary-color,#03a9f4); color:var(--text-primary-color,#fff) }
    .knopf:disabled { opacity:.5; cursor:default }
    @media (max-width:600px) { .ov { align-items:flex-end } .box { width:100%; border-radius:16px 16px 0 0 } }
  `;

  function dialog(karte, z, id, geplant) {
    const alt = geplant ? "" : (notizen(karte)[String(id)] || "");
    const nr = bestellnummer(z);
    const betrag = typeof z.betrag === "number" ? EUR.format(z.betrag) : "";
    const kopfzeile = [z.datum, z.konto].filter(Boolean).join(" · ");
    const text = String(z.text || [z.name, z.zweck].filter(Boolean).join(" – ")).replace(/\n/g, " – ");

    const host = document.createElement("div");
    host.setAttribute("data-finanzen-dialog", "");
    host.__zeile = z; host.__karte = karte; host.__id = id; host.__geplant = !!geplant;   // für finanzen-aufteilen.js
    document.body.appendChild(host);
    const root = host.attachShadow({ mode: "open" });
    root.innerHTML = `<style>${DIALOG_STIL}</style>
      <div class="ov"><div class="box" role="dialog" aria-modal="true" aria-label="${geplant ? "Vormerkung aufteilen" : "Notiz zur Buchung"}">
        <div class="kopf"><div class="titel"><b>${esc(betrag)}</b><span>${esc(kopfzeile)}</span><small>${esc(text)}</small></div>
          <button type="button" class="zu" aria-label="Schließen">✕</button></div>
        ${nr ? `<a class="amazon" href="${bestelllink(nr)}" target="_blank" rel="noopener noreferrer">🛒 <span>Zur Amazon-Bestellung</span><small>${esc(nr)}</small></a>` : ""}
        ${geplant ? "" : `<div class="feld"><label for="nz-text">Notiz</label>
          <textarea id="nz-text" rows="3" maxlength="500" placeholder="Wofür war die Ausgabe? Was wurde gekauft?">${esc(alt)}</textarea></div>`}
        <div class="meldung" id="nz-meldung"></div>
        <div class="aktion"><button type="button" class="knopf" data-a="zu">${geplant ? "Schließen" : "Abbrechen"}</button>
          ${geplant ? "" : '<button type="button" class="knopf primaer" data-a="speichern">Speichern</button>'}</div>
      </div></div>`;

    const feld = root.getElementById("nz-text");
    const meldung = root.getElementById("nz-meldung");
    const zu = () => { document.removeEventListener("keydown", taste); host.remove(); };
    const taste = (e) => { if (e.key === "Escape") zu(); };
    host.__zu = zu;
    const speichern = async () => {
      if (!feld) return;
      const neu = feld.value.replace(/\s+/g, " ").trim().slice(0, 500);
      if (neu === alt) { zu(); return; }
      const knoepfe = root.querySelectorAll("button");
      knoepfe.forEach((b) => { b.disabled = true; });
      try {
        await karte._hass.callService("pyscript", "finanzen_buchung_notiz", { buchung_id: id, notiz: neu });
      } catch (err) {
        meldung.textContent = (err && err.message) || "Speichern fehlgeschlagen";
        knoepfe.forEach((b) => { b.disabled = false; });
        return;
      }
      karte._nzLokal = { ...(karte._nzLokal || {}), [String(id)]: neu };
      zu();
      try { notizSpalte(karte); } catch (err) { console.error("finanzen: Notizen (nach Speichern)", err); }
    };
    document.addEventListener("keydown", taste);
    root.querySelector(".zu").addEventListener("click", zu);
    root.querySelector('[data-a="zu"]').addEventListener("click", zu);
    const sp = root.querySelector('[data-a="speichern"]');
    if (sp) sp.addEventListener("click", speichern);
    root.querySelector(".ov").addEventListener("click", (e) => { if (e.target.classList.contains("ov")) zu(); });
    if (feld) {
      feld.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter") speichern(); });
      feld.focus();
      feld.setSelectionRange(feld.value.length, feld.value.length);
    }
  }

  const original = proto._render;
  proto._render = function () {
    original.call(this);
    try { notizSpalte(this); } catch (err) { console.error("finanzen: Notizen", err); }
  };

  /* Ändert sich der Notiz-Sensor (anderes Gerät, Neuabruf), die Spalte neu aufbauen, ohne die Tabelle neu zu zeichnen */
  const d = Object.getOwnPropertyDescriptor(proto, "hass");
  if (d && d.set) {
    Object.defineProperty(proto, "hass", {
      configurable: true,
      enumerable: d.enumerable,
      get: d.get,
      set(h) {
        d.set.call(this, h);
        try {
          if (!istZielkarte(this)) return;
          const st = h.states[SENSOR];
          if (st === this.__nzSensor) return;
          const erstes = this.__nzSensor === undefined;
          this.__nzSensor = st;
          this._nzLokal = {};
          if (!erstes) notizSpalte(this);
        } catch (err) {
          console.error("finanzen: Notizen (Sensor)", err);
        }
      },
    });
  }
});
