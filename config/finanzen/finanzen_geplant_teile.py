"""Finanzen: „Aufteilen“ bei Vormerkungen (z. B. Einkauf 83,60 € = 33,60 € Lebensmittel + 50,00 € Bargeld an der Kasse).

Ablage in HA: /config/finanzen/finanzen_geplant_teile.py   ·   Dienste: /config/pyscript/finanzen_geplant_teile.py

Bedienung wie bei gebuchten Umsätzen (finanzen_aufteilen): „Teil abtrennen“ mit Betrag und Kategorie, Rest bleibt in der
Kategorie der Vormerkung, „Aufteilung aufheben“.

Die Vormerkung selbst bleibt unverändert und ganz stehen (Betrag, Konto, Datum), denn nur so findet der Abgleich später den EINEN
Bankumsatz. Die Teile werden bei der Vormerkung gemerkt (Tabellen geplant_aufteilung und geplant_aufteilung_teil):
  1. Ein Teil mit Kategorie Bargeld entfernt sofort eine doppelte Vormerkung „Bargeldauszahlung“ gleichen Betrags (aus dem Einbuchen
     des Bargelds). Wird das Bargeld erst danach eingebucht, legt finanzen_gegenkonto.bargeld_einbuchen diese Vormerkung gar nicht an
     (offen_fuer_betrag).
  2. Sobald der Bankumsatz da ist (der Abgleich hat die Vormerkung entfernt), teilt abarbeiten() ihn mit finanzen_aufteilen.abtrennen
     genau so auf. E&A und Statistik stimmen dann. Fehlt dem Bankumsatz noch die Kategorie, wird es beim nächsten Durchlauf erneut versucht.
"""
import datetime as dt
import importlib.util
import json
import os
import re
import sqlite3

TEXT_VORMERKUNG = "Bargeldauszahlung"      # wie finanzen_gegenkonto.TEXT_VORMERKUNG
BARGELD_KAT = "bargeld"
VORMERKUNG_TAGE = 14                       # so weit darf die doppelte Vormerkung vom Einkauf entfernt sein
SUCHTAGE_VORHER = 3                        # Bankumsatz: so viele Tage vor / nach dem Termin der Vormerkung
SUCHTAGE_NACHHER = 10
VERFALL_TAGE = 21                          # ohne Bankumsatz so lange nach dem Termin: Aufteilung verfällt

DDL = ("""CREATE TABLE IF NOT EXISTS geplant_aufteilung (
    geplant_id INTEGER PRIMARY KEY,
    konto_id TEXT NOT NULL,
    datum TEXT NOT NULL,
    betrag REAL NOT NULL,          -- Betrag der Vormerkung (negativ)
    text TEXT,
    erstellt_am TEXT NOT NULL,
    bank_id INTEGER,               -- gesetzt, sobald der Bankumsatz aufgeteilt ist
    ergebnis TEXT,
    erledigt_am TEXT
)""", """CREATE TABLE IF NOT EXISTS geplant_aufteilung_teil (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    geplant_id INTEGER NOT NULL,
    kategorie_id TEXT NOT NULL,
    betrag REAL NOT NULL           -- positiv
)""")


class TeileFehler(ValueError):
    pass


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _tabelle(con):
    for d in DDL:
        con.execute(d)


