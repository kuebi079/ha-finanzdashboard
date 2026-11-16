/* Finanzen: Auswahl „Tabelle“ und „Entfernen ab Jahr“ folgt der angezeigten Fach-Tabelle (Reiter Tabellen).
 *
 * Wer oben einen Tabellen-Reiter (z. B. Digitalabos) oder ein Jahr (2026 / 2027) antippt, stellt damit auch
 * input_select.finanzen_fach_tabelle und input_select.finanzen_fach_jahr um. Das Dropdown „Position“ unter der
 * Tabelle zeigt dadurch immer die Positionen der sichtbaren Tabelle im sichtbaren Jahr.
 * Greift nur bei der finanzen-grid-card mit entity: sensor.finanzen_fach.
 *
 * Zusatz: Vorwahl aus E&A. Die Links in der Spalte „Position“ (finanzen-ea-sticky.js) legen "Jahr|Tabelle|Zeit" in
 * sessionStorage (finanzen_tab_handoff) ab; beim Öffnen des Reiters Tabellen wählt die Karte genau diese Seite
 * (gilt 30 Sekunden, einmalig).
 * Jeder Schritt ist abgesichert: ein Fehler hier darf die Tabelle nie leer lassen.
 */
customElements.whenDefined("finanzen-grid-card").then((cls) => {
  const proto = cls.prototype;
  if (proto.__fachSyncPatch || typeof proto._render !== "function") return;
  proto.__fachSyncPatch = true;
  const original = proto._render;
  const TABELLE = "input_select.finanzen_fach_tabelle";
  const JAHR = "input_select.finanzen_fach_jahr";
  const TAB_KEY = "finanzen_tab_handoff";

  const setze = (karte, entity, option) => {
    const st = karte._hass && karte._hass.states[entity];
    if (!st || st.state === option) return;
    if (!(st.attributes.options || []).includes(option)) return;
    karte._hass.callService("input_select", "select_option", { entity_id: entity, option }).catch(() => { /* ignorieren */ });
  };

  proto._render = function () {
    original.call(this);
    try {
      if (!this._config || this._config.entity !== "sensor.finanzen_fach" || !Array.isArray(this._seiten)) return;
      const s = this._seiten[this._seite];
      if (!s) return;
      const key = `${s.tab}|${s.grp}`;
      if (key === this._fachSyncKey) return;
      this._fachSyncKey = key;
      if (s.tab) setze(this, TABELLE, String(s.tab));
      if (s.grp !== undefined) setze(this, JAHR, String(s.grp));
    } catch (err) {
      console.error("finanzen: Fach-Auswahl synchronisieren", err);
    }
  };

  /* Vorwahl aus E&A: in der hass-Aktualisierung prüfen, damit es auch bei einer schon gezeichneten Karte greift */
  const d = Object.getOwnPropertyDescriptor(proto, "hass");
  if (d && d.set) {
    Object.defineProperty(proto, "hass", {
      configurable: true,
      enumerable: d.enumerable,
      get: d.get,
      set(h) {
        d.set.call(this, h);
        try {
          if (!this._config || this._config.entity !== "sensor.finanzen_fach" || !Array.isArray(this._seiten) || !this._seiten.length) return;
          let v = null;
          try { v = sessionStorage.getItem(TAB_KEY); } catch (e) { /* ignorieren */ }
          if (!v) return;
          try { sessionStorage.removeItem(TAB_KEY); } catch (e) { /* ignorieren */ }
          const teile = v.split("|");
          const zeit = Number(teile[teile.length - 1]);
          if (!(Date.now() - zeit < 30000)) return;
          const jahr = teile[0];
          const tab = teile.slice(1, -1).join("|");
          const idx = this._seiten.findIndex((p) => String(p.grp) === jahr && String(p.tab) === tab);
          if (idx >= 0) { this._seite = idx; this._render(); }
        } catch (err) {
          console.error("finanzen: Tabellen-Vorwahl", err);
        }
      },
    });
  }
});
