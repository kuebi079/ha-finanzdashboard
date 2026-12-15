"""Abgleich geplanter Einträge: der exakte Betrag gewinnt vor dem tolerant passenden (Regression: Rückstellung vs. Mobilfunk)."""
import datetime as dt
import importlib.util
import pathlib
import sqlite3
import sys

PFAD = pathlib.Path(__file__).resolve().parents[1] / "config/finanzen/finanzen_geplant.py"


def lade():
    spec = importlib.util.spec_from_file_location("finanzen_geplant", PFAD)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("CREATE TABLE buchungen (id INTEGER PRIMARY KEY, konto_id TEXT, datum TEXT, betrag REAL, gegenpartei TEXT, verwendungszweck TEXT, quelle TEXT, kategorie_id TEXT)")
    return con


def plan(con, m, datum, betrag, text, w, empfaenger=None):
    con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am, wiederholung, empfaenger) VALUES ('giro',?,?,?,'2026-01-01 00:00:00',?,?)",
                (datum, betrag, text, w, empfaenger))


def buchung(con, datum, betrag, text="x", zweck="", kat=None):
    con.execute("INSERT INTO buchungen (konto_id, datum, betrag, gegenpartei, verwendungszweck, quelle, kategorie_id) VALUES ('giro',?,?,?,?, 'bank',?)",
                (datum, betrag, text, zweck, kat))


def test_exakter_betrag_gewinnt():
    """Wie in der Produktion: Die Mobilfunk-Pläne sind schon zum 26./24.11. weitergerückt, ihre Oktober-Umsätze liegen noch
    im Suchfenster der Rückstellung (−120 €) und von Gas (−145 €). Früher wurden diese statt der echten Umsätze belegt."""
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-26", -118.40, "Mobilfunk", 1)
    plan(con, m, "2026-11-24", -143.60, "Festnetz", 1)
    plan(con, m, "2026-11-01", -120, "Rückstellung", 1)
    plan(con, m, "2026-11-01", -145, "Gas", 1)
    buchung(con, "2026-10-26", -118.40)
    buchung(con, "2026-10-26", -143.60)
    buchung(con, "2026-11-02", -120)
    buchung(con, "2026-11-02", -145)
    buchung(con, "2026-11-02", -146.20)
    m.abgleichen(con, dt.date(2026, 11, 2))
    d = {r["text"]: r["datum"] for r in con.execute("SELECT text, datum FROM geplant")}
    assert d == {"Mobilfunk": "2026-11-26", "Festnetz": "2026-11-24",
                 "Rückstellung": "2026-12-01", "Gas": "2026-12-01"}, d


def test_preisaenderung_wird_toleriert():
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-01", -29.9, "Fitnessstudio", 1)
    buchung(con, "2026-11-02", -30.5)
    m.abgleichen(con, dt.date(2026, 11, 2))
    assert con.execute("SELECT datum FROM geplant").fetchone()[0] == "2026-12-01"


def datum_von(con, text):
    return con.execute("SELECT datum FROM geplant WHERE text=?", (text,)).fetchone()[0]


def test_empfaenger_ignoriert_den_betrag():
    """Stromwerk: Planbetrag −75 €, gebucht wird mehr oder weniger. Das Stichwort ordnet zu, der Planbetrag bleibt."""
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-02", -75, "Strom Stromwerk", 1, "stromwerk")
    buchung(con, "2026-10-02", -88.12, "SW STROMWERK ENERGIE GMBH")   # Vormonat, außerhalb des Fensters
    m.abgleichen(con, dt.date(2026, 11, 12))
    assert datum_von(con, "Strom Stromwerk") == "2026-11-02"                    # noch nichts gebucht: wartet (kein stilles Weiterrücken vor Tag 20)
    buchung(con, "2026-11-15", -59.30, "SW STROMWERK ENERGIE GMBH")
    m.abgleichen(con, dt.date(2026, 11, 15))
    assert datum_von(con, "Strom Stromwerk") == "2026-12-02"
    assert con.execute("SELECT betrag FROM geplant").fetchone()[0] == -75


