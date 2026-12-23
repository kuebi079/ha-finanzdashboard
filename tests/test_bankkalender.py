"""Tests für finanzen_bankkalender.py und seine Anwendung (Vormerkungen, Gegenkonto, Simulator, Tagesvorschau).
Aufruf: python3 tests/test_bankkalender.py config/finanzen"""
import datetime as dt
import sqlite3
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_bankkalender as bk  # noqa: E402
import finanzen_gegenkonto as g  # noqa: E402
import finanzen_geplant as gp  # noqa: E402
import finanzen_sim as sim  # noqa: E402
import finanzen_tag as tag  # noqa: E402

FEHLER = 0
D = dt.date.fromisoformat


def pruefe(name, ok, info=""):
    global FEHLER
    print(("OK    " if ok else "FEHLER ") + name + (f"  {info}" if not ok else ""))
    FEHLER += 0 if ok else 1


# --- Ostern und Feiertage (bekannte Termine)
pruefe("Ostern 2026 = 5.4.", bk.ostersonntag(2026) == D("2026-04-05"))
pruefe("Ostern 2027 = 28.3.", bk.ostersonntag(2027) == D("2027-03-28"))
pruefe("Ostern 2028 = 16.4.", bk.ostersonntag(2028) == D("2028-04-16"))
pruefe("Karfreitag 2027 = 26.3.", D("2027-03-26") in bk.bankfeiertage(2027))
pruefe("Ostermontag 2026 = 6.4.", D("2026-04-06") in bk.bankfeiertage(2026))
pruefe("sieben bankfreie Tage", len(bk.bankfeiertage(2026)) == 7)

# --- Bankarbeitstag ja/nein
pruefe("Samstag kein Bankarbeitstag", not bk.ist_bankarbeitstag(D("2026-12-19")))
pruefe("Sonntag kein Bankarbeitstag", not bk.ist_bankarbeitstag(D("2026-12-20")))
pruefe("1. Weihnachtstag (Fr) kein Bankarbeitstag", not bk.ist_bankarbeitstag(D("2026-12-25")))
pruefe("Heiligabend (Do) ist Bankarbeitstag", bk.ist_bankarbeitstag(D("2026-12-24")))
pruefe("Silvester (Do) kein Bankarbeitstag", not bk.ist_bankarbeitstag(D("2026-12-31")))
pruefe("Neujahr 2027 (Fr) kein Bankarbeitstag", not bk.ist_bankarbeitstag(D("2027-01-01")))
pruefe("Tag der Deutschen Einheit (Sa 3.10.2026) kein Bankarbeitstag (Samstag)", not bk.ist_bankarbeitstag(D("2026-10-03")))
pruefe("3.10.2028 (Di) ist Bankarbeitstag (nur Landesfeiertag, kein TARGET-Tag)", bk.ist_bankarbeitstag(D("2028-10-03")))
pruefe("Himmelfahrt 14.5.2026 ist Bankarbeitstag", bk.ist_bankarbeitstag(D("2026-05-14")))

# --- Verschieben
pruefe("Samstag -> Montag", bk.naechster_bankarbeitstag(D("2026-12-19")) == D("2026-12-21"))
pruefe("Werktag bleibt", bk.naechster_bankarbeitstag(D("2026-12-21")) == D("2026-12-21"))
pruefe("25.12.2026 -> Montag 28.12.", bk.naechster_bankarbeitstag(D("2026-12-25")) == D("2026-12-28"))
pruefe("1.1.2027 -> Montag 4.1.", bk.naechster_bankarbeitstag(D("2027-01-01")) == D("2027-01-04"))
pruefe("Karfreitag 2026 (3.4.) -> Dienstag 7.4.", bk.naechster_bankarbeitstag(D("2026-04-03")) == D("2026-04-07"))
pruefe("1.5.2026 (Fr) -> Montag 4.5.", bk.naechster_bankarbeitstag(D("2026-05-01")) == D("2026-05-04"))
pruefe("Fr + 2 Bankarbeitstage = Di", bk.bankarbeitstage_plus(D("2026-11-27"), 2) == D("2026-12-01"))
pruefe("Mi 23.12. + 2 Bankarbeitstage = Mo 28.12. (24. + 28.)", bk.bankarbeitstage_plus(D("2026-12-23"), 2) == D("2026-12-28"))
pruefe("Grund Samstag", bk.grund(D("2026-12-19")) == "Samstag")
pruefe("Grund Feiertag", bk.grund(D("2026-12-25")) == "1. Weihnachtstag")
pruefe("Grund leer an Werktag", bk.grund(D("2026-12-22")) == "")

