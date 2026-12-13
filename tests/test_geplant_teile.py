"""Tests für finanzen_geplant_teile.py (Aufteilen bei Vormerkungen). Aufruf: python3 tests/test_geplant_teile.py config/finanzen"""
import datetime as dt
import sqlite3
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_geplant_teile as t  # noqa: E402
import finanzen_aufteilen as a  # noqa: E402
import finanzen_gegenkonto as gk  # noqa: E402

FEHLER = 0


def pruefe(name, ok, info=""):
    global FEHLER
    print(("OK    " if ok else "FEHLER ") + name + (f"  {info}" if not ok else ""))
    FEHLER += 0 if ok else 1


def db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
    CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT, sortierung INT DEFAULT 0, aktiv INT DEFAULT 1);
    CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT, gruppe TEXT, sortierung INT, aktiv INT DEFAULT 1);
    CREATE TABLE buchungen (id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT, valuta TEXT, konto_id TEXT, betrag REAL,
        gegenpartei TEXT, verwendungszweck TEXT, kategorie_id TEXT, kategorie_quelle TEXT,
        quelle TEXT NOT NULL CHECK (quelle IN ('bank','manuell')), bank_tx_id TEXT UNIQUE,
        notiz TEXT, erstellt_am TEXT, geaendert_am TEXT, gegen_ende TEXT);
    CREATE TABLE protokoll (id INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT, aktion TEXT, tabelle TEXT, schluessel TEXT, alt TEXT, neu TEXT);
    CREATE TABLE salden (konto_id TEXT, datum TEXT, saldo REAL, quelle TEXT, PRIMARY KEY (konto_id, datum, quelle));
    CREATE TABLE geplant (id INTEGER PRIMARY KEY AUTOINCREMENT, konto_id TEXT NOT NULL, datum TEXT NOT NULL, betrag REAL NOT NULL,
        text TEXT NOT NULL, kategorie_id TEXT, erstellt_am TEXT NOT NULL, wiederholung INTEGER NOT NULL DEFAULT 0, empfaenger TEXT);
    INSERT INTO konten (id, name, typ) VALUES ('giro', 'Giro', 'giro'), ('kasse', 'Kasse', 'bargeld');
    INSERT INTO kategorien (id, name, gruppe) VALUES ('lebensmittel', 'Lebensmittel', 'variabel'), ('bargeld', 'Bargeld', 'variabel'),
        ('umbuchung', 'Umbuchung', 'umbuchung'), ('gehalt', 'Gehalt', 'einnahme');
    """)
    return con


def vormerkung(con, betrag=-94.73, text="Globus", kat="lebensmittel", datum="2026-12-10"):
    return con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, kategorie_id, erstellt_am) VALUES ('giro',?,?,?,?,?)",
                       (datum, betrag, text, kat, "2026-12-09 10:00:00")).lastrowid


con = db()
g = vormerkung(con)
r = t.abtrennen(con, g, "50", "bargeld")
pruefe("Teil 50 Bargeld + Rest 44,73", [(x["kat"], x["betrag"]) for x in r["teile"]] == [("bargeld", 50.0), ("lebensmittel", 44.73)], r)
pruefe("Vormerkung bleibt ganz", con.execute("SELECT betrag FROM geplant WHERE id=?", (g,)).fetchone()[0] == -94.73)
pruefe("alle() kennt die Aufteilung", g in t.alle(con))

for bad, kat in (("94,73", "bargeld"), ("0", "bargeld"), ("5", "umbuchung"), ("5", "gehalt"), ("5", "nixda"), ("5", "lebensmittel")):
    try:
        t.abtrennen(con, g, bad, kat)
        pruefe(f"Fehler bei {bad}/{kat}", False)
    except t.TeileFehler:
        pruefe(f"Fehler bei {bad}/{kat}", True)

# doppelte Vormerkung Bargeldauszahlung entfällt
con = db()
g = vormerkung(con)
dop = con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, kategorie_id, erstellt_am) VALUES ('giro','2026-12-11',-50,'Bargeldauszahlung','bargeld','2026-12-09 11:00:00')").lastrowid
r = t.abtrennen(con, g, "50", "bargeld")
pruefe("Doppelte Vormerkung Bargeldauszahlung entfällt", r["vormerkung_entfernt"] and not con.execute("SELECT 1 FROM geplant WHERE id=?", (dop,)).fetchone())

# Bargeld nachträglich einbuchen legt keine zweite Vormerkung an
con = db()
g = vormerkung(con)
t.abtrennen(con, g, "50", "bargeld")
e = gk.bargeld_einbuchen(con, "2026-12-10", "50", heute=dt.date(2026, 12, 10))
pruefe("bargeld_einbuchen: keine zweite Vormerkung", e["vormerkung"] is None and e["in_vormerkung"] and e["in_vormerkung"]["id"] == g, e)

# Aufheben
con = db()
g = vormerkung(con)
t.abtrennen(con, g, "50", "bargeld")
t.aufheben(con, g)
pruefe("aufheben entfernt die Teile", t.teile(con, g) == [])

# Bankumsatz da: Vormerkung weg, abarbeiten teilt ihn auf
con = db()
g = vormerkung(con)
t.abtrennen(con, g, "50", "bargeld")
con.execute("DELETE FROM geplant WHERE id=?", (g,))      # der Abgleich hat sie entfernt
bid = con.execute("""INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, kategorie_id, quelle, bank_tx_id)
                     VALUES ('2026-12-11','giro',-94.73,'GLOBUS','lebensmittel','bank','x1')""").lastrowid
con.commit()
erg = t.abarbeiten(con, dt.date(2026, 12, 12))
s = {r[0]: round(r[1], 2) for r in con.execute("SELECT kategorie_id, SUM(betrag) FROM buchungen GROUP BY kategorie_id")}
pruefe("abarbeiten: Bankumsatz aufgeteilt", erg and erg[0]["ergebnis"] == "aufgeteilt" and s.get("bargeld") == -50.0 and s.get("lebensmittel") == -44.73, (erg, s))
erg2 = t.abarbeiten(con, dt.date(2026, 12, 12))
pruefe("abarbeiten ist einmalig", erg2 == [])

# Bankumsatz ohne Kategorie wartet
con = db()
g = vormerkung(con)
t.abtrennen(con, g, "50", "bargeld")
con.execute("DELETE FROM geplant WHERE id=?", (g,))
con.execute("""INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, kategorie_id, quelle, bank_tx_id)
               VALUES ('2026-12-11','giro',-94.73,'GLOBUS',NULL,'bank','x2')""")
con.commit()
erg = t.abarbeiten(con, dt.date(2026, 12, 12))
pruefe("ohne Kategorie: wartet", erg and erg[0]["ergebnis"] == "wartet", erg)

# Verfall
con = db()
g = vormerkung(con)
t.abtrennen(con, g, "50", "bargeld")
con.execute("DELETE FROM geplant WHERE id=?", (g,))
con.commit()
erg = t.abarbeiten(con, dt.date(2027, 2, 1))
pruefe("ohne Bankumsatz: verfällt", erg and erg[0]["ergebnis"] == "verfallen", erg)

# Nicht aufteilbar: Einnahme, wiederkehrend
con = db()
e1 = con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am) VALUES ('giro','2026-12-10',100,'Lohn','2026-12-01 10:00:00')").lastrowid
e2 = con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am, wiederholung) VALUES ('giro','2026-12-10',-100,'Miete','2026-12-01 10:00:00',1)").lastrowid
for gid in (e1, e2):
    try:
        t.abtrennen(con, gid, "5", "bargeld")
        pruefe(f"nicht aufteilbar {gid}", False)
    except t.TeileFehler:
        pruefe(f"nicht aufteilbar {gid}", True)

print("ALL OK" if not FEHLER else f"{FEHLER} FEHLER")
sys.exit(1 if FEHLER else 0)
