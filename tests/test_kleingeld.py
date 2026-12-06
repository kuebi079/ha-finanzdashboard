import datetime as dt
import importlib.util
import pathlib
import sqlite3
import pytest

PFAD = pathlib.Path(__file__).resolve().parents[1] / "config/finanzen/finanzen_geplant.py"
HEUTE = dt.date(2026, 12, 6)


def lade():
    spec = importlib.util.spec_from_file_location("finanzen_geplant", PFAD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture
def m():
    return lade()


@pytest.fixture
def con(m):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT)")
    c.execute("CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT)")
    c.execute("CREATE TABLE buchungen (id INTEGER PRIMARY KEY, konto_id TEXT, datum TEXT, betrag REAL, gegenpartei TEXT, verwendungszweck TEXT, kategorie_id TEXT, quelle TEXT)")
    c.executemany("INSERT INTO konten VALUES (?,?,?)", [("giro", "Girokonto", "giro"), ("gem", "Gemeinschaftskonto", "gemeinschaft")])
    m._tabelle(c)
    return c


def bank(con, datum, betrag, gp, zweck=""):
    con.execute("INSERT INTO buchungen (konto_id, datum, betrag, gegenpartei, verwendungszweck, quelle) VALUES ('giro',?,?,?,?,'bank')",
                (datum, betrag, gp, zweck))


def frueh(con):
    con.execute("UPDATE geplant SET erstellt_am='2026-11-01 00:00:00'")


def alle(con):
    return [dict(r) for r in con.execute("SELECT * FROM geplant ORDER BY id")]


@pytest.mark.parametrize("betrag,rest", [(7.00, 3.00), (3.50, 1.50), (11.16, 3.84), (14.94, 0.06), (2.49, 2.51),
                                         (40.89, 4.11), (4.00, 1.00), (6.00, 4.00), (17.99, 2.01), (111.49, 3.51),
                                         (5.00, 0.0), (20.00, 0.0), (25.00, 0.0), (0.01, 4.99), (1234.56, 0.44)])
def test_betrag_wie_echte_buchungen(m, betrag, rest):
    assert m.kleingeld_betrag(betrag) == rest
    assert m.kleingeld_betrag(-betrag) == rest


def test_zahlart(m):
    assert m.ist_karte("Visa") and m.ist_karte("girocard") and m.ist_karte("GiroCard")
    assert not m.ist_karte("Keine Karte") and not m.ist_karte(None) and not m.ist_karte("")


def test_anlegen_gleicher_tag_und_wiederholung(m, con):
    h = m.anlegen(con, "2026-12-07", "Girokonto", "11,16", "Bäcker", "ausgabe", None, "monatlich")
    r = m.kleingeld_anlegen(con, h["id"], None, HEUTE)
    assert r["kleingeld"]["betrag"] == -3.84 and r["kleingeld"]["datum"] == "2026-12-07"
    z = alle(con)[1]
    assert z["text"] == "Kleingeld Plus - Sparen" and z["konto_id"] == "giro" and z["wiederholung"] == 1 and z["kleingeld_zu"] == h["id"]


def test_glatt_einnahme_und_anderes_konto(m, con):
    assert m.kleingeld_anlegen(con, m.anlegen(con, "2026-12-07", "giro", 5, "x")["id"], None, HEUTE)["grund"] == "glatt"
    assert m.kleingeld_anlegen(con, m.anlegen(con, "2026-12-07", "giro", 3, "x", "einnahme")["id"], None, HEUTE)["grund"] == "keine_ausgabe"
    assert m.kleingeld_anlegen(con, m.anlegen(con, "2026-12-07", "gem", 3, "x")["id"], None, HEUTE)["grund"] == "konto"
    assert len(alle(con)) == 3


def test_saldo_aus_vorschau(m):
    tage = [{"d": "2026-12-05", "s": 10}, {"d": "2026-12-06", "s": 100}, {"d": "2026-12-08", "s": 30}, {"d": "2026-12-09", "s": 500}]
    assert m.kleingeld_saldo(tage, "2026-12-01", 50, HEUTE) == 50          # Vergangenheit zählt als heute
    assert m.kleingeld_saldo(tage, "2026-12-08", 11, HEUTE) == 19
    assert m.kleingeld_saldo(tage, "2026-12-07", 1, HEUTE) == 99            # Lücke: letzter Tag davor
    assert m.kleingeld_saldo(tage, "2027-12-31", 0, HEUTE) == 500           # hinter der Vorschau: letzter Tag
    assert m.kleingeld_saldo([], "2026-12-08", 1, HEUTE) is None
    assert m.kleingeld_saldo([{"d": "2026-12-08"}, "kaputt"], "2026-12-08", 1, HEUTE) is None


def test_unter_mindeststand_kein_kleingeld(m, con):
    vorschau = {"giro": {"tage": [{"d": "2026-12-06", "s": 200}, {"d": "2026-12-10", "s": 30}]}}
    h = m.anlegen(con, "2026-12-10", "giro", "11,16", "Bäcker")
    r = m.kleingeld_anlegen(con, h["id"], vorschau, HEUTE)
    assert r["kleingeld"] is None and r["grund"] == "mindeststand" and r["saldo"] == 18.84
    h2 = m.anlegen(con, "2026-12-07", "giro", "11,16", "Bäcker")          # am 07. noch 200 €
    assert m.kleingeld_anlegen(con, h2["id"], vorschau, HEUTE)["kleingeld"]["betrag"] == -3.84
    h3 = m.anlegen(con, "2026-12-10", "giro", "10,00", "genau 20 bleibt")
    assert m.kleingeld_anlegen(con, h3["id"], vorschau, HEUTE)["grund"] == "glatt"
    h4 = m.anlegen(con, "2026-12-10", "giro", "9,99", "20,01 bleibt")
    assert m.kleingeld_anlegen(con, h4["id"], vorschau, HEUTE)["kleingeld"]["betrag"] == -0.01