# --- Gegenkonto: Abhebung 2 Bankarbeitstage später
pruefe("Gegenkonto: Mi 23.12. + 2 = Mo 28.12.", g.werktage_plus(D("2026-12-23"), 2) == D("2026-12-28"))
pruefe("Gegenkonto: Do 24.12. + 2 = Di 29.12.", g.werktage_plus(D("2026-12-24"), 2) == D("2026-12-29"))

# --- Gegenkonto ohne Kalenderdatei: Rückfall auf Mo–Fr statt Fehler
_alt = g._bankkal
def _fehlt():
    raise FileNotFoundError("finanzen_bankkalender.py")
g._bankkal = _fehlt
pruefe("Gegenkonto ohne Kalenderdatei: Fr + 2 = Di", g.werktage_plus(D("2026-11-27"), 2) == D("2026-12-01"))
g._bankkal = _alt

# --- Geplant: posten() zeigt wirksames Datum, gespeichert bleibt das Wunschdatum
con = sqlite3.connect(":memory:")
con.row_factory = sqlite3.Row
con.executescript("""
CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT, bank TEXT, sortierung INT, aktiv INT DEFAULT 1, sync INT DEFAULT 0);
CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT, gruppe TEXT, sortierung INT, aktiv INT DEFAULT 1, ziel_konto TEXT);
INSERT INTO konten (id, name, typ) VALUES ('giro', 'Girokonto', 'giro'), ('bar', 'Bargeld', 'bargeld');
""")
gp._tabelle(con)
gp.anlegen(con, "2026-12-26", "giro", 50, "Sa-Termin")
gp.anlegen(con, "2026-12-20", "giro", 10, "Monatlich", wiederholung="monatlich")
heute = D("2026-12-19")
p = gp.posten(con, "giro", heute, D("2027-03-01"))
einmal = [d for d, e, _ in p if e["text"] == "Sa-Termin"]
pruefe("Geplant: 26.12. (Sa) wirkt am Mo 28.12.", einmal == [D("2026-12-28")], str(einmal))
serie = [d for d, e, _ in p if e["text"] == "Monatlich"]
pruefe("Geplant: Serie 20.12. So -> Mo 21.12., 20.2.2027 Sa -> Mo 22.2.",
       serie[0] == D("2026-12-21") and D("2027-02-22") in serie and D("2027-01-20") in serie, str(serie))
pruefe("Geplant: Wunschdatum bleibt gespeichert",
       con.execute("SELECT datum FROM geplant WHERE text='Sa-Termin'").fetchone()["datum"] == "2026-12-26")
text = str(gp.uebersicht(con, heute))
pruefe("Geplant: Übersicht zeigt 'Sa 26.12. → Mo 28.12.'", "Sa 26.12. → Mo 28.12." in text)
pruefe("Geplant: datum_iso bleibt das Wunschdatum", "'datum_iso': '2026-12-26'" in text)

# --- Simulator
post = {"datum": "2026-12-26", "wiederholung": 0, "anzahl": 0}
pruefe("Sim: einmalig Sa 26.12. -> Mo 28.12.", sim._termine(post, heute, D("2027-01-31")) == [D("2026-12-28")])
pruefe("Sim: Bargeld bleibt am 26.12.", sim._termine(post, heute, D("2027-01-31"), bank=False) == [D("2026-12-26")])
post = {"datum": "2026-12-31", "wiederholung": 1, "anzahl": 0}
pruefe("Sim: monatlich 31.12. -> 4.1./31.1./28.2.", sim._termine(post, heute, D("2027-03-01")) ==
       [D("2027-01-04"), D("2027-02-01"), D("2027-03-01")], str(sim._termine(post, heute, D("2027-03-01"))))

# --- Tagesvorschau: Serie
serie = {"letzte": "2026-11-25", "intervall": 1, "tag": 25}
v = tag._naechste_vorkommen(serie, heute, D("2027-01-31"))
pruefe("Tag: Serie am 25.12. (Fr) -> 28.12.", v and v[0][0] == D("2026-12-28"), str(v))
print("Fehler:", FEHLER)
sys.exit(1 if FEHLER else 0)
