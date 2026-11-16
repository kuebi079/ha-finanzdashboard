"""Finanzen: Klarna-Übersicht (ohne Bankanbindung) – Historie, Abgleich mit dem Girokonto, neue Käufe/Raten.

Ablage: /config/finanzen/finanzen_klarna.py   (geladen von pyscript/finanzen_klarna.py)
Klarna-Umsätze stehen in der Tabelle `klarna` (Import aus der Klarna-Zahlungshistorie).
Neue Käufe/Raten erzeugen zukünftige manuelle Buchungen auf dem Girokonto (Tagesvorschau).
"""
import calendar
import datetime as dt
import importlib.util
import os
import sqlite3

GIRO = "giro"


class KlarnaFehler(ValueError):
    pass


def _bank():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_bank.py")
    spec = importlib.util.spec_from_file_location("finanzen_bank_kl", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS klarna (
        id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT NOT NULL, haendler TEXT NOT NULL, betrag REAL NOT NULL,
        rate_nr INTEGER, rate_ges INTEGER, gesamt REAL, status TEXT NOT NULL DEFAULT 'bezahlt',
        buchung_ids TEXT, erstellt_am TEXT, UNIQUE(datum, haendler, betrag))""")
    con.commit()


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _monat_plus(d, n):
    m = d.month - 1 + n
    j, mo = d.year + m // 12, m % 12 + 1
    return dt.date(j, mo, min(d.day, calendar.monthrange(j, mo)[1]))


def importieren(con, daten):
    """daten: Liste von {d, h, b, n, g, s} (Datum, Händler, Betrag, Rate n, von g, Gesamtbetrag s)."""
    _schema(con)
    neu = 0
    for x in daten:
        cur = con.execute(
            "INSERT OR IGNORE INTO klarna (datum, haendler, betrag, rate_nr, rate_ges, gesamt, status, erstellt_am) "
            "VALUES (?,?,?,?,?,?, 'bezahlt', ?)",
            (x["d"], x["h"], float(x["b"]), x.get("n"), x.get("g"), x.get("s"), _jetzt()))
        neu += cur.rowcount
    con.commit()
    return {"neu": neu, "gesamt": con.execute("SELECT COUNT(*) FROM klarna").fetchone()[0]}


def hinzufuegen(con, haendler, gesamt, erste_faelligkeit, raten=1, heute=None):
    """Neuer Klarna-Kauf: erzeugt `raten` monatliche Buchungen ab erster Fälligkeit auf dem Girokonto."""
    _schema(con)
    heute = heute or dt.date.today()
    haendler = (haendler or "").strip()
    if not haendler:
        raise KlarnaFehler("Bitte einen Händler eintragen")
    gesamt = abs(round(float(gesamt), 2))
    if gesamt <= 0:
        raise KlarnaFehler("Bitte einen Betrag größer 0 eintragen")
    raten = max(1, min(48, int(float(raten or 1))))
    start = dt.date.fromisoformat(str(erste_faelligkeit)[:10])
    rate = round(gesamt / raten, 2)
    b = _bank()
    kat = b._regel_kategorie(con, GIRO, haendler, None)
    ids = []
    for i in range(raten):
        tag = _monat_plus(start, i)
        betrag = rate if i < raten - 1 else round(gesamt - rate * (raten - 1), 2)
        text = "Klarna" if raten == 1 else f"Klarna Rate {i + 1}/{raten}"
        cur = con.execute(
            """INSERT INTO buchungen (datum, valuta, konto_id, betrag, gegenpartei, verwendungszweck,
                   kategorie_id, kategorie_quelle, quelle, bank_tx_id, erstellt_am)
               VALUES (?,NULL,?,?,?,?,?,?, 'manuell', NULL, ?)""",
            (tag.isoformat(), GIRO, -betrag, f"Klarna: {haendler}", text, kat, "regel" if kat else None, _jetzt()))
        ids.append(cur.lastrowid)
    cur = con.execute(
        "INSERT OR REPLACE INTO klarna (datum, haendler, betrag, rate_nr, rate_ges, gesamt, status, buchung_ids, "
        "erstellt_am) VALUES (?,?,?,?,?,?, 'geplant', ?, ?)",
        (start.isoformat(), haendler, gesamt, 1 if raten > 1 else None, raten if raten > 1 else None, gesamt,
         ",".join(map(str, ids)), _jetzt()))
    con.commit()
    return {"id": cur.lastrowid, "buchungen": len(ids), "erste": start.isoformat(), "tage_bis": (start - heute).days}


def entfernen(con, kid, heute=None):
    """Geplanten Klarna-Eintrag samt zukünftiger Buchungen löschen (nur Status 'geplant')."""
    _schema(con)
    heute = heute or dt.date.today()
    z = con.execute("SELECT * FROM klarna WHERE id=?", (kid,)).fetchone()
    if not z:
        raise KlarnaFehler(f"Klarna-Eintrag {kid} nicht gefunden")
    if z["status"] != "geplant":
        raise KlarnaFehler("Nur selbst geplante Einträge lassen sich entfernen (bezahlte Historie bleibt)")
    for i in [int(x) for x in (z["buchung_ids"] or "").split(",") if x]:
        con.execute("DELETE FROM buchungen WHERE id=? AND quelle='manuell' AND datum>=?", (i, heute.isoformat()))
    con.execute("DELETE FROM klarna WHERE id=?", (kid,))
    con.commit()
    return {"entfernt": kid}


def tage_bis(con, kid, heute=None):
    heute = heute or dt.date.today()
    z = con.execute("SELECT buchung_ids FROM klarna WHERE id=?", (kid,)).fetchone()
    ids = [int(x) for x in ((z["buchung_ids"] if z else "") or "").split(",") if x]
    if not ids:
        raise KlarnaFehler("Zu diesem Eintrag gibt es keine Folgebuchung")
    r = con.execute(f"SELECT MIN(datum) FROM buchungen WHERE id IN ({','.join('?' * len(ids))}) AND datum>=?",
                    ids + [heute.isoformat()]).fetchone()[0]
    if not r:
        raise KlarnaFehler("Keine offene Folgebuchung mehr (vermutlich bereits abgebucht)")
    return (dt.date.fromisoformat(r) - heute).days


def liste(con, heute=None):
    _schema(con)
    heute = heute or dt.date.today()
    giro = [dict(r) for r in con.execute(
        "SELECT datum, betrag FROM buchungen WHERE konto_id=? AND quelle='bank' AND lower(gegenpartei) LIKE 'klarna%'",
        (GIRO,))]
    benutzt = set()
    zeilen, monate = [], {}
    for z in con.execute("SELECT * FROM klarna ORDER BY datum DESC, id DESC"):
        gebucht = None
        if z["status"] == "bezahlt":
            gebucht = False
            for i, g in enumerate(giro):
                if i in benutzt or abs(g["betrag"] + z["betrag"]) > 0.005:
                    continue
                d = abs((dt.date.fromisoformat(g["datum"]) - dt.date.fromisoformat(z["datum"])).days)
                if d <= 5:
                    benutzt.add(i)
                    gebucht = True
                    break
            monate[z["datum"][:7]] = round(monate.get(z["datum"][:7], 0) + z["betrag"], 2)
        faellig = None
        if z["buchung_ids"]:
            ids = [int(x) for x in z["buchung_ids"].split(",") if x]
            faellig = con.execute(
                f"SELECT MIN(datum) FROM buchungen WHERE id IN ({','.join('?' * len(ids))}) AND datum>=?",
                ids + [heute.isoformat()]).fetchone()[0]
        zeilen.append({"id": z["id"], "d": z["datum"], "t": z["haendler"], "b": z["betrag"],
                       "r": f"{z['rate_nr']}/{z['rate_ges']}" if z["rate_ges"] else "", "s": z["gesamt"],
                       "st": z["status"], "g": gebucht, "f": faellig})
    geplant = sum(1 for z in zeilen if z["st"] == "geplant")
    return {"zeilen": zeilen, "monate": monate, "geplant": geplant}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
