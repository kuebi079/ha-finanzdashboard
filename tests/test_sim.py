"""Tests für den Simulator: Budgets aus E&A und Regler „Alltagsausgaben“.
Aufruf: python3 tests/test_sim.py config/finanzen"""
import datetime as dt
import sqlite3
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_sim as s  # noqa: E402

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
    CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT, sortierung INT DEFAULT 1);
    CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT, gruppe TEXT);
    INSERT INTO konten (id, name, typ) VALUES ('giro', 'Giro', 'giro');
    INSERT INTO kategorien VALUES ('essen', 'Essen', 'variabel'), ('frei', 'Freizeit', 'variabel'),
        ('miete', 'Miete', 'fixkosten'), ('taschen', 'Taschengeld', 'fixkosten');
    """)
    return con


class Kern:
    plan = {"essen": 400.0, "frei": 100.0, "miete": 900.0, "taschen": 40.0}
    ist = {"essen": 150.0}

    def plan_monat(self, con, j, m):
        return dict(self.plan), j

    def ist_monat(self, con, j, m):
        return dict(self.ist), None

    def _monat_plus(self, j, m, n):
        i = j * 12 + m - 1 + n
        return i // 12, i % 12 + 1


def voll(posten=()):
    tage = {}
    for d, betrag, kat, art, text in posten:
        tage.setdefault(d, []).append({"b": betrag, "k": kat, "a": art, "t": text})
    return {"giro": {"tage": [{"d": d, "s": 0, "p": p} for d, p in sorted(tage.items())]}}


H, E = D("2026-12-02"), D("2027-01-31")
s.BUDGET_ZUSATZ, s.BUDGET_NAMEN, s.GIRO = (), {}, "giro"

con = db()
abzug, reste = s.budgets_einrechnen(con, Kern(), voll(), H, E)
pruefe("laufender Monat: Plan minus Ist, nur variabel", reste["2026-12"] == 350.0, reste)
pruefe("Folgemonat: voller Plan", reste["2027-01"] == 500.0, reste)
pruefe("Abzüge ergeben die Reste (negativ)", round(sum(abzug.values()), 2) == -850.0, abzug)
pruefe("laufender Monat: nur künftige Tage", sorted(d for d in abzug if d < "2027") == ["2026-12-08", "2026-12-15", "2026-12-22"], abzug)

s.BUDGET_AB_FOLGEMONAT = True   # 14.12.2026: laufender Monat ohne Budget-Abzug, Folgemonate voll
abzug, reste = s.budgets_einrechnen(con, Kern(), voll(), H, E)
pruefe("ab Folgemonat: laufender Monat ohne Abzug", "2026-12" not in reste and not [d for d in abzug if d < "2027"], (reste, abzug))
pruefe("ab Folgemonat: Folgemonat voller Plan", reste["2027-01"] == 500.0 and round(sum(abzug.values()), 2) == -500.0, (reste, abzug))
s.BUDGET_AB_FOLGEMONAT = False

abzug, reste = s.budgets_einrechnen(con, Kern(), voll([("2027-01-05", -120.0, "Essen", "geplant", "Einkauf")]), H, E)
pruefe("schon Geplantes zählt nicht doppelt", reste["2027-01"] == 380.0, reste)
abzug, reste = s.budgets_einrechnen(con, Kern(), voll([("2027-01-05", -999.0, "Essen", "geplant", "Groß")]), H, E)
pruefe("Rest nie unter 0 je Kategorie", reste["2027-01"] == 100.0, reste)

s.BUDGET_ZUSATZ, s.BUDGET_NAMEN = ("taschen",), {"taschen": "muster kind"}
abzug, reste = s.budgets_einrechnen(con, Kern(), voll([("2027-01-03", -30.0, "Umbuchung", "geplant", "an Muster Kind")]), H, E)
pruefe("Zusatzkategorie und Namensteil", reste["2027-01"] == 510.0, reste)

s.alltag_setzen(con, 50)
pruefe("Regler gespeichert", s.alltag_prozent(con) == 50.0)
abzug, reste = s.budgets_einrechnen(con, Kern(), voll(), H, E)
pruefe("Regler wirkt nur auf variabel", reste["2027-01"] == 290.0, reste)
for wert in (-1, 151, "abc", "nan"):
    try:
        s.alltag_setzen(con, wert)
        pruefe(f"Regler lehnt {wert!r} ab", False)
    except s.SimFehler:
        pruefe(f"Regler lehnt {wert!r} ab", True)

s.GIRO = "gibtsnicht"
abzug, reste = s.budgets_einrechnen(con, Kern(), voll(), H, E)
pruefe("anderer Kontoname: erstes Konto vom Typ giro", reste.get("2027-01") == 290.0, reste)

# Richtung bei Gegenkonto: Ausgabe Konto -> Gegenkonto, Einnahme Gegenkonto -> Konto (Fix 13.12.2026)
con2 = db()
con2.execute("INSERT INTO konten (id, name, typ) VALUES ('tg', 'Tagesgeld', 'tagesgeld')")
for art, erwartet in (("Ausgabe", -100.0), ("Einnahme", 100.0)):
    r = s.posten_anlegen(con2, "T", "Giro", "2026-12-14", 100, art, None, "einmalig", "Tagesgeld", 0)
    b = con2.execute("SELECT betrag, konto_id, gegen_id FROM sim_posten WHERE id=?", (r["id"],)).fetchone()
    pruefe(f"Gegenkonto, Art {art}: Betrag auf dem Konto {erwartet:+.0f}", b["betrag"] == erwartet and b["gegen_id"] == "tg", dict(b))
r = s.posten_anlegen(con2, "T", "Giro", "2026-12-14", 50, "Einnahme", None, "einmalig", None, 0)
pruefe("ohne Gegenkonto: Einnahme positiv", con2.execute("SELECT betrag FROM sim_posten WHERE id=?", (r["id"],)).fetchone()[0] == 50.0)
r = s.posten_anlegen(con2, "T", "Giro", "2026-12-14", 50, "Ausgabe", None, "einmalig", None, 0)
pruefe("ohne Gegenkonto: Ausgabe negativ", con2.execute("SELECT betrag FROM sim_posten WHERE id=?", (r["id"],)).fetchone()[0] == -50.0)

print(f"FEHLER: {FEHLER}")
sys.exit(1 if FEHLER else 0)
