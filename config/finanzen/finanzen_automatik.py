"""Finanzen: Positionen der Fach-Tabellen, die sich automatisch aus den Bankumsätzen füllen.

Ablage in HA: /config/finanzen/finanzen_automatik.py
Die Werte gelten nur für Monate bis einschließlich heute (und nur, wenn der Monat von den Bankumsätzen vollständig
abgedeckt ist).  Der Plan dieser Monate wird ohnehin nicht mehr verändert, die Ist-Werte stammen weiter aus den
Buchungen: es gibt keine Doppelzählung.  Folgemonate bleiben, wie von Hand eingetragen.

Jede Position summiert die Buchungen, deren Gegenpartei das Muster enthält.  Optional begrenzen "ab" und "bis" (ISO-Datum,
beide einschließlich) die Buchungen auf einen Zeitraum: So endet die alte Position am Tag vor dem Wechsel und die neue
beginnt am Wechseltag, ohne dass eine Buchung doppelt zählt.  Monate außerhalb des Zeitraums bleiben unberührt.
"""
import calendar
import datetime as dt
import sqlite3

# (Tabelle, Position) -> {"muster": Teilstring der Gegenpartei, "ab": erstes Datum, "bis": letztes Datum}
AUTOMATIK = {}
# Beispiele (Tabellen-ID, Position genau wie in der Tabelle):
#   einfach:         {("sparen_invest", "Notgroschen"): "kleingeld plus"}
#   mit Zeitraum:    {("sparen_invest", "Notgroschen"):   {"muster": "kleingeld plus", "bis": "2026-11-22"},
#                     ("sparen_invest", "Anschaffungen"): {"muster": "kleingeld plus", "ab": "2026-11-23"}}


def nachfuehren(con, heute=None):
    heute = heute or dt.date.today()
    start = con.execute("SELECT MIN(b.datum) FROM buchungen b JOIN konten k ON k.id=b.konto_id "
                        "WHERE b.quelle='bank' AND k.typ NOT IN ('bargeld','karte')").fetchone()[0]
    if not start:
        return {"geaendert": []}
    start = dt.date.fromisoformat(start[:10])
    jahre = [heute.year - 1, heute.year] if heute.month == 1 else [heute.year]   # Nachzügler vom Jahresende
    geaendert = []
    for (tid, name), regel in AUTOMATIK.items():
        if isinstance(regel, str):
            regel = {"muster": regel}
        ab = dt.date.fromisoformat(regel["ab"]) if regel.get("ab") else None
        bis = dt.date.fromisoformat(regel["bis"]) if regel.get("bis") else None
        z = con.execute("SELECT id FROM fach_zeilen WHERE tabelle_id=? AND name=? AND aktiv=1", (tid, name)).fetchone()
        if not z:
            continue
        for jahr in jahre:
            for m in range(1, (heute.month if jahr == heute.year else 12) + 1):
                erster = dt.date(jahr, m, 1)
                if erster < start:
                    continue
                letzter = erster.replace(day=calendar.monthrange(jahr, m)[1])
                von_d, bis_d = max(erster, ab or erster), min(letzter, bis or letzter)
                if von_d > bis_d:
                    continue
                s = con.execute(
                    """SELECT COALESCE(SUM(b.betrag), 0) FROM buchungen b
                       WHERE b.quelle='bank' AND b.datum BETWEEN ? AND ? AND lower(COALESCE(b.gegenpartei,'')) LIKE ?""",
                    (von_d.isoformat(), bis_d.isoformat() + "~", f"%{regel['muster']}%")).fetchone()[0]
                neu = round(-s, 2)
                alt = con.execute("SELECT betrag FROM fach_werte WHERE zeile_id=? AND jahr=? AND monat=?",
                                  (z[0], jahr, m)).fetchone()
                if alt is None or abs(alt[0] - neu) > 0.004:
                    con.execute("INSERT OR REPLACE INTO fach_werte VALUES (?,?,?,?)", (z[0], jahr, m, neu))
                    geaendert.append({"position": name, "monat": f"{jahr}-{m:02d}",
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