def test_empfaenger_trifft_nur_gleiches_vorzeichen_und_stichwort():
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-01", -29.9, "Fitnessstudio", 1, "fitwerk")
    buchung(con, "2026-11-02", 17.13, "Fitwerk GmbH")          # Gutschrift: falsches Vorzeichen
    buchung(con, "2026-11-02", -33.9, "Anderer Laden")          # falscher Empfänger
    m.abgleichen(con, dt.date(2026, 11, 2))
    assert datum_von(con, "Fitnessstudio") == "2026-11-01"
    buchung(con, "2026-11-02", -33.9, "Fitwerk GmbH", "Beitrag")
    m.abgleichen(con, dt.date(2026, 11, 2))
    assert datum_von(con, "Fitnessstudio") == "2026-12-01"


def test_stichwort_ohne_umsatz_rueckt_nach_20_tagen_weiter():
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-02", -75, "Strom Stromwerk", 1, "stromwerk")
    m.abgleichen(con, dt.date(2026, 11, 22))
    assert datum_von(con, "Strom Stromwerk") == "2026-11-02"
    m.abgleichen(con, dt.date(2026, 11, 23))
    assert datum_von(con, "Strom Stromwerk") == "2026-12-02"


def test_zu_fruehe_buchung_rueckt_trotzdem_weiter():
    """Umsatz kam vier Tage vor dem Termin (Wochenende): der Termin gilt als erledigt und rückt einen Monat weiter."""
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-01", -50, "Abo", 1)
    buchung(con, "2026-10-28", -50)
    m.abgleichen(con, dt.date(2026, 11, 2))
    assert datum_von(con, "Abo") == "2026-12-01"


def test_stichwort_zu_kurz():
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-01", -50, "Abo", 1)
    try:
        m.empfaenger_setzen(con, 1, "ab")
        raise AssertionError("hätte scheitern müssen")
    except m.GeplantFehler:
        pass
    assert m.empfaenger_setzen(con, 1, "  Stromwerk  Energie ")["empfaenger"] == "Stromwerk Energie"
    assert m.empfaenger_setzen(con, 1, "")["empfaenger"] == ""


def test_einmalig_wird_entfernt():
    m = lade()
    con = db()
    m._tabelle(con)
    plan(con, m, "2026-11-03", -27.45, "Streaming", 0)
    buchung(con, "2026-11-03", -27.45)
    r = m.abgleichen(con, dt.date(2026, 11, 3))
    assert r["entfernt"] == ["Streaming"]
    assert con.execute("SELECT COUNT(*) FROM geplant").fetchone()[0] == 0


def test_abgang_extra_konto_wird_gegen_zugang_auf_gegenkonto_abgeglichen():
    """Abgang auf einem Extra-Konto (GEGENKONTO): der echte Umsatz ist der Zugang mit umgekehrtem Vorzeichen auf dem Gegenkonto."""
    m = lade()
    m.GEGENKONTO = {"ruecklage": "giro"}
    con = db()
    m._tabelle(con)
    con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am, wiederholung) VALUES ('ruecklage','2026-11-03',-200,'Umbuchung','2026-01-01 00:00:00',0)")
    buchung(con, "2026-11-03", -200)       # Abgang auf dem Girokonto: darf den Eintrag nicht erledigen
    assert m.abgleichen(con, dt.date(2026, 11, 3))["entfernt"] == []
    buchung(con, "2026-11-03", 200)        # Zugang auf dem Girokonto: erledigt ihn
    assert m.abgleichen(con, dt.date(2026, 11, 3))["entfernt"] == ["Umbuchung"]


def test_vormerkbar_nach_kontotyp():
    """Erfassen: Giro, Gemeinschaftskonto und Extra-Konten mit Gegenkonto werden vorgemerkt, Bargeld und Karten direkt gebucht."""
    m = lade()
    m.GEGENKONTO = {}
    con = db()
    con.execute("CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT)")
    con.executemany("INSERT INTO konten VALUES (?,?,?)", [("giro", "Girokonto", "giro"), ("gemeinschaft", "Gemeinschaftskonto", "gemeinschaft"),
                    ("bargeld", "Bargeld", "bargeld"), ("karte", "Karte", "karte"), ("ruecklage", "Rücklage", "tagesgeld")])
    assert m.vormerkbar(con, "giro") and m.vormerkbar(con, "Gemeinschaftskonto")
    assert not m.vormerkbar(con, "bargeld") and not m.vormerkbar(con, "karte")
    assert not m.vormerkbar(con, "ruecklage")          # Extra-Konto ohne Gegenkonto
    m.GEGENKONTO = {"ruecklage": "giro"}
    assert m.vormerkbar(con, "ruecklage")              # mit Gegenkonto
    try:
        m.vormerkbar(con, "gibtesnicht")
    except m.GeplantFehler:
        pass
    else:
        raise AssertionError("unbekanntes Konto muss abgelehnt werden")


