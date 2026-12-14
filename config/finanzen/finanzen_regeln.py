"""Kategorisierungsregeln für den Bankimport (Vorschläge, Anlegen, Anwenden)."""
import sqlite3


class RegelFehler(ValueError):
    pass


def _haupt_und_anzeige(con, kat_id):
    """(Hauptkategorie, sichtbare Kategorie oder None); sichtbare Kategorien siehe finanzen_kat_neu."""
    if not kat_id or "anzeige_id" not in [c[1] for c in con.execute("PRAGMA table_info(buchungen)")] \
            or "haupt_id" not in [c[1] for c in con.execute("PRAGMA table_info(kategorien)")]:
        return kat_id, None
    r = con.execute("SELECT haupt_id FROM kategorien WHERE id=?", (kat_id,)).fetchone()
    return (r[0], kat_id) if r and r[0] else (kat_id, None)


def vorschlaege(con, anzahl=40):
    """Unkategorisierte Bankumsätze nach Gegenpartei gruppiert (häufigste zuerst)."""
    zeilen = con.execute(
        """SELECT COALESCE(gegenpartei,'(ohne Name)') AS partei, COUNT(*) AS n,
                  ROUND(SUM(betrag),2) AS summe, MIN(datum) AS von, MAX(datum) AS bis,
                  MIN(verwendungszweck) AS beispiel
           FROM buchungen WHERE quelle='bank' AND kategorie_id IS NULL
           GROUP BY partei ORDER BY n DESC, ABS(summe) DESC LIMIT ?""", (anzahl,))
    return [dict(r) for r in zeilen]


def uebersicht(con):
    r = con.execute("""SELECT konto_id, COUNT(*) n, MIN(datum) von, MAX(datum) bis, ROUND(SUM(betrag),2) summe
                       FROM buchungen WHERE quelle='bank' GROUP BY konto_id""")
    return [dict(x) for x in r]


def _kategorie_id(con, wert):
    r = con.execute("SELECT id FROM kategorien WHERE id=? OR lower(name)=lower(?)", (wert, wert)).fetchone()
    if not r:
        raise RegelFehler(f"Unbekannte Kategorie: {wert}")
    return r[0]


def regel_anlegen(con, muster, kategorie, feld="beide", konto=None):
    muster = (muster or "").strip()
    if len(muster) < 3:
        raise RegelFehler("Das Muster muss mindestens 3 Zeichen haben")
    kat = _kategorie_id(con, kategorie)
    cur = con.execute("INSERT INTO regeln (muster, feld, kategorie_id, konto_id) VALUES (?,?,?,?)",
                      (muster, feld, kat, konto))
    con.commit()
    return {"regel_id": cur.lastrowid, "angewendet": regeln_anwenden(con)["gesetzt"]}


def regeln_anwenden(con):
    """Alle Regeln auf noch unkategorisierte Bankumsätze anwenden (Teilstring, ohne Groß-/Kleinschreibung)."""
    import datetime as dt
    jetzt = dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")
    gesetzt = 0
    for r in con.execute("SELECT * FROM regeln ORDER BY prioritaet, id").fetchall():
        muster = r["muster"].lower()
        kat_r, anz_r = _haupt_und_anzeige(con, r["kategorie_id"])
        if "anzeige_id" in r.keys() and r["anzeige_id"]:     # Regel mit eigener sichtbarer Kategorie
            anz_r = r["anzeige_id"]
        betrag_r = r["betrag"] if "betrag" in r.keys() else None   # optional: nur dieser Betrag (± 0,005)
        treffer = []
        for b in con.execute("""SELECT id, konto_id, betrag, gegenpartei, verwendungszweck FROM buchungen
                                WHERE quelle='bank' AND kategorie_id IS NULL""").fetchall():
            if r["konto_id"] and b["konto_id"] != r["konto_id"]:
                continue
            if betrag_r is not None and abs(abs(b["betrag"]) - betrag_r) > 0.005:
                continue
            ziele = []
            if r["feld"] in ("gegenpartei", "beide"):
                ziele.append((b["gegenpartei"] or "").lower())
            if r["feld"] in ("verwendungszweck", "beide"):
                ziele.append((b["verwendungszweck"] or "").lower())
            if any(muster in z for z in ziele):
                treffer.append((kat_r, jetzt, b["id"]))
        con.executemany("UPDATE buchungen SET kategorie_id=?, kategorie_quelle='regel', geaendert_am=? WHERE id=?",
                        treffer)
        if anz_r and treffer:
            con.executemany("UPDATE buchungen SET anzeige_id=? WHERE id=?", [(anz_r, t[2]) for t in treffer])
        gesetzt += len(treffer)
    con.commit()
    offen_n = con.execute("SELECT COUNT(*) FROM buchungen WHERE quelle='bank' AND kategorie_id IS NULL").fetchone()[0]
    return {"gesetzt": gesetzt, "offen": offen_n}


def offen(con, anzahl=30):
    n = con.execute("SELECT COUNT(*) FROM buchungen WHERE quelle='bank' AND kategorie_id IS NULL").fetchone()[0]
    liste = [dict(r) for r in con.execute(
        """SELECT b.id, b.datum, k.name AS konto, b.betrag, b.gegenpartei, b.verwendungszweck
           FROM buchungen b JOIN konten k ON k.id=b.konto_id
           WHERE b.quelle='bank' AND b.kategorie_id IS NULL
           ORDER BY b.datum DESC, b.id DESC LIMIT ?""", (anzahl,))]
    return {"n": n, "liste": liste}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
