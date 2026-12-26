"""Gehaltsserie liegt auf dem letzten Bankarbeitstag.  Aufruf: python3 tests/test_gehalt_ultimo.py config/finanzen"""
import datetime as dt
import sqlite3
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_tag as tag  # noqa: E402

FEHLER = 0
D = dt.date.fromisoformat


def pruefe(name, ok, info=""):
    global FEHLER
    print(("OK    " if ok else "FEHLER ") + name + (f"  {info}" if not ok else ""))
    FEHLER += 0 if ok else 1


con = sqlite3.connect(":memory:")
con.row_factory = sqlite3.Row
con.executescript("""
CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT);
CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT);
CREATE TABLE buchungen (id INTEGER PRIMARY KEY, datum TEXT, konto_id TEXT, betrag REAL, gegenpartei TEXT,
    verwendungszweck TEXT, kategorie_id TEXT, quelle TEXT);
INSERT INTO konten VALUES ('giro', 'Girokonto', 'giro');
INSERT INTO kategorien VALUES ('g', 'Gehalt'), ('s', 'Sonstiges');
""")
for datum in ("2026-07-29", "2026-08-28", "2026-09-29", "2026-10-29", "2026-11-27"):
    for partei, kat, betrag in (("Beispiel AG", "g", 2000), ("Muster Miete", "s", 500)):
        con.execute("INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, kategorie_id, quelle) "
                    "VALUES (?, 'giro', ?, ?, ?, 'bank')", (datum, betrag, partei, kat))
tag.serien_erkennen(con)
serien = {r["name"]: r for r in con.execute("SELECT * FROM serien")}
pruefe("Gehalt: Serien-Tag = Ultimo", serien["Beispiel AG"]["tag"] == tag.ULTIMO, serien["Beispiel AG"]["tag"])
pruefe("andere Eingänge bleiben", serien["Muster Miete"]["tag"] == 29, serien["Muster Miete"]["tag"])
termine = [d for d, _ in tag._naechste_vorkommen(serien["Beispiel AG"], D("2026-12-01"), D("2027-04-05"))]
pruefe("Dez 30.12., Jan 29.01., Feb 26.02., Mär 31.03.",
       termine == [D("2026-12-30"), D("2027-01-29"), D("2027-02-26"), D("2027-03-31")], str(termine))
sys.exit(1 if FEHLER else 0)
