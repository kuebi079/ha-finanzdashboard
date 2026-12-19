"""Finanzen: Gegenkonten für Bargeld und Kreditkarte.

Ablage in HA: /config/finanzen/finanzen_gegenkonto.py   ·   Dienste: /config/pyscript/finanzen_gegenkonto.py

1. Bargeld einbuchen (Herkunft Girokonto): Zugang auf dem Bargeldkonto als Umbuchung (zählt nicht in Statistik;
   Bargeldbuchungen zählen ohnehin nie in E&A) plus Vormerkung „Bargeldauszahlung“ auf dem Girokonto 2 Bankarbeitstage
   später (Wochenende und Bankfeiertage übersprungen, siehe finanzen_bankkalender.py). Die Abhebung behält auf dem Girokonto ihre Kategorie (Bargeld) und zählt so weiter in E&A.
   Steht die Abhebung schon auf dem Girokonto, wird nichts vorgemerkt (der Abgleich fände sie nicht mehr).
2. Kreditkarte (Stand wird von Hand gesetzt): Kommt die Abrechnung vom Girokonto, steigt der Kartenstand um genau
   diesen Betrag. Jede Abbuchung zählt nur einmal; wurde der Stand ab dem Abbuchungstag schon selbst gesetzt,
   bleibt er unverändert.
"""
import datetime as dt
import importlib.util
import json
import os
import re
import sqlite3

# ANPASSEN: Girokonto (Gegenkonto für Bargeld und Kartenabrechnung); fehlt es, gilt das erste Konto vom Typ giro
GIRO = "girokonto"
# ANPASSEN: Kartenkonto -> Stichworte, die alle in Gegenpartei + Verwendungszweck der Abbuchung stehen müssen
# Beispiel: KARTEN = {"kreditkarte": ("musterbank", "kartenabrechnung")}   (leer = Kartenabrechnung aus)
KARTEN = {}
# ANPASSEN: Abrechnungen vor diesem Tag wurden von Hand erledigt und werden nie angefasst
KARTE_AB = "2026-11-01"
WERKTAGE = 2
SUCHTAGE = 10           # so lange nach dem Einbuchungstag gilt eine Abhebung als „schon da“
SUCHTAGE_VORHER = 3     # … und so lange davor (Abhebung am Freitag, eingebucht am Samstag)
TEXT_VORMERKUNG = "Bargeldauszahlung"

DDL = """CREATE TABLE IF NOT EXISTS gegenkonto_erledigt (
    bank_id INTEGER PRIMARY KEY,
    art TEXT NOT NULL,
    ergebnis TEXT,
    zeit TEXT NOT NULL
)"""


class GegenkontoFehler(ValueError):
    pass


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _datum(wert):
    if isinstance(wert, dt.date):
        return wert
    try:
        return dt.date.fromisoformat(str(wert)[:10]) if wert and re.match(r"^\d{4}-\d{2}-\d{2}", str(wert)) else None
    except ValueError:
        return None


def _betrag(wert):
    try:
        b = abs(round(float(str(wert).strip().replace(" ", "").replace("€", "").replace(",", ".")), 2))
    except (TypeError, ValueError):
        raise GegenkontoFehler(f"Ungültiger Betrag: {wert}")
    if b != b or b in (float("inf"),) or b == 0:
        raise GegenkontoFehler("Betrag darf nicht 0 sein" if b == 0 else f"Ungültiger Betrag: {wert}")
    return b


def werktage_plus(datum, n):
    """Datum plus n Bankarbeitstage (Mo–Fr ohne Bankfeiertage), das Ergebnis ist selbst ein Bankarbeitstag."""
    try:
        bk = _bankkal()
    except (OSError, SyntaxError, ImportError):   # Datei fehlt oder ist kaputt: wie früher nur Mo–Fr, Einbuchen soll nicht scheitern
        d = datum
        while n > 0:
            d += dt.timedelta(days=1)
            if d.weekday() < 5:
                n -= 1
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        return d
    return bk.naechster_bankarbeitstag(bk.bankarbeitstage_plus(datum, n))


_BANKKAL = []


def _bankkal():
    """Bankkalender (Wochenende und Bankfeiertage rücken auf den nächsten Bankarbeitstag)."""
    if not _BANKKAL:   # einmal laden, nicht bei jedem Aufruf
        pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_bankkalender.py")
        spec = importlib.util.spec_from_file_location("finanzen_bankkalender_gegenkonto", pfad)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _BANKKAL.append(mod)
    return _BANKKAL[0]


