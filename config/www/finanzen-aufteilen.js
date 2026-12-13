/* Finanzen: „Aufteilen“ im Notiz-Dialog der Umsatzliste – Zusatz zu finanzen-notiz.js (Dashboard).
 *
 * finanzen-notiz.js hängt beim Antippen einer Zeile einen Dialog an <body> (Host mit data-finanzen-dialog) und merkt sich
 * dort die Zeile (__zeile), die Karte (__karte), die Buchungs-ID (__id) und die Schließen-Funktion (__zu).
 * Ist die Zeile ein aufteilbarer Bankumsatz (Feld aufteilbar oder teile aus finanzen_umsaetze), kommt vor die Knöpfe
 * ein Abschnitt: Teile, Rest, „Teil abtrennen“ (Betrag + Kategorie) und „Aufteilung aufheben“ (zwei Tipps).
 * Bei einer Vormerkung (host.__geplant, Dialog ohne Notizfeld) laufen dieselben Schritte über pyscript.finanzen_geplant_teil /
 * finanzen_geplant_teil_aufheben (Vormerkung bleibt ganz, der Bankumsatz wird später automatisch genauso aufgeteilt).
 * Gespeichert wird über pyscript.finanzen_aufteilen_teil / _aufheben (Antwort {ok, fehler}); danach schließt der Dialog,
 * die Liste zieht nach, sobald der Umsatz-Sensor neu berechnet ist.
 * Jeder Schritt ist abgesichert: ein Fehler hier darf den Notiz-Dialog nie stören.
 */
