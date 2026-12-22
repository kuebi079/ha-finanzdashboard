/* Finanzen: Datum und Empfänger ändern bei geplanten/vorgemerkten Umsätzen (Tabelle „Geplant & vorgemerkt“, finanzen-grid-card).
 *
 * Neben dem ✕ jeder Zeile erscheint ein 📅. Tippen öffnet eine Datumsauswahl; die Änderung ruft
 * pyscript.finanzen_geplant_datum {id, datum} auf. Daneben ein ✎: Eingabe eines Empfänger-Stichworts (z. B. octopus), Aufruf von
 * pyscript.finanzen_geplant_empfaenger {id, empfaenger}; leer lassen = Stichwort entfernen. Greift nur bei Seiten, deren Dienst
 * pyscript.finanzen_geplant_loeschen ist und deren Zeilen "datum_iso" mitbringen.
 * Außerdem nur für den angezeigten Termin: € (anderer Betrag, leer = wie geplant) und ✓ (erledigt, zweimal tippen),
 * Dienst pyscript.finanzen_termin_aktion.
 * Jeder Schritt ist abgesichert: ein Fehler hier darf die Tabelle nie leer lassen.
 */
customElements.whenDefined("finanzen-grid-card").then((cls) => {
  const proto = cls.prototype;
  if (proto.__geplantDatumPatch || typeof proto._render !== "function") return;
  proto.__geplantDatumPatch = true;
  const original = proto._render;

  proto._render = function () {
    original.call(this);
    try {
      const s = Array.isArray(this._seiten) ? this._seiten[this._seite] : null;
      if (!s || s.dienst !== "pyscript.finanzen_geplant_loeschen") return;
      this.shadowRoot.querySelectorAll("button.kopie[data-kr]").forEach((kopie) => {
        const z = s.zeilen[Number(kopie.dataset.kr)];
        if (!z || !z.datum_iso || !z._key) return;
        const b = document.createElement("button");
        b.className = "kopie";
        b.textContent = "📅";
        b.title = "Datum ändern";
        b.addEventListener("click", () => {
          const inp = document.createElement("input");
          inp.type = "date";
          inp.value = z.datum_iso;
          inp.style.cssText = "width:9.5em;min-width:0;text-align:left;font-size:16px";
          b.replaceWith(inp);
          const meldung = this.shadowRoot.getElementById("meldung");
          inp.addEventListener("change", async () => {
            if (!inp.value || inp.value === z.datum_iso) return;
            inp.disabled = true;
            try {
              await this._hass.callService("pyscript", "finanzen_geplant_datum", { id: z._key.id, datum: inp.value });
              if (meldung) meldung.textContent = "";
            } catch (err) {
              inp.disabled = false;
              if (meldung) meldung.textContent = (err && err.message) || "Datum ändern fehlgeschlagen";
            }
            this._json = "";
          });
          inp.addEventListener("blur", () => { if (inp.isConnected && !inp.disabled) inp.replaceWith(b); });
          inp.focus();
          try { if (inp.showPicker) inp.showPicker(); } catch (e) { /* Browser ohne showPicker: Feld bleibt zum Tippen */ }
        });
        const e = document.createElement("button");
        e.className = "kopie";
        e.textContent = "✎";
        e.title = "Empfänger-Stichwort setzen (Zuordnung unabhängig vom Betrag)";
        e.addEventListener("click", () => {
          const inp = document.createElement("input");
          inp.type = "text";
          inp.value = z.empfaenger || "";
          inp.placeholder = "Stichwort, z. B. octopus";
          inp.style.cssText = "width:11em;min-width:0;text-align:left;font-size:16px";
          e.replaceWith(inp);
          const meldung = this.shadowRoot.getElementById("meldung");
          const speichern = async () => {
            if (inp.value.trim() === (z.empfaenger || "")) { inp.replaceWith(e); return; }
            inp.disabled = true;
            try {
              await this._hass.callService("pyscript", "finanzen_geplant_empfaenger", { id: z._key.id, empfaenger: inp.value.trim() });
              if (meldung) meldung.textContent = "";
            } catch (err) {
              inp.disabled = false;
              if (meldung) meldung.textContent = (err && err.message) || "Empfänger setzen fehlgeschlagen";
            }
            this._json = "";
          };
          inp.addEventListener("keydown", (ev) => { if (ev.key === "Enter") speichern(); if (ev.key === "Escape") inp.replaceWith(e); });
          inp.addEventListener("change", speichern);
          inp.addEventListener("blur", () => { if (inp.isConnected && !inp.disabled) inp.replaceWith(e); });
          inp.focus();
        });
        const termin = async (aktion, extra) => {
          const meldung = this.shadowRoot.getElementById("meldung");
          try {
            const r = await this._hass.connection.sendMessagePromise({ type: "call_service", domain: "pyscript", service: "finanzen_termin_aktion",
              service_data: { aktion, art: "geplant", id: z._key.id, termin: z.datum_iso, ...extra }, return_response: true });
            const a = (r && r.response) || {};
            if (meldung) meldung.textContent = a.ok === false ? a.fehler : "";
          } catch (err) {
            if (meldung) meldung.textContent = (err && err.message) || "Aktion fehlgeschlagen";
          }
          this._json = "";
        };
        const eur = document.createElement("button");
        eur.className = "kopie";
        eur.textContent = "€";
        eur.title = "Betrag nur für diesen Termin";
        eur.addEventListener("click", () => {
          const inp = document.createElement("input");
          inp.type = "text";
          inp.inputMode = "decimal";
          inp.placeholder = "Betrag, leer = wie geplant";
          inp.style.cssText = "width:11em;min-width:0;text-align:left;font-size:16px";
          eur.replaceWith(inp);
          let fertig = false;
          inp.addEventListener("keydown", (ev) => {
            if (ev.key === "Escape") inp.replaceWith(eur);
            if (ev.key === "Enter" && !fertig) { fertig = true; inp.disabled = true; termin("betrag", { betrag: inp.value.trim() }); }
          });
          inp.addEventListener("blur", () => { if (inp.isConnected && !inp.disabled) inp.replaceWith(eur); });
          inp.focus();
        });
        const ok = document.createElement("button");
        ok.className = "kopie";
        ok.textContent = "✓";
        ok.title = "Diesen Termin als erledigt markieren (zweimal tippen)";
        ok.addEventListener("click", () => {
          if (ok.textContent === "✓") {
            ok.textContent = "✓?";
            setTimeout(() => { ok.textContent = "✓"; }, 4000);
            return;
          }
          ok.disabled = true;
          termin("erledigt", {});
        });
        if (!this.shadowRoot.getElementById("geplant-umbruch")) {   // schmal: Knöpfe unter das Datum
          const stil = document.createElement("style");
          stil.id = "geplant-umbruch";
          stil.textContent = "br.um{display:none} @container (max-width:560px){ br.um{display:inline} }";
          this.shadowRoot.appendChild(stil);
        }
        const um = document.createElement("br");
        um.className = "um";
        kopie.before(um);
        kopie.after(b);
        b.after(e);
        e.after(eur);
        eur.after(ok);
      });
    } catch (err) {
      console.error("finanzen: Datum ändern", err);
    }
  };
});