def _geplant_teile():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_geplant_teile.py")
    spec = importlib.util.spec_from_file_location("finanzen_geplant_teile_gk", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tabelle(con):
    con.execute(DDL)


def _giro(con):
    if con.execute("SELECT 1 FROM konten WHERE id=?", (GIRO,)).fetchone():
        return GIRO
    r = con.execute("SELECT id FROM konten WHERE typ='giro' ORDER BY sortierung, id LIMIT 1").fetchone()
    if not r:
        raise GegenkontoFehler("Es gibt kein Girokonto")
    return r[0]


def _erledigt(con):
    return {r[0] for r in con.execute("SELECT bank_id FROM gegenkonto_erledigt")}


def _protokoll(con, aktion, tabelle, schluessel, neu):
    con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?,?,?,?,NULL,?)",
                (_jetzt(), aktion, tabelle, str(schluessel), json.dumps(neu, ensure_ascii=False, default=str)))


def bargeld_konten(con):
    """Namen der Bargeldkonten (für die Auswahl „Herkunft“ in der Erfassen-Maske)."""
    return [r["name"] for r in con.execute("SELECT name FROM konten WHERE typ='bargeld' AND COALESCE(aktiv,1)=1 ORDER BY sortierung, name")]


def bargeld_einbuchen(con, datum, betrag, text=None, konto=None, heute=None):
    """Bargeld vom Girokonto einbuchen. Rückgabe {buchung, vormerkung: {id, datum}|None, abhebung: Datum|None}."""
    _tabelle(con)
    heute = heute or dt.date.today()
    d = _datum(datum)
    if not d:
        raise GegenkontoFehler(f"Ungültiges Datum: {datum}")
    b = _betrag(betrag)
    sql = "SELECT id, name FROM konten WHERE typ='bargeld'" + (" AND (id=? OR name=?)" if konto else "") + " ORDER BY sortierung, id LIMIT 1"
    bar = con.execute(sql, (konto, konto) if konto else ()).fetchone()
    if not bar:
        raise GegenkontoFehler(f"{konto} ist kein Bargeldkonto" if konto else "Es gibt kein Bargeldkonto")
    text = " ".join((text or "").split()) or None
    giro = _giro(con)
    try:
        cur = con.execute(
            """INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck, kategorie_id,
                   kategorie_quelle, quelle, erstellt_am) VALUES (?,?,?, 'Girokonto', ?, 'umbuchung', 'manuell', 'manuell', ?)""",
            (d.isoformat(), bar["id"], b, text or "Bargeld vom Girokonto", _jetzt()))
        buchung = cur.lastrowid
        _protokoll(con, "bargeld_einbuchen", "buchungen", buchung, {"datum": d.isoformat(), "konto": bar["id"], "betrag": b})
        schon = _erledigt(con)
        # Offene Vormerkungen gleichen Betrags warten auf „ihre“ Abhebung: so viele Treffer gehören nicht uns
        offen = con.execute("SELECT COUNT(*) FROM geplant WHERE konto_id=? AND text=? AND wiederholung=0 AND ABS(betrag + ?) < 0.005",
                            (giro, TEXT_VORMERKUNG, b)).fetchone()[0]
        abhebung = None
        for r in con.execute(
                """SELECT id, datum, gegenpartei, verwendungszweck FROM buchungen
                   WHERE quelle='bank' AND konto_id=? AND datum BETWEEN ? AND ? AND ABS(betrag + ?) < 0.005
                   ORDER BY datum, id""",
                (giro, (d - dt.timedelta(days=SUCHTAGE_VORHER)).isoformat(),
                 (d + dt.timedelta(days=SUCHTAGE)).isoformat(), b)).fetchall():
            if r["id"] in schon or "bargeld" not in _norm(f"{r['gegenpartei']} {r['verwendungszweck']}"):
                continue
            if offen:
                offen -= 1
                continue
            abhebung = r
            break
        vormerkung = None
        in_vormerkung = None
        if not abhebung:     # steckt das Bargeld schon als Bargeld-Teil in einer aufgeteilten Vormerkung (z. B. Einkauf an der Kasse)?
            try:
                in_vormerkung = _geplant_teile().offen_fuer_betrag(con, giro, b)
            except Exception:
                in_vormerkung = None
        if in_vormerkung:
            pass             # dann keine zweite Vormerkung „Bargeldauszahlung“ (sonst doppelt)
        elif abhebung:
            con.execute("INSERT OR IGNORE INTO gegenkonto_erledigt VALUES (?, 'bargeld', ?, ?)", (abhebung["id"], f"buchung {buchung}", _jetzt()))
        else:
            ziel = werktage_plus(d, WERKTAGE)
            kat = con.execute("SELECT id FROM kategorien WHERE id='bargeld'").fetchone()
            cur = con.execute(
                "INSERT INTO geplant (konto_id, datum, betrag, text, kategorie_id, erstellt_am, wiederholung) VALUES (?,?,?,?,?,?,0)",
                (giro, ziel.isoformat(), -b, TEXT_VORMERKUNG, kat[0] if kat else None, _jetzt()))
            vormerkung = {"id": cur.lastrowid, "datum": ziel.isoformat()}
        summe = con.execute("SELECT COALESCE(SUM(betrag),0) FROM buchungen WHERE konto_id=? AND datum<=?",
                            (bar["id"], heute.isoformat())).fetchone()[0]
        con.execute("INSERT OR REPLACE INTO salden VALUES (?,?,?, 'manuell')", (bar["id"], heute.isoformat(), round(summe, 2)))
        con.commit()
    except Exception:
        con.rollback()
        raise
    return {"buchung": buchung, "konto": bar["name"], "betrag": b, "datum": d.isoformat(),
            "vormerkung": vormerkung, "in_vormerkung": in_vormerkung, "abhebung": abhebung["datum"] if abhebung else None}