def test_abgleich_nur_gegen_kleingeld_buchung(m, con):
    h = m.anlegen(con, "2026-11-30", "giro", "7,00", "Mobilfunk")
    m.kleingeld_anlegen(con, h["id"], None, HEUTE)
    frueh(con)
    # fremde 3,00-Buchung darf die Kleingeld-Vormerkung nicht erledigen, die Kleingeld-Buchung nicht die Kartenzahlung
    bank(con, "2026-12-01", -3.00, "VISA KIOSK")
    m.abgleichen(con, dt.date(2026, 12, 1))
    assert [g["text"] for g in alle(con)] == ["Mobilfunk", "Kleingeld Plus - Sparen"]
    bank(con, "2026-12-02", -7.00, "VISA MOBILFUNK AG")
    bank(con, "2026-12-02", -3.00, "Kleingeld Plus - Sparen", "Überweisung / Aus Kauf 7,00- bei MOBILFUNK")
    r = m.abgleichen(con, dt.date(2026, 12, 2))
    assert alle(con) == [] and sorted(r["entfernt"]) == ["Kleingeld Plus - Sparen", "Mobilfunk"]


def test_normale_vormerkung_nimmt_keine_kleingeld_buchung(m, con):
    m.anlegen(con, "2026-12-01", "giro", "2,51", "Kiosk")
    frueh(con)
    bank(con, "2026-12-01", -2.51, "Kleingeld Plus - Sparen")
    m.abgleichen(con, dt.date(2026, 12, 2))
    assert [g["text"] for g in alle(con)] == ["Kiosk"]


def test_zwei_gleiche_kleingeld_betraege(m, con):
    for t in ("WOW A", "WOW B"):
        m.kleingeld_anlegen(con, m.anlegen(con, "2026-11-28", "giro", "2,49", t)["id"], None, HEUTE)
    frueh(con)
    bank(con, "2026-12-01", -2.51, "Kleingeld Plus - Sparen")
    m.abgleichen(con, dt.date(2026, 12, 1))
    assert sum(1 for g in alle(con) if g["text"] == "Kleingeld Plus - Sparen") == 1   # eine Buchung erledigt nur eine
    bank(con, "2026-12-01", -2.51, "Kleingeld Plus - Sparen")
    m.abgleichen(con, dt.date(2026, 12, 1))
    assert sum(1 for g in alle(con) if g["text"] == "Kleingeld Plus - Sparen") == 0


def test_verfall_ohne_buchung(m, con):
    h = m.anlegen(con, "2026-11-28", "giro", "11,16", "Bäcker")
    m.kleingeld_anlegen(con, h["id"], None, HEUTE)
    m.abgleichen(con, dt.date(2026, 12, 5))      # 7 Tage: bleibt
    assert len(alle(con)) == 2
    r = m.abgleichen(con, dt.date(2026, 12, 6))  # 8 Tage: Kleingeld verfällt, die Kartenzahlung bleibt
    assert [g["text"] for g in alle(con)] == ["Bäcker"] and r["entfernt"] == ["Kleingeld Plus - Sparen"]


def test_wiederkehrend_verfaellt_nicht_rueckt_weiter(m, con):
    h = m.anlegen(con, "2026-11-01", "giro", "17,99", "DAZN", wiederholung="monatlich")
    m.kleingeld_anlegen(con, h["id"], None, HEUTE)
    m.abgleichen(con, dt.date(2026, 11, 20))
    assert [g["datum"] for g in alle(con)] == ["2026-12-01", "2026-12-01"]


def test_loeschen_und_datum_ziehen_kleingeld_mit(m, con):
    h = m.anlegen(con, "2026-12-07", "giro", "11,16", "Bäcker")
    m.kleingeld_anlegen(con, h["id"], None, HEUTE)
    m.datum_aendern(con, h["id"], "2026-12-09")
    assert [g["datum"] for g in alle(con)] == ["2026-12-09", "2026-12-09"]
    m.loeschen(con, h["id"])
    assert alle(con) == []


def test_kleingeld_einzeln_loeschen_laesst_karte(m, con):
    h = m.anlegen(con, "2026-12-07", "giro", "11,16", "Bäcker")
    k = m.kleingeld_anlegen(con, h["id"], None, HEUTE)["kleingeld"]["id"]
    m.loeschen(con, k)
    assert [g["text"] for g in alle(con)] == ["Bäcker"]


def test_alte_tabelle_bekommt_spalte(m):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE geplant (id INTEGER PRIMARY KEY AUTOINCREMENT, konto_id TEXT NOT NULL, datum TEXT NOT NULL, betrag REAL NOT NULL, text TEXT NOT NULL, kategorie_id TEXT, erstellt_am TEXT NOT NULL)")
    m._tabelle(c)
    assert "kleingeld_zu" in [r[1] for r in c.execute("PRAGMA table_info(geplant)")]
