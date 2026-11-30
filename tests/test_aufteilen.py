"""Tests für den Kern finanzen_aufteilen.py. Aufruf: python3 tests/test_aufteilen.py config/finanzen"""
import sqlite3
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_aufteilen as a  # noqa: E402

FEHLER = 0


def pruefe(name, ok, info=""):
    global FEHLER
    print(("OK    " if ok else "FEHLER ") + name + (f"  {info}" if not ok else ""))
    FEHLER += 0 if ok else 1


def db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
    CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT);
    CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT, gruppe TEXT, sortierung INT, aktiv INT DEFAULT 1);
    CREATE TABLE buchungen (id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT, valuta TEXT, konto_id TEXT, betrag REAL,
        gegenpartei TEXT, verwendungszweck TEXT, kategorie_id TEXT, kategorie_quelle TEXT,
        quelle TEXT NOT NULL CHECK (quelle IN ('bank','manuell')), bank_tx_id TEXT UNIQUE,
        notiz TEXT, erstellt_am TEXT, geaendert_am TEXT, gegen_ende TEXT);
    CREATE TABLE protokoll (id INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT, aktion TEXT, tabelle TEXT, schluessel TEXT, alt TEXT, neu TEXT);
    CREATE TABLE geplant (id INTEGER PRIMARY KEY AUTOINCREMENT, konto_id TEXT NOT NULL, datum TEXT NOT NULL, betrag REAL NOT NULL,
        text TEXT NOT NULL, kategorie_id TEXT, erstellt_am TEXT NOT NULL, wiederholung INTEGER NOT NULL DEFAULT 0, empfaenger TEXT);
    INSERT INTO konten VALUES ('giro', 'Giro', 'giro'), ('kasse', 'Kasse', 'bargeld');
    INSERT INTO kategorien (id, name, gruppe) VALUES ('lebensmittel', 'Lebensmittel', 'variabel'), ('bargeld', 'Bargeld', 'variabel'),
        ('drogerie', 'Drogerie', 'variabel'), ('umbuchung', 'Umbuchung', 'umbuchung'), ('gehalt', 'Gehalt', 'einnahme');
    """)
    return con


def bank(con, betrag=-80.0, kat="lebensmittel", gp="SUPERMARKT X", datum="2026-11-27", quelle="bank"):
    cur = con.execute("""INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck, kategorie_id, quelle, bank_tx_id)
                         VALUES (?, 'giro', ?, ?, 'Kartenzahlung', ?, ?, ?)""",
                      (datum, betrag, gp, kat, quelle, f"t{con.execute('SELECT COUNT(*) FROM buchungen').fetchone()[0]}"))
    return cur.lastrowid


def summe_je_kat(con):
    return {r[0]: round(r[1], 2) for r in con.execute("SELECT kategorie_id, SUM(betrag) FROM buchungen GROUP BY kategorie_id")}


def hilfszeilen(con, bid):
    return [dict(r) for r in con.execute("SELECT * FROM buchungen WHERE teil_von=? ORDER BY id", (bid,))]


# --- Grundfall: 80 € Lebensmittel, 60 € als Bargeld abtrennen
con = db()
bid = bank(con)
r = a.abtrennen(con, bid, "60", "bargeld")
pruefe("Rückgabe: Teile 20 Lebensmittel + 60 Bargeld",
       [(t["kategorie"], t["betrag"]) for t in r["teile"]] == [("bargeld", 60.0), ("lebensmittel", 20.0)], r)
s = summe_je_kat(con)
pruefe("E&A-Summen je Kategorie: Lebensmittel -20, Bargeld -60", s.get("lebensmittel") == -20.0 and s.get("bargeld") == -60.0, s)
pruefe("Kontosumme unverändert (-80)", round(con.execute("SELECT SUM(betrag) FROM buchungen").fetchone()[0], 2) == -80.0)
u = con.execute("SELECT * FROM buchungen WHERE id=?", (bid,)).fetchone()
pruefe("Bankumsatz selbst unverändert", u["betrag"] == -80.0 and u["kategorie_id"] == "lebensmittel" and u["teil_von"] is None)
h = hilfszeilen(con, bid)
pruefe("Hilfszeilen: Gegenbuchung +80, Teil -60, Rest -20",
       sorted((x["teil_art"], x["betrag"], x["kategorie_id"]) for x in h)
       == sorted([("gegen", 80.0, "lebensmittel"), ("teil", -60.0, "bargeld"), ("rest", -20.0, "lebensmittel")]), h)
pruefe("Hilfszeilen: Quelle manuell (CHECK der Tabelle), gleiches Datum/Konto, keine Bank-ID",
       all(x["quelle"] == "manuell" and x["datum"] == "2026-11-27" and x["konto_id"] == "giro" and x["bank_tx_id"] is None for x in h), h)
gp = {x["teil_art"]: x["gegenpartei"] for x in h}
pruefe("Gegenpartei: Händler, beim Bargeld-Teil „Bargeld beim Einkauf“",
       gp == {"gegen": "SUPERMARKT X", "rest": "SUPERMARKT X", "teil": "Bargeld beim Einkauf"}, gp)
pruefe("teile() liefert dieselben Teile", a.teile(con, bid) == r["teile"], a.teile(con, bid))
pruefe("Hilfszeilen übernehmen den Verwendungszweck des Bankumsatzes", all(x["verwendungszweck"] == "Kartenzahlung" for x in h), h)

# --- zweiter Teil
r = a.abtrennen(con, bid, "5,50", "drogerie")
s = summe_je_kat(con)
pruefe("zweiter Teil: Rest 14,50", s.get("lebensmittel") == -14.5 and s.get("drogerie") == -5.5 and s.get("bargeld") == -60.0, s)
pruefe("immer genau eine Gegenbuchung und ein Rest",
       [x["teil_art"] for x in hilfszeilen(con, bid)].count("gegen") == 1
       and [x["teil_art"] for x in hilfszeilen(con, bid)].count("rest") == 1)
pruefe("Kontosumme weiter -80", round(con.execute("SELECT SUM(betrag) FROM buchungen").fetchone()[0], 2) == -80.0)

# --- Regeln
for name, args in (("Teil = ganzer Rest", ("14,50", "bargeld")), ("Teil > Rest", ("20", "bargeld")), ("Teil 0", ("0", "bargeld")),
                   ("Betrag Unsinn", ("abc", "bargeld")), ("Kategorie unbekannt", ("1", "gibtsnicht")),
                   ("Kategorie Umbuchung", ("1", "umbuchung")), ("gleiche Kategorie wie Rest", ("1", "lebensmittel"))):
    vorher = hilfszeilen(con, bid)
    try:
        a.abtrennen(con, bid, *args)
        pruefe(f"abgelehnt: {name}", False)
    except a.AufteilenFehler:
        pruefe(f"abgelehnt: {name}", hilfszeilen(con, bid) == vorher)

con2 = db()
for name, kw in (("manuelle Buchung", {"quelle": "manuell"}), ("ohne Kategorie", {"kat": None}),
                 ("Ursprung ist Umbuchung", {"kat": "umbuchung"})):
    x = bank(con2, **kw)
    try:
        a.abtrennen(con2, x, "10", "drogerie")
        pruefe(f"abgelehnt: {name}", False)
    except a.AufteilenFehler:
        pruefe(f"abgelehnt: {name}", True)
try:
    a.abtrennen(con, hilfszeilen(con, bid)[0]["id"], "1", "drogerie")
    pruefe("abgelehnt: Hilfszeile aufteilen", False)
except a.AufteilenFehler:
    pruefe("abgelehnt: Hilfszeile aufteilen", True)
try:
    a.abtrennen(con, 99999, "1", "drogerie")
    pruefe("abgelehnt: unbekannte Buchung", False)
except a.AufteilenFehler:
    pruefe("abgelehnt: unbekannte Buchung", True)

# --- Einnahme aufteilen (Vorzeichen)
con2 = db()
e = bank(con2, betrag=100.0, kat="gehalt", gp="Firma")
a.abtrennen(con2, e, "30", "drogerie")
s = summe_je_kat(con2)
pruefe("Einnahme: Teile behalten das Vorzeichen (+70 / +30)", s.get("gehalt") == 70.0 and s.get("drogerie") == 30.0, s)

# --- Trigger (Review I4: Kategorie des Ursprungs wird weitergegeben statt gesperrt, Sammel-Updates scheitern nicht)
vorher = {x["teil_art"]: x["kategorie_id"] for x in hilfszeilen(con, bid)}
con.execute("UPDATE buchungen SET kategorie_id='drogerie' WHERE id=?", (bid,))
nachher = {x["teil_art"]: x["kategorie_id"] for x in hilfszeilen(con, bid)}
pruefe("I4: Kategorie des Ursprungs geändert -> Gegenbuchung und Rest ziehen mit, Teile bleiben",
       nachher["gegen"] == "drogerie" and nachher["rest"] == "drogerie" and nachher["teil"] == vorher["teil"], (vorher, nachher))
con.execute("UPDATE buchungen SET kategorie_id='lebensmittel' WHERE id=?", (bid,))
con.execute("UPDATE buchungen SET notiz='x' WHERE id=?", (bid,))
pruefe("Notiz am aufgeteilten Umsatz bleibt änderbar", con.execute("SELECT notiz FROM buchungen WHERE id=?", (bid,)).fetchone()[0] == "x")
try:
    con.execute("UPDATE buchungen SET betrag=-1 WHERE id=?", (hilfszeilen(con, bid)[0]["id"],))
    pruefe("Betrag einer Hilfszeile gesperrt", False)
except sqlite3.DatabaseError:
    pruefe("Betrag einer Hilfszeile gesperrt", True)
x = bank(con)
con.execute("UPDATE buchungen SET kategorie_id='drogerie' WHERE id=?", (x,))
pruefe("andere Umsätze bleiben änderbar", con.execute("SELECT kategorie_id FROM buchungen WHERE id=?", (x,)).fetchone()[0] == "drogerie")

# --- Aufheben
r = a.aufheben(con, bid)
pruefe("aufheben entfernt alle Hilfszeilen", hilfszeilen(con, bid) == [] and r["entfernt"] == 4, r)
s = summe_je_kat(con)
pruefe("nach dem Aufheben: wieder -80 Lebensmittel", s.get("lebensmittel") == -80.0 and "bargeld" not in s, s)
con.execute("UPDATE buchungen SET kategorie_id='drogerie' WHERE id=?", (bid,))
pruefe("nach dem Aufheben: Kategorie wieder änderbar", True)
try:
    a.aufheben(con, bid)
    pruefe("aufheben ohne Aufteilung: Fehler", False)
except a.AufteilenFehler:
    pruefe("aufheben ohne Aufteilung: Fehler", True)

# --- offene Bargeld-Vormerkung wird erledigt
con = db()
bid = bank(con, datum="2026-11-30")
con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am) VALUES ('giro', '2026-12-01', -60, 'Bargeldauszahlung', 'x')")
con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am) VALUES ('giro', '2026-12-01', -50, 'Bargeldauszahlung', 'x')")
con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am, wiederholung) VALUES ('giro', '2026-12-01', -60, 'Bargeldauszahlung', 'x', 1)")
r = a.abtrennen(con, bid, "60", "bargeld")
rest = [(g["betrag"], g["wiederholung"]) for g in con.execute("SELECT betrag, wiederholung FROM geplant ORDER BY id")]
pruefe("Vormerkung „Bargeldauszahlung“ -60 entfernt, andere bleiben", rest == [(-50.0, 0), (-60.0, 1)] and r["vormerkung_entfernt"] is True, (rest, r))
r = a.abtrennen(con, bid, "5", "drogerie")
pruefe("anderer Teil: keine Vormerkung angefasst", r["vormerkung_entfernt"] is False and len(rest) == 2)

# --- Rollback bei Fehler mitten im Schreiben
con = db()
bid = bank(con)
a._schema(con)
con.execute("DROP TABLE protokoll")
try:
    a.abtrennen(con, bid, "10", "drogerie")
    pruefe("Fehler beim Schreiben gemeldet", False)
except sqlite3.Error:
    pruefe("Fehler beim Schreiben gemeldet", True)
pruefe("… keine halbe Aufteilung", hilfszeilen(con, bid) == [])

# --- Schema ist wiederholbar
con = db()
a._schema(con)
a._schema(con)
pruefe("Schema zweimal anlegen geht", True)

# --- Review v25: C1 Ursprung gelöscht -> Hilfszeilen verschwinden mit
con = db()
bid = bank(con)
a.abtrennen(con, bid, "60", "bargeld")
con.execute("DELETE FROM buchungen WHERE id=?", (bid,))
con.commit()
pruefe("C1: Bankumsatz gelöscht -> keine verwaisten Hilfszeilen", hilfszeilen(con, bid) == [], hilfszeilen(con, bid))
pruefe("C1: E&A danach leer", summe_je_kat(con) == {}, summe_je_kat(con))

# --- C1: Altlast ohne Ursprung wird beim Schema bereinigt
con = db()
a._schema(con)
con.execute("""INSERT INTO buchungen (datum, konto_id, betrag, quelle, teil_von, teil_art, kategorie_id)
               VALUES ('2026-11-01','giro',-5,'manuell',999,'teil','drogerie')""")
con.commit()
a._schema(con)
pruefe("C1: verwaiste Hilfszeile beim Schema entfernt", hilfszeilen(con, 999) == [])

# --- I5: Hilfszeile direkt löschen ist gesperrt, aufheben/abtrennen gehen weiter
con = db()
bid = bank(con)
a.abtrennen(con, bid, "60", "bargeld")
try:
    con.execute("DELETE FROM buchungen WHERE teil_von=? AND teil_art='gegen'", (bid,))
    pruefe("I5: Gegenbuchung direkt löschen wird abgelehnt", False)
except sqlite3.DatabaseError:
    pruefe("I5: Gegenbuchung direkt löschen wird abgelehnt", True)
con.rollback()
pruefe("I5: Hilfszeilen vollständig (3)", len(hilfszeilen(con, bid)) == 3)
r = a.abtrennen(con, bid, "5", "drogerie")
pruefe("I5: weiterer Teil geht noch", len(r["teile"]) == 3, r)
a.aufheben(con, bid)
pruefe("I5: aufheben geht noch", hilfszeilen(con, bid) == [])

# --- I1: Cent-genau, größter zulässiger Teil
con = db()
bid = bank(con, betrag=-16.03)
a.abtrennen(con, bid, "0,01", "drogerie")
try:
    r = a.abtrennen(con, bid, "16,01", "bargeld")
    pruefe("I1: Rest 16,02 -> Teil 16,01 erlaubt", [t["betrag"] for t in r["teile"]] == [0.01, 16.01, 0.01], r["teile"])
except a.AufteilenFehler as e:
    pruefe("I1: Rest 16,02 -> Teil 16,01 erlaubt", False, e)

# --- I4: Kategorien zusammenführen (Sammel-Update über alle Zeilen) scheitert nicht
con = db()
bid = bank(con)
a.abtrennen(con, bid, "60", "bargeld")
con.execute("INSERT INTO kategorien (id, name, gruppe) VALUES ('essen', 'Essen', 'variabel')")
try:
    con.execute("UPDATE OR IGNORE buchungen SET kategorie_id='essen' WHERE kategorie_id='lebensmittel'")
    con.commit()
    s2 = summe_je_kat(con)
    pruefe("I4: Zusammenführen geht, Summen stimmen (Essen -20, Bargeld -60)",
           s2.get("essen") == -20.0 and s2.get("bargeld") == -60.0 and "lebensmittel" not in s2, s2)
except sqlite3.DatabaseError as err:
    pruefe("I4: Zusammenführen geht, Summen stimmen (Essen -20, Bargeld -60)", False, err)

# --- I3: Vormerkung weit weg bleibt stehen
con = db()
bid = bank(con, datum="2026-11-30")
con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am) VALUES ('giro', '2027-03-15', -60, 'Bargeldauszahlung', 'x')")
r = a.abtrennen(con, bid, "60", "bargeld")
pruefe("I3: Vormerkung Monate später bleibt", r["vormerkung_entfernt"] is False
       and con.execute("SELECT COUNT(*) FROM geplant").fetchone()[0] == 1, r)

# --- I2: gleichzeitiges Abtrennen verliert keinen Teil still
import os, tempfile  # noqa: E401,E402
pfad = os.path.join(tempfile.mkdtemp(), "t.db")
c0 = db()
c0.backup(sqlite3.connect(pfad))
c1 = sqlite3.connect(pfad, timeout=0.1); c1.row_factory = sqlite3.Row
c2 = sqlite3.connect(pfad, timeout=0.1); c2.row_factory = sqlite3.Row
bid = bank(c1); c1.commit()
a._schema(c1)
orig = a.teile
zweiter = {}
def teile_mit_stoerung(con, buchung_id):
    erg = orig(con, buchung_id)          # c1 hat gelesen, jetzt schreibt c2 dazwischen
    if con is c1 and not zweiter:
        zweiter["lauf"] = True
        try:
            zweiter["r"] = a.abtrennen(c2, bid, "5", "drogerie")
        except Exception as e:  # noqa: BLE001
            zweiter["fehler"] = e
            c2.rollback()
    return erg
a.teile = teile_mit_stoerung
try:
    a.abtrennen(c1, bid, "10", "bargeld")
finally:
    a.teile = orig
kats = sorted(t["kategorie"] for t in a.teile(c1, bid) if not t["rest"])
pruefe("I2: kein stiller Verlust (beide Teile da oder der zweite bekam einen Fehler)",
       "fehler" in zweiter or kats == ["bargeld", "drogerie"], (kats, zweiter))

# --- v27: M1 Eingaben streng, M2 Kategorie per ID zuerst und Vorzeichen, M6 IDs streng
con = db()
bid = bank(con)
for eingabe in ("12,345", "-5", "1.234,56,7", "abc"):
    try:
        a.abtrennen(con, bid, eingabe, "drogerie")
        pruefe(f"M1: {eingabe!r} abgelehnt", False)
    except a.AufteilenFehler:
        pruefe(f"M1: {eingabe!r} abgelehnt", True)
r = a.abtrennen(con, bid, "1.234,56".replace("1.234,56", "12,50"), "drogerie")
pruefe("M1: 12,50 geht", [t["betrag"] for t in r["teile"]] == [12.5, 67.5], r["teile"])
a.aufheben(con, bid)
r = a.abtrennen(con, bid, " 7,00 € ", "drogerie")
pruefe("M1: Leerzeichen und Euro-Zeichen erlaubt", r["teile"][0]["betrag"] == 7.0, r["teile"])
a.aufheben(con, bid)
con.execute("INSERT INTO kategorien (id, name, gruppe) VALUES ('kat_x', 'drogerie', 'variabel')")   # Name gleich einer fremden ID
r = a.abtrennen(con, bid, "5", "drogerie")
pruefe("M2: ID hat Vorrang vor gleichem Namen", r["teile"][0]["kategorie"] == "drogerie", r["teile"])
a.aufheben(con, bid)
try:
    a.abtrennen(con, bid, "5", "gehalt")
    pruefe("M2: Ausgabe-Teil mit Einnahme-Kategorie abgelehnt", False)
except a.AufteilenFehler:
    pruefe("M2: Ausgabe-Teil mit Einnahme-Kategorie abgelehnt", True)
for bad in ("12.7", "x", None):
    try:
        a.teile(con, bad)
        pruefe(f"M6: Buchungs-ID {bad!r} abgelehnt", False)
    except a.AufteilenFehler:
        pruefe(f"M6: Buchungs-ID {bad!r} abgelehnt", True)
pruefe("M6: '1.0' als ID geht", a.teile(con, str(float(bid))) == [])

# --- v27 Review: Beträge eindeutig, IDs wirklich ganzzahlig
con = db()
bid = bank(con, betrag=-5000.0)          # groß genug: Ablehnung muss am Format liegen, nicht am Rest
for eingabe in ("0.125", "1.234", 1.005, True, "1e2"):
    try:
        a.abtrennen(con, bid, eingabe, "drogerie")
        pruefe(f"R1: {eingabe!r} abgelehnt", False, a.teile(con, bid))
        a.aufheben(con, bid)
    except a.AufteilenFehler:
        pruefe(f"R1: {eingabe!r} abgelehnt", True)
con2 = db()
b2 = bank(con2, betrag=-5000.0)
r = a.abtrennen(con2, b2, "1.234,56", "drogerie")
pruefe("R1: 1.234,56 geht", r["teile"][0]["betrag"] == 1234.56, r["teile"])
a.aufheben(con2, b2)
r = a.abtrennen(con2, b2, 60.5, "drogerie")
pruefe("R1: Zahl 60.5 geht", r["teile"][0]["betrag"] == 60.5, r["teile"])
for bad in (True, "1e2", "12.50"):
    try:
        a.teile(con, bad)
        pruefe(f"R8: Buchungs-ID {bad!r} abgelehnt", False)
    except a.AufteilenFehler:
        pruefe(f"R8: Buchungs-ID {bad!r} abgelehnt", True)

print("FEHLER:", FEHLER)
sys.exit(1 if FEHLER else 0)