def _stand_nach_import(con, karte, datum, bank_id):
    """Stand am selben Tag wie die Abbuchung: enthält er sie schon? Ja, wenn er nach dem Import der Abbuchung gesetzt
    wurde (Zeitpunkt aus dem Protokoll). Ohne Zeitpunkte gilt vorsichtshalber „ja“ (lieber nicht doppelt gutschreiben)."""
    importiert = con.execute("SELECT erstellt_am FROM buchungen WHERE id=?", (bank_id,)).fetchone()
    gesetzt = con.execute("""SELECT MAX(zeit) FROM protokoll WHERE aktion IN ('saldo_setzen','karte_abrechnen')
                             AND schluessel=?""", (f"{karte}/{datum}",)).fetchone()
    if not importiert or not importiert[0] or not gesetzt or not gesetzt[0]:
        return True
    return str(gesetzt[0]).replace("T", " ") >= str(importiert[0]).replace("T", " ")


def karte_abrechnen(con, heute=None):
    """Abrechnungen der Kreditkarten vom Girokonto auf den Kartenstand gutschreiben (jede nur einmal)."""
    _tabelle(con)
    heute = heute or dt.date.today()
    ergebnis = []
    if not any(con.execute("SELECT 1 FROM konten WHERE id=?", (k,)).fetchone() for k in KARTEN):
        return ergebnis
    giro = _giro(con)
    for karte, stichworte in KARTEN.items():
        if not con.execute("SELECT 1 FROM konten WHERE id=?", (karte,)).fetchone():
            continue
        schon = _erledigt(con)
        for r in con.execute(
                """SELECT id, datum, betrag, gegenpartei, verwendungszweck FROM buchungen
                   WHERE quelle='bank' AND konto_id=? AND betrag < 0 AND datum >= ? AND datum <= ? ORDER BY datum, id""",
                (giro, KARTE_AB, heute.isoformat())).fetchall():
            text = _norm(f"{r['gegenpartei']} {r['verwendungszweck']}")
            if r["id"] in schon or not all(_norm(s) in text for s in stichworte):
                continue
            stand = con.execute(
                """SELECT datum, saldo FROM salden WHERE konto_id=? AND quelle IN ('manuell','bank') AND datum<=?
                   ORDER BY datum DESC LIMIT 1""", (karte, heute.isoformat())).fetchone()
            eintrag = {"bank_id": r["id"], "karte": karte, "datum": r["datum"], "betrag": round(-r["betrag"], 2)}
            if not stand:
                eintrag["ergebnis"] = "ohne_stand"      # nicht merken: kommt später ein älterer Stand dazu, zählt sie noch
                ergebnis.append(eintrag)
                continue
            if stand["datum"] > r["datum"] or (stand["datum"] == r["datum"] and _stand_nach_import(con, karte, r["datum"], r["id"])):
                eintrag["ergebnis"] = "schon_gesetzt"
            else:
                neu = round(stand["saldo"] - r["betrag"], 2)
                con.execute("INSERT OR REPLACE INTO salden VALUES (?,?,?, 'manuell')", (karte, r["datum"], neu))
                _protokoll(con, "karte_abrechnen", "salden", f"{karte}/{r['datum']}", {"alt": stand["saldo"], "neu": neu})
                eintrag.update(ergebnis="gutgeschrieben", stand_alt=stand["saldo"], stand_neu=neu)
            con.execute("INSERT OR IGNORE INTO gegenkonto_erledigt VALUES (?, 'karte', ?, ?)", (r["id"], eintrag["ergebnis"], _jetzt()))
            ergebnis.append(eintrag)
    con.commit()
    return ergebnis


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