def _lade(name):
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), name)
    spec = importlib.util.spec_from_file_location(name[:-3] + "_gt", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _betrag(wert):
    """Positiver Betrag mit höchstens zwei Nachkommastellen (12 · 12,5 · 12.50 · 1.234,56)."""
    fehler = TeileFehler(f"Ungültiger Betrag: {wert} (positiv, höchstens zwei Nachkommastellen)")
    if isinstance(wert, bool):
        raise fehler
    if isinstance(wert, (int, float)):
        if wert != wert or wert < 0 or abs(round(wert, 2) - wert) > 1e-9:
            raise fehler
        b = round(float(wert), 2)
    else:
        s = re.sub(r"[\s€]", "", str(wert if wert is not None else ""))
        if re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+,\d{1,2}", s):
            s = s.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d+([.,]\d{1,2})?", s):
            s = s.replace(",", ".")
        else:
            raise fehler
        b = round(float(s), 2)
    if b < 0.01:
        raise TeileFehler("Der Teil muss größer als 0,00 € sein")
    return b


def _eur(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _cent(x):
    return int(round(abs(x) * 100))


def _id(wert):
    try:
        return int(float(wert))
    except (TypeError, ValueError):
        raise TeileFehler(f"Ungültige Nummer: {wert}")


def _vormerkung(con, geplant_id):
    g = con.execute("SELECT * FROM geplant WHERE id=?", (_id(geplant_id),)).fetchone()
    if not g:
        raise TeileFehler("Die Vormerkung existiert nicht mehr (schon vom Bankumsatz erledigt oder gelöscht)")
    return g


def aufteilbar(con, g):
    """Einmalige Ausgabe auf Giro- oder Gemeinschaftskonto (Kleingeld-Plus-Vormerkungen ausgenommen)."""
    if g["wiederholung"] or g["betrag"] >= 0:
        return False
    if "kleingeldplus" in re.sub(r"[^a-z0-9]", "", (g["text"] or "").lower()):
        return False
    typ = con.execute("SELECT typ FROM konten WHERE id=?", (g["konto_id"],)).fetchone()
    return bool(typ) and typ["typ"] in ("giro", "gemeinschaft")


def teile(con, geplant_id):
    """Teile einer Vormerkung für die Anzeige: abgetrennte in Reihenfolge, Rest zuletzt ([] = nicht aufgeteilt).
    Jeder Teil {betrag (positiv), kat, name, rest}."""
    _tabelle(con)
    gid = _id(geplant_id)
    zeilen = con.execute("""SELECT t.kategorie_id, t.betrag, c.name FROM geplant_aufteilung_teil t
                            LEFT JOIN kategorien c ON c.id=t.kategorie_id WHERE t.geplant_id=? ORDER BY t.id""", (gid,)).fetchall()
    g = con.execute("SELECT betrag, kategorie_id FROM geplant WHERE id=?", (gid,)).fetchone()
    if not zeilen or not g:
        return []
    out = [{"betrag": round(z["betrag"], 2), "kat": z["kategorie_id"], "name": z["name"] or z["kategorie_id"], "rest": False} for z in zeilen]
    rest = (_cent(g["betrag"]) - sum(_cent(z["betrag"]) for z in zeilen)) / 100
    rk = g["kategorie_id"]
    name = (con.execute("SELECT name FROM kategorien WHERE id=?", (rk,)).fetchone() or {"name": None})["name"] if rk else None
    out.append({"betrag": round(rest, 2), "kat": rk or "", "name": name or "Rest", "rest": True})
    return out


def alle(con):
    """{geplant_id: Teile} aller offenen Aufteilungen (für Umsatzliste und Tabelle „Geplant & vorgemerkt“)."""
    _tabelle(con)
    ids = [r[0] for r in con.execute("SELECT geplant_id FROM geplant_aufteilung WHERE bank_id IS NULL AND erledigt_am IS NULL")]
    return {i: teile(con, i) for i in ids}


def abtrennen(con, geplant_id, betrag, kategorie):
    """Teil mit eigener Kategorie von der Vormerkung abtrennen; der Rest bleibt in der Kategorie der Vormerkung."""
    _tabelle(con)
    g = _vormerkung(con, geplant_id)
    if not aufteilbar(con, g):
        raise TeileFehler("Aufteilen geht nur bei einmaligen Ausgaben auf Giro- oder Gemeinschaftskonto")
    kat = (con.execute("SELECT id, name, gruppe FROM kategorien WHERE id=?", (kategorie,)).fetchone()
           or con.execute("SELECT id, name, gruppe FROM kategorien WHERE name=? ORDER BY id LIMIT 1", (kategorie,)).fetchone())
    if not kat:
        raise TeileFehler(f"Unbekannte Kategorie: {kategorie}")
    if kat["gruppe"] == "umbuchung":
        raise TeileFehler("Ein Teil kann keine Umbuchung sein")
    if kat["gruppe"] == "einnahme":
        raise TeileFehler(f"„{kat['name']}“ ist eine Einnahme-Kategorie; eine Ausgabe lässt sich so nicht aufteilen")
    if g["kategorie_id"] and kat["id"] == g["kategorie_id"]:
        raise TeileFehler(f"„{kat['name']}“ ist schon die Kategorie des Rests")
    b = _betrag(betrag)
    schon = con.execute("SELECT betrag FROM geplant_aufteilung_teil WHERE geplant_id=?", (g["id"],)).fetchall()
    rest_c = _cent(g["betrag"]) - sum(_cent(x["betrag"]) for x in schon)
    if _cent(b) >= rest_c:
        raise TeileFehler(f"Der Teil muss kleiner als der Rest sein ({_eur(rest_c / 100)})")
    con.execute("""INSERT INTO geplant_aufteilung (geplant_id, konto_id, datum, betrag, text, erstellt_am) VALUES (?,?,?,?,?,?)
                   ON CONFLICT(geplant_id) DO UPDATE SET datum=excluded.datum, betrag=excluded.betrag, text=excluded.text""",
                (g["id"], g["konto_id"], g["datum"], g["betrag"], g["text"], _jetzt()))
    con.execute("INSERT INTO geplant_aufteilung_teil (geplant_id, kategorie_id, betrag) VALUES (?,?,?)", (g["id"], kat["id"], b))
    vormerkung = False
    if kat["id"] == BARGELD_KAT:      # doppelte Vormerkung „Bargeldauszahlung“ (aus dem Einbuchen des Bargelds) entfällt
        v = con.execute("""SELECT id FROM geplant WHERE konto_id=? AND text=? AND wiederholung=0 AND id<>?
                             AND ABS(betrag + ?) < 0.005 AND ABS(julianday(datum) - julianday(?)) <= ?
                           ORDER BY ABS(julianday(datum) - julianday(?)), id LIMIT 1""",
                        (g["konto_id"], TEXT_VORMERKUNG, g["id"], b, g["datum"], VORMERKUNG_TAGE, g["datum"])).fetchone()
        if v:
            con.execute("DELETE FROM geplant WHERE id=?", (v["id"],))
            vormerkung = True
    con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?, 'geplant_aufteilen', 'geplant', ?, NULL, ?)",
                (_jetzt(), str(g["id"]), json.dumps({"kategorie": kat["id"], "betrag": b, "vormerkung_entfernt": vormerkung}, ensure_ascii=False)))
    con.commit()
    return {"id": g["id"], "teile": teile(con, g["id"]), "vormerkung_entfernt": vormerkung}