(() => {
  if (window.__finanzenAufteilen) return;
  window.__finanzenAufteilen = true;

  const EUR = new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" });
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  /* Betrag aus Texteingabe: „1.234,56“, „12,5“, „12.50“, „ 3 €“. Unlesbar → null. */
  function betragLesen(text) {
    let s = String(text || "").replace(/[\s €]/g, "").replace(/^-/, "");
    if (!s) return null;
    if (/^([1-9]\d{0,2}(\.\d{3})+|\d+)(,\d{1,2})?$/.test(s)) s = s.replace(/\./g, "").replace(",", ".");
    else if (!/^\d+\.\d{1,2}$/.test(s)) return null;
    return Math.round(Number(s) * 100) / 100;
  }

  function rest(z) {
    const r = (Array.isArray(z.teile) ? z.teile : []).find((t) => t.rest);
    return Math.round(Math.abs(r ? r.betrag : z.betrag) * 100) / 100;
  }

  const STIL = `
    .at { margin:8px 16px 0; padding-top:12px; border-top:1px solid var(--divider-color,#ddd) }
    .at .t { font-weight:600; margin-bottom:6px }
    .at .leise { opacity:.75; font-size:.9em; margin-top:4px }
    .at .zeile { display:flex; flex-wrap:wrap; gap:8px; margin-top:10px }
    .at input, .at select { font:inherit; font-size:16px; padding:8px 10px; border-radius:8px; min-width:0; color:inherit;
      border:1px solid var(--divider-color,#ccc); background:var(--secondary-background-color,#f7f7f7) }
    .at input { flex:0 1 7em } .at select { flex:1 1 10em }
    .at .knopf.gefahr { border-color:var(--error-color,#c62828); color:var(--error-color,#c62828) }
    .at .meldung { padding:6px 0 0 }`;

  function html(karte, z, geplant) {
    const s0 = karte && Array.isArray(karte._seiten) && karte._seiten[0];
    const opt = ((s0 && s0.optionen) || []).filter((o) => o.v !== z.kat && o.g !== "umbuchung");   // g = Gruppe
    const teile = Array.isArray(z.teile) ? z.teile : [];
    return `<style>${STIL}</style><div class="at" role="group" aria-label="Aufteilen"><div class="t">Aufteilen</div>
      ${teile.length ? `<div data-teile>${esc(teile.map((t) => `${EUR.format(t.betrag)} ${t.name}${t.rest ? " (Rest)" : ""}`).join(" · "))}</div>` : ""}
      <div class="leise">Rest in der Kategorie ${geplant ? "der Vormerkung" : "des Umsatzes"}: ${esc(EUR.format(rest(z)))}</div>
      ${geplant ? '<div class="leise">Die Vormerkung bleibt ganz stehen. Der Bankumsatz wird automatisch genauso aufgeteilt, sobald er da ist (er braucht dann eine Kategorie). Ein Teil „Bargeld“ ersetzt die Vormerkung „Bargeldauszahlung“.</div>' : ""}
      <div class="zeile"><input id="at-betrag" inputmode="decimal" autocomplete="off" placeholder="Betrag" aria-label="Betrag des Teils">
        <select id="at-kat" aria-label="Kategorie des Teils"><option value="">– Kategorie –</option>
          ${opt.map((o) => `<option value="${esc(o.v)}">${esc(o.t)}</option>`).join("")}</select>
        <button type="button" class="knopf" data-at="teil">Teil abtrennen</button>
        ${teile.length ? '<button type="button" class="knopf" data-at="aufheben">Aufteilung aufheben</button>' : ""}</div>
      <div class="meldung" id="at-meldung" role="status" aria-live="polite"></div></div>`;
  }

  function verbinden(karte, root, z, id, zu, geplant) {
    const meldung = root.getElementById("at-meldung");
    const knoepfe = () => root.querySelectorAll("button");
    const rufe = async (dienst, daten) => {
      knoepfe().forEach((b) => { b.disabled = true; });
      meldung.textContent = "Speichere …";
      let r;
      try {
        r = await karte._hass.callService("pyscript", dienst, daten, undefined, false, true);
      } catch (err) {
        // Verbindung weg: Der Teil kann schon gespeichert sein. Abtrennen nicht erneut anbieten (sonst doppelt).
        meldung.textContent = `Verbindung unterbrochen (${(err && err.message) || err}). Vielleicht schon gespeichert: `
          + "Dialog schließen und die Liste prüfen.";
        knoepfe().forEach((b) => { b.disabled = b.getAttribute("data-at") === "teil"; });
        return false;
      }
      const a = r && r.response;
      if (!a || a.ok !== true) {
        meldung.textContent = `Nicht gespeichert: ${(a && a.fehler) || "keine Antwort"}`;
        knoepfe().forEach((b) => { b.disabled = false; });
        return false;
      }
      zu();
      return true;
    };
    root.querySelector('[data-at="teil"]').addEventListener("click", () => {
      const b = betragLesen(root.getElementById("at-betrag").value);
      const kat = root.getElementById("at-kat").value;
      if (b === null || b < 0.01) { meldung.textContent = "Bitte einen Betrag eintragen."; return; }
      if (Math.round(b * 100) >= Math.round(rest(z) * 100)) { meldung.textContent = `Der Teil muss kleiner als der Rest sein (${EUR.format(rest(z))}).`; return; }
      if (!kat) { meldung.textContent = "Bitte eine Kategorie wählen."; return; }
      if (geplant) rufe("finanzen_geplant_teil", { id, betrag: String(b), kategorie: kat });
      else rufe("finanzen_aufteilen_teil", { buchung_id: id, betrag: String(b), kategorie: kat });
    });
    const auf = root.querySelector('[data-at="aufheben"]');
    if (auf) {
      let bereit = 0;
      let uhr = null;
      auf.addEventListener("click", () => {
        if (!bereit) {
          bereit = Date.now();
          auf.textContent = "Wirklich aufheben?";
          auf.classList.add("gefahr");
          uhr = setTimeout(() => { bereit = 0; auf.textContent = "Aufteilung aufheben"; auf.classList.remove("gefahr"); }, 4000);
          return;
        }
        if (Date.now() - bereit < 600) return;
        clearTimeout(uhr);   // läuft der Aufruf länger, setzt der Zeitgeber den Knopf nicht mehr zurück
        (geplant ? rufe("finanzen_geplant_teil_aufheben", { id }) : rufe("finanzen_aufteilen_aufheben", { buchung_id: id })).then((ok) => {
          if (ok) return;
          bereit = 0;        // nach einem Fehler wieder mit Nachfrage, nie mit einem einzelnen Tipp
          auf.textContent = "Aufteilung aufheben";
          auf.classList.remove("gefahr");
        });
      });
    }
  }

  function einbauen(host) {
    try {
      const root = host.shadowRoot;
      const z = host.__zeile;
      if (!root || !z || !(z.aufteilbar || (Array.isArray(z.teile) && z.teile.length)) || !host.__id) return;
      if (root.querySelector(".at")) return;
      const aktion = root.querySelector(".aktion");
      if (!aktion) return;
      const geplant = !!host.__geplant;
      aktion.insertAdjacentHTML("beforebegin", html(host.__karte, z, geplant));
      verbinden(host.__karte, root, z, host.__id, () => (typeof host.__zu === "function" ? host.__zu() : host.remove()), geplant);
    } catch (err) {
      console.error("finanzen: Aufteilen", err);
    }
  }

  new MutationObserver((liste) => liste.forEach((m) => m.addedNodes.forEach((n) => {
    if (n.nodeType === 1 && n.hasAttribute && n.hasAttribute("data-finanzen-dialog")) einbauen(n);
  }))).observe(document.body, { childList: true });
})();
