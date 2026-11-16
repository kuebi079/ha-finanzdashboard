"""Finanzen: Positionen der Fach-Tabellen, die sich automatisch aus den Bankumsätzen füllen.

Ablage in HA: /config/finanzen/finanzen_automatik.py
Die Werte gelten nur für Monate bis einschließlich heute (und nur, wenn der Monat von den Bankumsätzen vollständig
abgedeckt ist).  Der Plan dieser Monate wird ohnehin nicht mehr verändert, die Ist-Werte stammen weiter aus den
Buchungen: es gibt keine Doppelzählung.  Folgemonate bleiben, wie von Hand eingetragen.
"""
import calendar
import datetime as dt
import sqlite3

# (Tabelle, Position) -> Muster in der Gegenpartei
AUTOMATIK = {}   # Beispiel: {("sparen_invest", "Notgroschen"): "kleingeld plus"}


def nachfuehren(con, heute=None):
    heute = heute or dt.date.today()
    start = con.execute("SELECT MIN(b.datum) FROM buchungen b JOIN konten k ON k.id=b.konto_id "
                        "WHERE b.quelle='bank' AND k.typ NOT IN ('bargeld','karte')").fetchone()[0]
    if not start:
        return {"geaendert": []}
    start = dt.date.fromisoformat(start)
    geaendert = []
    for (tid, name), muster in AUTOMATIK.items():
        z = con.execute("SELECT id FROM fach_zeilen WHERE tabelle_id=? AND name=? AND aktiv=1", (tid, name)).fetchone()
        if not z:
            continue
        for m in range(1, heute.month + 1):
            erster = dt.date(heute.year, m, 1)
            if erster < start:
                continue
            letzter = erster.replace(day=calendar.monthrange(heute.year, m)[1])
            s = con.execute(
                """SELECT COALESCE(SUM(b.betrag), 0) FROM buchungen b
                   WHERE b.quelle='bank' AND b.datum BETWEEN ? AND ? AND lower(COALESCE(b.gegenpartei,'')) LIKE ?""",
                (erster.isoformat(), letzter.isoformat(), f"%{muster}%")).fetchone()[0]
            neu = round(-s, 2)
            alt = con.execute("SELECT betrag FROM fach_werte WHERE zeile_id=? AND jahr=? AND monat=?",
                              (z[0], heute.year, m)).fetchone()
            if alt is None or abs(alt[0] - neu) > 0.004:
                con.execute("INSERT OR REPLACE INTO fach_werte VALUES (?,?,?,?)", (z[0], heute.year, m, neu))
                geaendert.append({"position": name, "monat": f"{heute.year}-{m:02d}",
                                  "alt": alt[0] if alt else None, "neu": neu})
    con.commit()
    return {"geaendert": geaendert}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