def aufheben(con, geplant_id):
    """Alle Teile der Vormerkung entfernen (eine entfernte Vormerkung „Bargeldauszahlung“ kommt nicht zurück)."""
    _tabelle(con)
    gid = _id(geplant_id)
    n = con.execute("DELETE FROM geplant_aufteilung_teil WHERE geplant_id=?", (gid,)).rowcount
    con.execute("DELETE FROM geplant_aufteilung WHERE geplant_id=? AND bank_id IS NULL", (gid,))
    if not n:
        raise TeileFehler("Die Vormerkung ist nicht aufgeteilt")
    con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?, 'geplant_aufteilung_aufheben', 'geplant', ?, NULL, ?)",
                (_jetzt(), str(gid), json.dumps({"entfernt": n})))
    con.commit()
    return {"id": gid, "entfernt": n}


def offen_fuer_betrag(con, konto_id, betrag):
    """Offene Vormerkung auf dem Konto mit einem Bargeld-Teil in dieser Höhe (positiv)? Dann braucht das eingebuchte Bargeld keine
    eigene Vormerkung „Bargeldauszahlung“ (gebraucht von finanzen_gegenkonto.bargeld_einbuchen). {id, datum} oder None."""
    _tabelle(con)
    r = con.execute("""SELECT g.id, g.datum FROM geplant_aufteilung a JOIN geplant g ON g.id=a.geplant_id
                       JOIN geplant_aufteilung_teil t ON t.geplant_id=a.geplant_id
                       WHERE a.bank_id IS NULL AND a.erledigt_am IS NULL AND g.konto_id=? AND t.kategorie_id=?
                         AND ABS(t.betrag - ?) < 0.005 ORDER BY g.datum, g.id LIMIT 1""",
                    (konto_id, BARGELD_KAT, abs(betrag))).fetchone()
    return {"id": r["id"], "datum": r["datum"]} if r else None