def test_text_abgleich_cent_abweichung_und_praefix():
    """Regression 13.12.2026: Vormerkung „Philips Hue Webstore“ −14,95 € (02.12.) gegen Buchung „VISA PHILIPS HUE WEBSTORE“
    −14,94 € (01.12.): Cent-Abweichung und Präfix dürfen den Abgleich nicht verhindern."""
    m = lade()
    con = db()
    m._tabelle(con)
    con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am, wiederholung) VALUES ('giro','2026-12-02',-14.95,'Philips Hue Webstore','2026-12-02 09:00:00',0)")
    buchung(con, "2026-12-01", -14.94, "VISA PHILIPS HUE WEBSTORE")
    m.abgleichen(con, dt.date(2026, 12, 13))
    assert con.execute("SELECT COUNT(*) FROM geplant").fetchone()[0] == 0


def test_text_abgleich_lehnt_ab():
    """Anderer Händler, zu kurzer Text, zu große Abweichung, wiederkehrend und zu spät angelegt bleiben stehen."""
    m = lade()
    con = db()
    m._tabelle(con)
    ins = "INSERT INTO geplant (konto_id, datum, betrag, text, erstellt_am, wiederholung) VALUES ('giro','2026-12-02',?,?,?,?)"
    con.execute(ins, (-14.95, "Amazon", "2026-12-02 09:00:00", 0))
    con.execute(ins, (-14.95, "Hue", "2026-12-02 09:00:00", 0))
    con.execute(ins, (-16.50, "Philips Hue Webstore", "2026-12-02 09:00:00", 0))
    con.execute(ins, (-14.95, "Philips Hue Webstore", "2026-12-08 09:00:00", 0))
    con.execute(ins, (-14.95, "Philips Hue Webstore", "2026-12-02 09:00:00", 1))
    buchung(con, "2026-12-01", -14.94, "VISA PHILIPS HUE WEBSTORE")
    m.abgleichen(con, dt.date(2026, 12, 4))
    assert con.execute("SELECT COUNT(*) FROM geplant WHERE wiederholung=0").fetchone()[0] == 4


def test_toleranz_nimmt_keine_buchung_anderer_kategorie():
    """ETF-Sparplan 1 (265 €, Sparen + Anlegen) darf nicht die Targo-Rate (263,56 €, Kreditkategorie) als erledigt nehmen,
    nur weil sie innerhalb von 3 % liegt. Ohne Kategorie an der Buchung (noch unzugeordnet) oder bei gleicher Kategorie gilt die Toleranz weiter."""
    m = lade()
    con = db()
    m._tabelle(con)
    ins = "INSERT INTO geplant (konto_id, datum, betrag, text, kategorie_id, erstellt_am, wiederholung) VALUES ('giro',?,?,?,?,'2026-12-01 00:00:00',1)"
    con.execute(ins, ("2026-12-15", -265, "ETF-Sparplan 1", "sparen_und_anlegen"))
    buchung(con, "2026-12-15", -263.56, "TARGOBANK AG", kat="targo_kredit")
    m.abgleichen(con, dt.date(2026, 12, 15))
    assert datum_von(con, "ETF-Sparplan 1") == "2026-12-15"
    buchung(con, "2026-12-15", -264.0, "Broker", kat="sparen_und_anlegen")          # gleiche Kategorie: Toleranz greift
    m.abgleichen(con, dt.date(2026, 12, 15))
    assert datum_von(con, "ETF-Sparplan 1") == "2027-01-15"


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("ok", n)
