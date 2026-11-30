"""Tests für den Kern finanzen_gegenkonto.py (Bargeld einbuchen, Kartenabrechnung gutschreiben).
Aufruf: python3 tests/test_gegenkonto.py config/finanzen"""
import datetime as dt
import sqlite3
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_gegenkonto as g  # noqa: E402

FEHLER = 0
D = dt.date.fromisoformat


def pruefe(name, ok, info=""):
    global FEHLER
    print(("OK    " if ok else "FEHLER ") + name + (f"  {info}" if not ok else ""))
    FEHLER += 0 if ok else 1


def db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
    CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT, bank TEXT, sortierung INT, aktiv INT DEFAULT 1, sync INT DEFAULT 0);
    CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT, gruppe TEXT, sortierung INT, aktiv INT DEFAULT 1, ziel_konto TEXT);
    CREATE TABLE buchungen (id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT, konto_id TEXT, betrag REAL, gegenpartei TEXT,
        verwendungszweck TEXT, kategorie_id TEXT, kategorie_quelle TEXT, quelle TEXT, notiz TEXT, erstellt_am TEXT, geaendert_am TEXT);
    CREATE TABLE salden (konto_id TEXT, datum TEXT, saldo REAL, quelle TEXT, PRIMARY KEY (konto_id, datum));
    CREATE TABLE protokoll (id INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT, aktion TEXT, tabelle TEXT, schluessel TEXT, alt TEXT, neu TEXT);
    CREATE TABLE geplant (id INTEGER PRIMARY KEY AUTOINCREMENT, konto_id TEXT NOT NULL, datum TEXT NOT NULL, betrag REAL NOT NULL,
        text TEXT NOT NULL, kategorie_id TEXT, erstellt_am TEXT NOT NULL, wiederholung INTEGER NOT NULL DEFAULT 0, empfaenger TEXT);
    INSERT INTO konten (id, name, typ) VALUES ('giro', 'Giro', 'giro'), ('kasse', 'Kasse', 'bargeld'),
        ('karte', 'Karte', 'kreditkarte'), ('karte2', 'Karte2', 'karte');
    INSERT INTO kategorien (id, name, gruppe) VALUES ('umbuchung', 'Umbuchung', 'umbuchung'), ('bargeld', 'Bargeld', 'variabel');
    """)
    return con


def bank(con, datum, betrag, gp, vz=""):
    cur = con.execute("INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck, quelle) VALUES (?,?,?,?,?, 'bank')",
                      (datum, g.GIRO, betrag, gp, vz))
    return cur.lastrowid


g.GIRO = "giro"
g.KARTEN = {"karte": ("musterbank", "kartenabrechnung")}
g.KARTE_AB = "2026-11-01"

# --- Werktage
pruefe("Mo + 2 Werktage = Mi", g.werktage_plus(D("2026-10-05"), 2) == D("2026-10-07"))
pruefe("Fr + 2 Werktage = Di", g.werktage_plus(D("2026-11-27"), 2) == D("2026-12-01"))
pruefe("Sa + 2 Werktage = Di", g.werktage_plus(D("2026-09-19"), 2) == D("2026-09-22"))
pruefe("So + 2 Werktage = Di", g.werktage_plus(D("2026-09-27"), 2) == D("2026-09-29"))

# --- Bargeld einbuchen: noch keine Abhebung -> Vormerkung
con = db()
heute = D("2026-11-27")
r = g.bargeld_einbuchen(con, "2026-11-27", "100", heute=heute)
b = con.execute("SELECT * FROM buchungen WHERE konto_id='kasse'").fetchall()
pruefe("eine Buchung auf Bargeld", len(b) == 1, [dict(x) for x in b])
pruefe("Buchung +100,00, Umbuchung, Gegenpartei Girokonto",
       b[0]["betrag"] == 100.0 and b[0]["kategorie_id"] == "umbuchung" and b[0]["gegenpartei"] == "Girokonto"
       and b[0]["quelle"] == "manuell" and b[0]["datum"] == "2026-11-27", dict(b[0]))
v = con.execute("SELECT * FROM geplant").fetchall()
pruefe("eine Vormerkung auf dem Girokonto", len(v) == 1 and v[0]["konto_id"] == "giro", [dict(x) for x in v])
pruefe("Vormerkung -100,00 am Di 01.12., Text Bargeldauszahlung, Kategorie Bargeld, einmalig",
       v[0]["betrag"] == -100.0 and v[0]["datum"] == "2026-12-01" and v[0]["text"] == "Bargeldauszahlung"
       and v[0]["kategorie_id"] == "bargeld" and v[0]["wiederholung"] == 0, dict(v[0]))
pruefe("Rückgabe nennt die Vormerkung", r["vormerkung"] == {"id": v[0]["id"], "datum": "2026-12-01"} and r["abhebung"] is None, r)
s = con.execute("SELECT saldo, quelle FROM salden WHERE konto_id='kasse' AND datum=?", (heute.isoformat(),)).fetchone()
pruefe("Bargeld-Stand heute aktualisiert", s and s["saldo"] == 100.0 and s["quelle"] == "manuell", s and dict(s))
pruefe("Protokoll-Eintrag", con.execute("SELECT COUNT(*) FROM protokoll").fetchone()[0] >= 1)

# --- Abhebung schon da -> keine Vormerkung, Abhebung gemerkt
con = db()
aid = bank(con, "2026-11-30", -100.0, "Bargeldauszahlung VISA Card TAUNUS SPARKASSE")
bank(con, "2026-11-30", -100.0, "Überweisung Max")           # gleicher Betrag, aber keine Abhebung
r = g.bargeld_einbuchen(con, "2026-11-27", "100,00", heute=D("2026-12-02"))
pruefe("vorhandene Abhebung erkannt", r["abhebung"] == "2026-11-30" and r["vormerkung"] is None, r)
pruefe("dann keine Vormerkung", con.execute("SELECT COUNT(*) FROM geplant").fetchone()[0] == 0)
pruefe("Abhebung als erledigt gemerkt",
       con.execute("SELECT art FROM gegenkonto_erledigt WHERE bank_id=?", (aid,)).fetchone()[0] == "bargeld")
r2 = g.bargeld_einbuchen(con, "2026-11-27", "100", heute=D("2026-12-02"))
pruefe("dieselbe Abhebung zählt nur einmal: zweite Einbuchung wird vorgemerkt", r2["vormerkung"] is not None and r2["abhebung"] is None, r2)

# --- Abhebung bis 3 Tage vor dem Einbuchungsdatum zählt als „schon da“ (Befund 1)
con = db()
vorher = bank(con, "2026-11-27", -50.0, "Bargeldauszahlung VISA Card X")
r = g.bargeld_einbuchen(con, "2026-11-28", "50", heute=D("2026-11-28"))
pruefe("Abhebung am Vortag gefunden, keine Vormerkung", r["abhebung"] == "2026-11-27" and r["vormerkung"] is None, r)

# --- Abhebung zu alt oder anderer Betrag: Vormerkung
con = db()
bank(con, "2026-11-23", -100.0, "Bargeldauszahlung VISA Card X")
bank(con, "2026-11-30", -50.0, "Bargeldauszahlung VISA Card Y")
r = g.bargeld_einbuchen(con, "2026-11-27", "100", heute=D("2026-12-02"))
pruefe("zu alte Abhebung / anderer Betrag: Vormerkung", r["vormerkung"] is not None, r)
pruefe("Vormerkdatum darf in der Vergangenheit liegen (zählt dann als vorgemerkt)", r["vormerkung"]["datum"] == "2026-12-01", r)

# --- Zwei Abhebungen gleichen Betrags: offene Vormerkung behält „ihre“ Bankbuchung (Befund 8)
con = db()
r1 = g.bargeld_einbuchen(con, "2026-11-27", "100", heute=D("2026-11-27"))
bank(con, "2026-12-01", -100.0, "Bargeldauszahlung VISA Card A")      # gehört zur ersten, Abgleich lief noch nicht
r2 = g.bargeld_einbuchen(con, "2026-11-30", "100", heute=D("2026-12-01"))
pruefe("zweite Einbuchung nimmt nicht die Abhebung der ersten", r2["vormerkung"] is not None and r2["abhebung"] is None, r2)

# --- Rollback nach dem ersten Insert
con = db()
con.execute("DROP TABLE geplant")
try:
    g.bargeld_einbuchen(con, "2026-11-27", "10", heute=heute)
    pruefe("Fehler beim Vormerken: Fehler gemeldet", False)
except sqlite3.Error:
    pruefe("Fehler beim Vormerken: Fehler gemeldet", True)
pruefe("… und keine halbe Buchung", con.execute("SELECT COUNT(*) FROM buchungen").fetchone()[0] == 0)

# --- Fehler
con = db()
for wert in ("0", "abc", "", None, "nan", "inf", "-inf"):
    try:
        g.bargeld_einbuchen(con, "2026-11-27", wert, heute=heute)
        pruefe(f"Betrag {wert!r} abgelehnt", False)
    except g.GegenkontoFehler:
        pruefe(f"Betrag {wert!r} abgelehnt", True)
pruefe("nach Fehler nichts gespeichert", con.execute("SELECT COUNT(*) FROM buchungen").fetchone()[0] == 0
       and con.execute("SELECT COUNT(*) FROM geplant").fetchone()[0] == 0)
r = g.bargeld_einbuchen(con, "2026-11-27", "-12,5", heute=heute)
pruefe("negatives Vorzeichen wird ignoriert (Einbuchung ist immer +)",
       con.execute("SELECT betrag FROM buchungen").fetchone()[0] == 12.5, r)
try:
    g.bargeld_einbuchen(con, "27.11.2026", "10", heute=heute)
    pruefe("falsches Datum abgelehnt", False)
except g.GegenkontoFehler:
    pruefe("falsches Datum abgelehnt", True)
con.execute("DELETE FROM konten WHERE typ='bargeld'")
try:
    g.bargeld_einbuchen(con, "2026-11-27", "10", heute=heute)
    pruefe("ohne Bargeldkonto: Fehler", False)
except g.GegenkontoFehler:
    pruefe("ohne Bargeldkonto: Fehler", True)

# --- Girokonto ohne passende Einstellung: nach Typ gefunden
con = db()
g.GIRO = "gibt_es_nicht"
r = g.bargeld_einbuchen(con, "2026-11-27", "10", heute=heute)
pruefe("Girokonto nach Typ gefunden", con.execute("SELECT konto_id FROM geplant").fetchone()[0] == "giro", r)
g.GIRO = "giro"

# --- Bargeldkonten für die Erfassen-Maske
con = db()
pruefe("bargeld_konten liefert nur Typ bargeld", g.bargeld_konten(con) == ["Kasse"], g.bargeld_konten(con))

# --- Kartenabrechnung
def karte_db(stand_datum="2026-11-27", stand=-102.49):
    con = db()
    if stand_datum:
        con.execute("INSERT INTO salden VALUES ('karte', ?, ?, 'manuell')", (stand_datum, stand))
    return con


con = karte_db()
alt = bank(con, "2026-10-30", -199.54, "Musterbank", "Kartenabrechnung 10/2026Musterbank")   # vor KARTE_AB
neu = bank(con, "2026-11-30", -102.49, "Musterbank", "Kartenabrechnung 11/2026Musterbank")
bank(con, "2026-11-30", -20.0, "Musterbank", "Jahresgebühr")                                          # keine Abrechnung
bank(con, "2026-11-30", 102.49, "Musterbank", "Kartenabrechnung Gutschrift")                          # Eingang, kein Abgang
r = g.karte_abrechnen(con, heute=D("2026-11-30"))
s = con.execute("SELECT saldo, quelle FROM salden WHERE konto_id='karte' AND datum='2026-11-30'").fetchone()
pruefe("Stand am Abbuchungstag = -102,49 + 102,49 = 0,00", s and s["saldo"] == 0.0 and s["quelle"] == "manuell", s and dict(s))
pruefe("genau eine Abrechnung verarbeitet", [x["bank_id"] for x in r] == [neu] and r[0]["ergebnis"] == "gutgeschrieben", r)
pruefe("alte Abrechnung (vor Stichtag) bleibt unberührt",
       con.execute("SELECT 1 FROM gegenkonto_erledigt WHERE bank_id=?", (alt,)).fetchone() is None)
con.execute("INSERT OR IGNORE INTO gegenkonto_erledigt VALUES (?, 'karte', 'x', 'y')", (neu,))
r = g.karte_abrechnen(con, heute=D("2026-11-30"))
pruefe("zweiter Lauf ändert nichts", r == [] and
       con.execute("SELECT saldo FROM salden WHERE konto_id='karte' AND datum='2026-11-30'").fetchone()[0] == 0.0, r)

con = karte_db(stand=-150.0)
bank(con, "2026-11-30", -102.49, "Musterbank", "Kartenabrechnung 11/2026")
g.karte_abrechnen(con, heute=D("2026-11-30"))
s = con.execute("SELECT saldo FROM salden WHERE konto_id='karte' AND datum='2026-11-30'").fetchone()[0]
pruefe("Käufe nach dem Stichtag bleiben stehen: -150,00 + 102,49 = -47,51", s == -47.51, s)

con = karte_db(stand_datum="2026-11-30", stand=0.0)
bid = bank(con, "2026-11-30", -102.49, "Musterbank", "Kartenabrechnung 11/2026")
con.execute("UPDATE buchungen SET erstellt_am='2026-11-30 12:30:05' WHERE id=?", (bid,))
con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel) VALUES ('2026-11-30T19:00:00', 'saldo_setzen', 'salden', 'karte/2026-11-30')")
r = g.karte_abrechnen(con, heute=D("2026-12-01"))
s = con.execute("SELECT saldo FROM salden WHERE konto_id='karte' AND datum='2026-11-30'").fetchone()[0]
pruefe("Stand am Abbuchungstag NACH dem Import gesetzt: nicht doppelt", s == 0.0 and r[0]["ergebnis"] == "schon_gesetzt", (s, r))

con = karte_db(stand_datum="2026-11-30", stand=-300.0)
bid = bank(con, "2026-11-30", -102.49, "Musterbank", "Kartenabrechnung 11/2026")
con.execute("UPDATE buchungen SET erstellt_am='2026-11-30 12:30:05' WHERE id=?", (bid,))
con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel) VALUES ('2026-11-30T08:00:00', 'saldo_setzen', 'salden', 'karte/2026-11-30')")
r = g.karte_abrechnen(con, heute=D("2026-11-30"))
s = con.execute("SELECT saldo FROM salden WHERE konto_id='karte' AND datum='2026-11-30'").fetchone()[0]
pruefe("Stand am Abbuchungstag VOR dem Import gesetzt: gutgeschrieben (-300,00 + 102,49 = -197,51)", s == -197.51 and r[0]["ergebnis"] == "gutgeschrieben", (s, r))

con = karte_db(stand_datum="2026-12-02", stand=-5.0)
bank(con, "2026-11-30", -102.49, "Musterbank", "Kartenabrechnung 11/2026")
r = g.karte_abrechnen(con, heute=D("2026-12-02"))
pruefe("später selbst gesetzt: Stand bleibt", r[0]["ergebnis"] == "schon_gesetzt"
       and con.execute("SELECT COUNT(*) FROM salden WHERE konto_id='karte'").fetchone()[0] == 1, r)

con = karte_db(stand_datum=None)
bank(con, "2026-11-30", -102.49, "Musterbank", "Kartenabrechnung 11/2026")
r = g.karte_abrechnen(con, heute=D("2026-11-30"))
pruefe("ohne bisherigen Stand: nichts gesetzt", r[0]["ergebnis"] == "ohne_stand"
       and con.execute("SELECT COUNT(*) FROM salden WHERE konto_id='karte'").fetchone()[0] == 0, r)
con.execute("INSERT INTO salden VALUES ('karte', '2026-11-20', -102.49, 'manuell')")
r = g.karte_abrechnen(con, heute=D("2026-11-30"))
pruefe("… später gesetzter älterer Stand: wird dann gutgeschrieben", r and r[0]["ergebnis"] == "gutgeschrieben", r)

con = karte_db()
bank(con, "2026-11-30", -60.0, "Musterbank", "Kartenabrechnung 11/2026")
bank(con, "2026-12-30", -42.49, "Musterbank", "Kartenabrechnung 12/2026")
r = g.karte_abrechnen(con, heute=D("2026-12-30"))
s = con.execute("SELECT saldo FROM salden WHERE konto_id='karte' AND datum='2026-12-30'").fetchone()[0]
pruefe("zwei Abrechnungen nacheinander: -102,49 + 60,00 + 42,49 = 0,00", s == 0.0 and len(r) == 2, (s, r))

con = karte_db()
bank(con, "2026-12-30", -102.49, "Musterbank", "Kartenabrechnung 12/2026")
r = g.karte_abrechnen(con, heute=D("2026-12-29"))
pruefe("Abrechnung mit Datum nach heute: noch nicht", r == [], r)

con = karte_db()
con.execute("DELETE FROM konten WHERE id='karte'")
bank(con, "2026-11-30", -102.49, "Musterbank", "Kartenabrechnung 11/2026")
pruefe("Kartenkonto fehlt: kein Fehler, nichts getan", g.karte_abrechnen(con, heute=D("2026-11-30")) == [])

print("FEHLER:", FEHLER)
sys.exit(1 if FEHLER else 0)