def abarbeiten(con, heute=None):
    """Offene Aufteilungen abarbeiten: ist der Bankumsatz da, wird er aufgeteilt. Rückgabe Liste der Ergebnisse."""
    _tabelle(con)
    heute = heute or dt.date.today()
    ergebnis = []
    offene = con.execute("SELECT * FROM geplant_aufteilung WHERE bank_id IS NULL AND erledigt_am IS NULL ORDER BY geplant_id").fetchall()
    if not offene:
        return ergebnis
    aufteilen = _lade("finanzen_aufteilen.py")
    aufteilen._schema(con)                      # Spalte teil_von sicherstellen
    benutzt = {r[0] for r in con.execute("SELECT bank_id FROM geplant_aufteilung WHERE bank_id IS NOT NULL")}
    for o in offene:
        g = con.execute("SELECT datum, betrag FROM geplant WHERE id=?", (o["geplant_id"],)).fetchone()
        if g:                                   # Vormerkung noch da: Datum/Betrag nachführen, kein Bankumsatz erwartet
            con.execute("UPDATE geplant_aufteilung SET datum=?, betrag=? WHERE geplant_id=?", (g["datum"], g["betrag"], o["geplant_id"]))
            continue
        d = dt.date.fromisoformat(o["datum"][:10])
        kandidaten = [b for b in con.execute(
            """SELECT id, kategorie_id, datum FROM buchungen WHERE quelle='bank' AND konto_id=? AND teil_von IS NULL
               AND datum BETWEEN ? AND ? AND ABS(betrag - ?) < 0.005 ORDER BY ABS(julianday(datum) - julianday(?)), id""",
            (o["konto_id"], (d - dt.timedelta(days=SUCHTAGE_VORHER)).isoformat(),
             (d + dt.timedelta(days=SUCHTAGE_NACHHER)).isoformat(), o["betrag"], o["datum"])).fetchall() if b["id"] not in benutzt]
        if not kandidaten:
            if (heute - d).days > VERFALL_TAGE:
                con.execute("UPDATE geplant_aufteilung SET erledigt_am=?, ergebnis='verfallen' WHERE geplant_id=?", (_jetzt(), o["geplant_id"]))
                ergebnis.append({"geplant_id": o["geplant_id"], "ergebnis": "verfallen"})
            continue
        b = kandidaten[0]
        if not b["kategorie_id"]:
            ergebnis.append({"geplant_id": o["geplant_id"], "ergebnis": "wartet", "grund": "Bankumsatz hat noch keine Kategorie"})
            continue                            # später erneut
        con.commit()                            # abtrennen startet seine eigene Transaktion
        fehler = []
        for t in con.execute("SELECT kategorie_id, betrag FROM geplant_aufteilung_teil WHERE geplant_id=? ORDER BY id", (o["geplant_id"],)).fetchall():
            try:
                aufteilen.abtrennen(con, b["id"], t["betrag"], t["kategorie_id"])
            except aufteilen.AufteilenFehler as err:
                fehler.append(f"{_eur(t['betrag'])} {t['kategorie_id']}: {err}")
        erg = "aufgeteilt" if not fehler else "teilweise: " + "; ".join(fehler)
        con.execute("UPDATE geplant_aufteilung SET bank_id=?, erledigt_am=?, ergebnis=? WHERE geplant_id=?",
                    (b["id"], _jetzt(), erg, o["geplant_id"]))
        con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?, 'geplant_aufteilung_angewendet', 'buchungen', ?, NULL, ?)",
                    (_jetzt(), str(b["id"]), json.dumps({"geplant": o["geplant_id"], "ergebnis": erg}, ensure_ascii=False)))
        con.commit()
        benutzt.add(b["id"])
        ergebnis.append({"geplant_id": o["geplant_id"], "bank_id": b["id"], "ergebnis": erg})
    con.commit()
    return ergebnis


def ausfuehren(db_pfad, name, *args, **kwargs):
    if name not in ("abtrennen", "aufheben", "teile", "alle", "abarbeiten", "offen_fuer_betrag"):
        raise ValueError(f"Unbekannte Funktion: {name}")
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
