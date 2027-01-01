"""Gehaltsserie liegt auf dem vorletzten Arbeitstag.  Aufruf: python3 tests/test_gehalt_termin.py config/finanzen"""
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
pruefe("Gehalt: Serien-Tag = vorletzter Arbeitstag", serien["Beispiel AG"]["tag"] == tag.VORLETZT, serien["Beispiel AG"]["tag"])
pruefe("andere Eingänge bleiben", serien["Muster Miete"]["tag"] == 29, serien["Muster Miete"]["tag"])
termine = [d for d, _ in tag._naechste_vorkommen(serien["Beispiel AG"], D("2026-12-01"), D("2027-04-05"))]
pruefe("Dez 30.12., Jan 28.01., Feb 25.02., Mär 30.03.",
       termine == [D("2026-12-30"), D("2027-01-28"), D("2027-02-25"), D("2027-03-30")], str(termine))
for monat, soll in (((2027, 5), "2027-05-28"), ((2027, 12), "2027-12-30"), ((2028, 12), "2028-12-28"),
                    ((2029, 3), "2029-03-28")):   # März 2029: Karfreitag 30.3.
    pruefe(f"vorletzter Arbeitstag {monat}", tag._vorletzter(*monat) == D(soll), str(tag._vorletzter(*monat)))
sys.exit(1 if FEHLER else 0)
