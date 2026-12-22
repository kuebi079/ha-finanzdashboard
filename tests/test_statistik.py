import datetime as dt
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "finanzen"))
import finanzen_statistik as fs  # noqa: E402

D = dt.date


# --------------------------------------------------------------------------- Task 2: Periodenrechnung
def test_perioden_november_2026():
    p = fs.perioden(D(2026, 11, 1), D(2026, 11, 30))
    assert p["tage"] == 30
    assert p["wochen"] == pytest.approx(30 / 7)
    assert p["monate"] == pytest.approx(1.0)
    assert p["quartale"] == pytest.approx(1 / 3)
    assert p["jahre"] == pytest.approx(1 / 12)


def test_perioden_ganzes_jahr():
    p = fs.perioden(D(2026, 1, 1), D(2026, 12, 31))
    assert p["tage"] == 365
    assert p["monate"] == pytest.approx(12.0)
    assert p["jahre"] == pytest.approx(1.0)


def test_perioden_teilmonate_nach_tagen_gewichtet():
    p = fs.perioden(D(2026, 11, 15), D(2026, 12, 14))
    assert p["monate"] == pytest.approx(16 / 30 + 14 / 31)


def test_perioden_ein_tag():
    assert fs.perioden(D(2026, 11, 15), D(2026, 11, 15))["tage"] == 1


def test_perioden_von_nach_bis():
    with pytest.raises(ValueError):
        fs.perioden(D(2026, 11, 16), D(2026, 11, 15))


# --------------------------------------------------------------------------- Fixture (Schema wie im Produktivsystem)
import sqlite3  # noqa: E402


@pytest.fixture
def con():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT, aktiv INTEGER DEFAULT 1, sortierung INTEGER, sync INTEGER);
        CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT, gruppe TEXT, aktiv INTEGER DEFAULT 1, sortierung INTEGER, ziel_konto TEXT);
        CREATE TABLE buchungen (id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT, konto_id TEXT, betrag REAL, gegenpartei TEXT,
            verwendungszweck TEXT, kategorie_id TEXT, kategorie_quelle TEXT, quelle TEXT, notiz TEXT, erstellt_am TEXT,
            geaendert_am TEXT, gegen_ende TEXT, gegenkonto_id TEXT, vorgemerkt INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE eigene_konten (ende TEXT, name TEXT);
        INSERT INTO konten VALUES ('giro','Girokonto','giro',1,1,1), ('gk','Gemeinschaftskonto','gemeinschaft',1,2,1),
                                  ('bar','Bargeld','bargeld',1,3,0);
        INSERT INTO kategorien VALUES ('brot','Brot','variabel',1,1,NULL), ('umb','Umbuchung','umbuchung',1,2,NULL),
                                      ('gehalt','Gehalt','einnahme',1,3,NULL);
        INSERT INTO eigene_konten VALUES ('1234','Extrakonto');
    """)
    yield c
    c.close()


def buche(con, datum, betrag, gegenpartei, kat=None, konto="giro", zweck=None, ende=None, gegenkonto=None, vorgemerkt=0, notiz=None):
    con.execute("INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck, kategorie_id, quelle, gegen_ende,"
                " gegenkonto_id, vorgemerkt, notiz) VALUES (?,?,?,?,?,?, 'bank', ?,?,?,?)",
                (datum, konto, betrag, gegenpartei, zweck, kat, ende, gegenkonto, vorgemerkt, notiz))


def regel(**kw):
    r = {"gegenparteien": [], "stichwoerter": [], "ausschluesse": [], "verwendungszweck": False}
    r.update(kw)
    return r


# --------------------------------------------------------------------------- Task 3: Auswahl und Trefferliste
def test_normalisiere():
    assert fs.normalisiere("  BÄCKER  Müller ß ") == "backer muller ss"
    assert fs.normalisiere(None) == ""


def test_exakte_auswahl_zwei_gegenparteien_ueber_zwei_konten(con):
    buche(con, "2026-11-02", -5.0, "Bäcker A")
    buche(con, "2026-11-03", -3.0, "Bäcker A", konto="gk")
    buche(con, "2026-11-04", -4.0, "Bäcker B")
    buche(con, "2026-11-05", -20.0, "Rewe")
    rows = fs.auswahl(con, regel(gegenparteien=["Bäcker A", "Bäcker B"], konten=["giro", "gk"]))
    assert len(rows) == 3
    assert sum(r["betrag"] for r in rows) == pytest.approx(-12.0)


def test_stichwort_ignoriert_gross_klein_und_umlaute(con):
    buche(con, "2026-11-02", -1.0, "BÄCKER Müller")
    buche(con, "2026-11-02", -2.0, "Backerei Schmidt")
    buche(con, "2026-11-02", -3.0, "Baecker Z")
    rows = fs.auswahl(con, regel(stichwoerter=["backer"]))
    assert sorted(r["betrag"] for r in rows) == [-2.0, -1.0]


def test_stichwort_mit_umlaut_findet_bankschreibweise_ae(con):
    buche(con, "2026-11-02", -1.0, "VISA DER BAECKER MUSTER GMB")
    buche(con, "2026-11-02", -2.0, "Bäcker Müller")
    buche(con, "2026-11-02", -3.0, "Tankstelle")
    assert sorted(r["betrag"] for r in fs.auswahl(con, regel(stichwoerter=["bäcker"]))) == [-2.0, -1.0]
    assert sorted(r["betrag"] for r in fs.auswahl(con, regel(stichwoerter=["baecker"]))) == [-2.0, -1.0]
    assert [g["name"] for g in fs.gegenparteien(con, "Bäcker")] == ["Bäcker Müller", "VISA DER BAECKER MUSTER GMB"]


def test_stichwort_verwendungszweck_nur_mit_schalter(con):
    buche(con, "2026-11-02", -9.0, "PayPal", zweck="AMAZON Bestellung 123")
    assert fs.auswahl(con, regel(stichwoerter=["amazon"])) == []
    assert len(fs.auswahl(con, regel(stichwoerter=["amazon"], verwendungszweck=True))) == 1


def test_ausschluss_entfernt_gegenpartei(con):
    buche(con, "2026-11-02", -1.0, "Bäcker A")
    buche(con, "2026-11-02", -2.0, "Bäcker B")
    rows = fs.auswahl(con, regel(stichwoerter=["bäcker"], ausschluesse=["bäcker b"]))
    assert [r["gegenpartei"] for r in rows] == ["Bäcker A"]


def test_umbuchung_kategorie_ausgeschlossen(con):
    buche(con, "2026-11-02", -50.0, "Max Muster", kat="umb")
    buche(con, "2026-11-03", -5.0, "Max Muster", kat="brot")
    assert [r["betrag"] for r in fs.auswahl(con, regel(gegenparteien=["Max Muster"]))] == [-5.0]


def test_eigenueberweisung_ohne_kategorie_ausgeschlossen(con):
    buche(con, "2026-11-02", -50.0, "Max Muster", ende="1234")
    buche(con, "2026-11-03", -5.0, "Max Muster")
    assert [r["betrag"] for r in fs.auswahl(con, regel(gegenparteien=["Max Muster"]))] == [-5.0]


def test_bargeldkonto_ausgeschlossen(con):
    buche(con, "2026-11-02", -4.0, "Bäcker A", konto="bar")
    buche(con, "2026-11-02", -5.0, "Bäcker A")
    assert [r["betrag"] for r in fs.auswahl(con, regel(gegenparteien=["Bäcker A"]))] == [-5.0]


def test_keine_doppelten_buchungen(con):
    buche(con, "2026-11-02", -1.0, "Bäcker A")
    buche(con, "2026-11-02", -2.0, "Bäcker B")
    rows = fs.auswahl(con, regel(gegenparteien=["Bäcker A"], stichwoerter=["bäcker"]))
    assert len(rows) == 2


def test_leeres_stichwort_ignoriert(con):
    buche(con, "2026-11-02", -1.0, "Bäcker A")
    assert fs.auswahl(con, regel(stichwoerter=["", "   "])) == []


def test_sonderzeichen_im_stichwort_werden_woertlich_gesucht(con):
    buche(con, "2026-11-02", -1.0, "100% Bio")
    buche(con, "2026-11-02", -2.0, "A_B")
    buche(con, "2026-11-02", -3.0, "O'Brien")
    buche(con, "2026-11-02", -4.0, "Rewe")
    assert [r["betrag"] for r in fs.auswahl(con, regel(stichwoerter=["%"]))] == [-1.0]
    assert [r["betrag"] for r in fs.auswahl(con, regel(stichwoerter=["_"]))] == [-2.0]
    assert [r["betrag"] for r in fs.auswahl(con, regel(stichwoerter=["'"]))] == [-3.0]


def test_gegenpartei_null_und_leer_nicht_in_liste(con):
    buche(con, "2026-11-02", -1.0, None)
    buche(con, "2026-11-02", -1.0, "  ")
    buche(con, "2026-11-02", -1.0, "Rewe")
    assert fs.gegenparteien(con) == [{"name": "Rewe", "anzahl": 1}]


def test_gegenparteien_suche_limit_und_reihenfolge(con):
    for n in ("Zeta", "Äpfel Markt", "Bäcker A", "Bäcker B"):
        buche(con, "2026-11-02", -1.0, n)
    buche(con, "2026-11-03", -1.0, "Bäcker A")
    assert [g["name"] for g in fs.gegenparteien(con)] == ["Äpfel Markt", "Bäcker A", "Bäcker B", "Zeta"]
    assert [g["name"] for g in fs.gegenparteien(con, suche="BAECK")] == ["Bäcker A", "Bäcker B"]  # ae-Schreibweise der Banken findet Umlaut
    assert fs.gegenparteien(con, suche="backer") == [{"name": "Bäcker A", "anzahl": 2}, {"name": "Bäcker B", "anzahl": 1}]
    assert len(fs.gegenparteien(con, limit=2)) == 2


def test_trefferliste_je_gegenpartei(con):
    buche(con, "2026-11-02", -5.0, "Bäcker A")
    buche(con, "2026-11-03", -3.0, "Bäcker A")
    buche(con, "2026-11-04", -4.0, "Bäcker B")
    assert fs.trefferliste(con, regel(stichwoerter=["bäcker"])) == [
        {"name": "Bäcker A", "anzahl": 2, "summe": -8.0}, {"name": "Bäcker B", "anzahl": 1, "summe": -4.0}]


# --------------------------------------------------------------------------- Task 4: Berechnung
HEUTE = D(2026, 11, 15)


def berechne(con, r=None, von=None, bis=None):
    return fs.berechne(con, r or regel(gegenparteien=["Bäcker A"]), von, bis, heute=HEUTE)


def test_beispiel_20_euro_november(con):
    for tag, b in (("2026-11-07", -5.0), ("2026-11-14", -7.5), ("2026-11-21", -7.5)):
        buche(con, tag, b, "Bäcker A")
    z = fs.berechne(con, regel(gegenparteien=["Bäcker A"]), "2026-11-01", "2026-11-30", heute=D(2026, 12, 15))["zeitraum"]
    assert z["summe"] == 20.00
    assert z["anzahl"] == 3
    assert z["avg_woche"] == 4.67
    assert z["avg_monat"] == 20.00
    assert z["avg_quartal"] == 60.00
    assert z["avg_jahr"] == 240.00


def test_rueckzahlung_mindert_summe(con):
    buche(con, "2026-11-02", -30.0, "Bäcker A")
    buche(con, "2026-11-03", 10.0, "Bäcker A")
    e = berechne(con, von="2026-11-01", bis="2026-11-30")
    assert e["art"] == "ausgaben"
    assert e["zeitraum"]["summe"] == 20.00


def test_einnahmen_mit_hinweis(con):
    buche(con, "2026-11-02", 1000.0, "Arbeitgeber", kat="gehalt")
    e = berechne(con, regel(gegenparteien=["Arbeitgeber"]), "2026-11-01", "2026-11-30")
    assert e["art"] == "einnahmen"
    assert e["hinweis"] == "Einnahmen"
    assert e["zeitraum"]["summe"] == 1000.00


def test_leerer_filter_erste_buchung_bis_heute(con):
    buche(con, "2026-10-01", -10.0, "Bäcker A")
    buche(con, "2026-09-01", -99.0, "Rewe")
    z = berechne(con)["zeitraum"]
    assert (z["von"], z["bis"]) == ("2026-10-01", "2026-11-15")


def test_bis_in_zukunft_wird_auf_heute_gekappt(con):
    buche(con, "2026-11-01", -10.0, "Bäcker A")
    assert berechne(con, von="2026-11-01", bis="2027-01-31")["zeitraum"]["bis"] == "2026-11-15"


def test_feste_fenster_unabhaengig_vom_filter(con):
    buche(con, "2025-12-20", -10.0, "Bäcker A")
    buche(con, "2026-03-01", -20.0, "Bäcker A")
    e = berechne(con, von="2025-01-01", bis="2025-01-31")
    assert e["jahr_laufend"]["von"] == "2026-01-01" and e["jahr_laufend"]["bis"] == "2026-11-15"
    assert e["jahr_laufend"]["summe"] == 20.00
    assert e["rollierend_12m"]["von"] == "2025-11-16" and e["rollierend_12m"]["bis"] == "2026-11-15"
    assert e["rollierend_12m"]["summe"] == 30.00
    assert set(e["rollierend_12m"]) == {"von", "bis", "summe", "avg_woche", "avg_monat"}


def test_von_nach_bis_liefert_meldung(con):
    buche(con, "2026-11-01", -10.0, "Bäcker A")
    e = berechne(con, von="2026-11-30", bis="2026-11-01")
    assert "Von" in e["meldung"]
    assert e["zeitraum"]["summe"] == 0.0


def test_keine_buchungen_liefert_meldung(con):
    e = berechne(con)
    assert e["meldung"] == "Keine Buchungen in der Auswahl"
    assert e["zeitraum"]["summe"] == 0.0 and e["zeitraum"]["avg_woche"] == 0.0


def test_zeitraum_ohne_buchungen_liefert_meldung(con):
    buche(con, "2026-11-01", -10.0, "Bäcker A")
    e = berechne(con, von="2026-01-01", bis="2026-01-31")
    assert e["meldung"] == "Keine Buchungen im Zeitraum"
    assert e["zeitraum"]["anzahl"] == 0


def test_datenbeginn_hinweis_fenster_laenger_als_historie(con):
    buche(con, "2026-07-28", -2.0, "Kiosk")  # erste Buchung des Kontos (anderer Händler)
    buche(con, "2026-11-01", -10.0, "Bäcker A")
    e = berechne(con, von="2026-07-01", bis="2026-11-15")
    assert e["daten_ab"] == "2026-07-28"
    assert e["daten_luecke"] == {"zeitraum": True, "jahr_laufend": True, "rollierend_12m": True}


def test_datenbeginn_kein_hinweis_wenn_historie_reicht(con):
    buche(con, "2025-01-05", -2.0, "Kiosk")
    buche(con, "2026-11-01", -10.0, "Bäcker A")
    e = berechne(con, von="2026-11-01", bis="2026-11-15")
    assert e["daten_ab"] == "2025-01-05"
    assert e["daten_luecke"] == {"zeitraum": False, "jahr_laufend": False, "rollierend_12m": False}


def test_datenbeginn_leerer_filter_ist_keine_luecke(con):
    buche(con, "2026-07-28", -2.0, "Kiosk")
    buche(con, "2026-11-01", -10.0, "Bäcker A")
    assert berechne(con)["daten_luecke"]["zeitraum"] is False


def test_datenbeginn_gilt_fuer_gewaehlte_konten(con):
    buche(con, "2026-01-02", -2.0, "Kiosk", konto="gk")
    buche(con, "2026-11-01", -10.0, "Bäcker A")
    assert berechne(con)["daten_ab"] == "2026-11-01"
    e = berechne(con, regel(gegenparteien=["Bäcker A"], konten=["giro", "gk"]), "2026-01-01", "2026-11-15")
    assert e["daten_ab"] == "2026-01-02"


def test_datenbeginn_ohne_buchungen(con):
    e = berechne(con)
    assert e["daten_ab"] is None
    assert e["daten_luecke"] == {"zeitraum": False, "jahr_laufend": False, "rollierend_12m": False}


def umsaetze(con, r=None, von=None, bis=None, limit=300):
    return fs.umsaetze(con, r or regel(gegenparteien=["Bäcker A"]), von, bis, heute=HEUTE, limit=limit)


def test_umsaetze_neueste_zuerst_mit_zweck_und_konto(con):
    buche(con, "2026-11-03", -5.0, "Bäcker A", zweck="Brötchen")
    buche(con, "2026-11-10", -7.5, "Bäcker A", konto="gk")
    u = umsaetze(con, regel(gegenparteien=["Bäcker A"], konten=["giro", "gk"]), "2026-11-01", "2026-11-30")
    assert [z["datum"] for z in u["zeilen"]] == ["2026-11-10", "2026-11-03"]
    assert u["zeilen"][1] == {"datum": "2026-11-03", "betrag": 5.0, "gegenpartei": "Bäcker A", "verwendungszweck": "Brötchen",
                              "konto": "Girokonto", "notiz": "", "bestellnr": None}
    assert u["zeilen"][0]["konto"] == "Gemeinschaftskonto"
    assert u["anzahl"] == 2 and u["angezeigt"] == 2


def test_umsaetze_zweck_zeigt_nur_verwendungszweck_der_bank(con):
    roh = "mandatereference:abc123,creditorid:DE00ZZZ00000000000,remittanceinformation:000-0000000 AMZN Mktp DE XXXXX"
    buche(con, "2026-11-03", -5.0, "Bäcker A", zweck=roh)
    buche(con, "2026-11-04", -5.0, "Bäcker A", zweck="Brötchen " + "x" * 300)
    buche(con, "2026-11-05", -5.0, "Bäcker A", zweck=None)
    z = {r["datum"]: r["verwendungszweck"] for r in umsaetze(con, None, "2026-11-01", "2026-11-30")["zeilen"]}
    assert z["2026-11-03"] == "000-0000000 AMZN Mktp DE XXXXX"
    assert len(z["2026-11-04"]) == 160 and z["2026-11-04"].endswith("…")
    assert z["2026-11-05"] == ""


def test_umsaetze_summe_gleich_ergebnis_und_rueckzahlung_negativ(con):
    buche(con, "2026-11-03", -10.0, "Bäcker A")
    buche(con, "2026-11-05", 4.0, "Bäcker A")  # Erstattung
    buche(con, "2026-10-05", -99.0, "Bäcker A")  # außerhalb
    u = umsaetze(con, None, "2026-11-01", "2026-11-30")
    assert [z["betrag"] for z in u["zeilen"]] == [-4.0, 10.0]
    assert round(sum(z["betrag"] for z in u["zeilen"]), 2) == berechne(con, None, "2026-11-01", "2026-11-30")["zeitraum"]["summe"] == 6.0


def test_umsaetze_einnahmen_positiv(con):
    buche(con, "2026-11-01", 2000.0, "Arbeitgeber")
    u = umsaetze(con, regel(gegenparteien=["Arbeitgeber"]), "2026-11-01", "2026-11-30")
    assert u["zeilen"][0]["betrag"] == 2000.0


def test_umsaetze_ausschluss_und_leerer_filter(con):
    buche(con, "2026-11-01", -1.0, "Bäcker A")
    buche(con, "2026-11-02", -2.0, "Bäcker B")
    u = umsaetze(con, regel(stichwoerter=["bäcker"], ausschluesse=["Bäcker B"]))
    assert [z["gegenpartei"] for z in u["zeilen"]] == ["Bäcker A"]


def test_umsaetze_limit_meldet_gesamtanzahl(con):
    for tag in range(1, 6):
        buche(con, f"2026-11-0{tag}", -1.0, "Bäcker A")
    u = umsaetze(con, None, "2026-11-01", "2026-11-30", limit=2)
    assert u["anzahl"] == 5 and u["angezeigt"] == 2 and [z["datum"] for z in u["zeilen"]] == ["2026-11-05", "2026-11-04"]


def test_umsaetze_leer_bei_ungueltigem_zeitraum_oder_ohne_auswahl(con):
    buche(con, "2026-11-01", -1.0, "Bäcker A")
    assert umsaetze(con, None, "2026-11-30", "2026-11-01")["zeilen"] == []
    assert umsaetze(con, regel())["zeilen"] == [] and umsaetze(con, regel())["anzahl"] == 0


def test_umsaetze_ist_fuer_den_wrapper_freigegeben():
    import re
    wrapper = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "pyscript", "finanzen_statistik.py"), encoding="utf-8").read()
    benutzt = set(re.findall(r'_s\("([a-z_]+)"', wrapper))
    assert benutzt and benutzt <= set(fs.ERLAUBT), benutzt - set(fs.ERLAUBT)


# --------------------------------------------------------------------------- Task 5: Speichern und Laden
def test_speichern_und_laden_round_trip(con):
    fs.statistiken_tabelle(con)
    r = regel(gegenparteien=["Bäcker A", "Bäcker B"], stichwoerter=["brötchen"], ausschluesse=["Bäcker C"], verwendungszweck=True)
    assert fs.stat_speichern(con, "Bäcker", r, "2026-01-01", None) == {"ok": True, "existiert": False}
    assert fs.stat_laden(con, "Bäcker") == {"name": "Bäcker", "regel": r, "von": "2026-01-01", "bis": None}


def test_name_unabhaengig_von_gross_klein_und_umlauten(con):
    fs.statistiken_tabelle(con)
    fs.stat_speichern(con, "Bäcker", regel(), None, None)
    assert fs.stat_speichern(con, "bäcker", regel(), None, None) == {"ok": False, "existiert": True}
    assert fs.stat_liste(con) == ["Bäcker"]
    assert fs.stat_laden(con, "BÄCKER")["name"] == "Bäcker"


def test_ueberschreiben_nur_mit_flag(con):
    fs.statistiken_tabelle(con)
    fs.stat_speichern(con, "Amazon", regel(stichwoerter=["amazon"]), None, None)
    assert fs.stat_speichern(con, "Amazon", regel(stichwoerter=["amzn"]), None, None)["ok"] is False
    assert fs.stat_laden(con, "Amazon")["regel"]["stichwoerter"] == ["amazon"]
    assert fs.stat_speichern(con, "Amazon", regel(stichwoerter=["amzn"]), None, None, ueberschreiben=True)["ok"] is True
    assert fs.stat_laden(con, "Amazon")["regel"]["stichwoerter"] == ["amzn"]


def test_leerer_name(con):
    fs.statistiken_tabelle(con)
    with pytest.raises(ValueError):
        fs.stat_speichern(con, "   ", regel(), None, None)


def test_liste_alphabetisch_und_laden_unbekannt(con):
    fs.statistiken_tabelle(con)
    for n in ("Zeta", "Äpfel", "Amazon"):
        fs.stat_speichern(con, n, regel(), None, None)
    assert fs.stat_liste(con) == ["Amazon", "Äpfel", "Zeta"]
    assert fs.stat_laden(con, "gibtsnicht") is None


def test_umbenennen(con):
    fs.statistiken_tabelle(con)
    fs.stat_speichern(con, "Bäcker", regel(), None, None)
    fs.stat_speichern(con, "Amazon", regel(), None, None)
    assert fs.stat_umbenennen(con, "Bäcker", "amazon") == {"ok": False, "existiert": True}
    assert fs.stat_umbenennen(con, "Bäcker", "Brot") == {"ok": True, "existiert": False}
    assert fs.stat_liste(con) == ["Amazon", "Brot"]
    assert fs.stat_umbenennen(con, "Brot", "BROT") == {"ok": True, "existiert": False}    # nur andere Schreibweise
    assert "BROT" in fs.stat_liste(con)
    with pytest.raises(ValueError):
        fs.stat_umbenennen(con, "gibtsnicht", "X")


def test_loeschen(con):
    fs.statistiken_tabelle(con)
    fs.stat_speichern(con, "Amazon", regel(), None, None)
    assert fs.stat_loeschen(con, "amazon") is True
    assert fs.stat_loeschen(con, "amazon") is False
    assert fs.stat_liste(con) == []


def test_tabelle_idempotent(con):
    fs.statistiken_tabelle(con)
    fs.stat_speichern(con, "Amazon", regel(), None, None)
    fs.statistiken_tabelle(con)
    assert fs.stat_liste(con) == ["Amazon"]


# --------------------------------------------------------------------------- Task 6: Einstieg für pyscript
def test_ausfuehren_oeffnet_db_legt_tabelle_an_und_schliesst(tmp_path):
    pfad = str(tmp_path / "f.db")
    c = sqlite3.connect(pfad)
    c.executescript("""CREATE TABLE konten (id TEXT, name TEXT, typ TEXT);
        CREATE TABLE kategorien (id TEXT, name TEXT, gruppe TEXT);
        CREATE TABLE buchungen (id INTEGER PRIMARY KEY, datum TEXT, konto_id TEXT, betrag REAL, gegenpartei TEXT,
            verwendungszweck TEXT, kategorie_id TEXT);""")
    c.commit()
    c.close()
    assert fs.ausfuehren(pfad, "stat_liste") == []
    assert fs.ausfuehren(pfad, "stat_speichern", "Amazon", regel(), None, None)["ok"] is True
    assert fs.ausfuehren(pfad, "stat_liste") == ["Amazon"]
    with pytest.raises(ValueError):
        fs.ausfuehren(pfad, "gibtsnicht")


def test_ausfuehren_erlaubt_nur_oeffentliche_funktionen(tmp_path):
    with pytest.raises(ValueError):
        fs.ausfuehren(str(tmp_path / "x.db"), "_basis")


def test_vorgemerkte_buchung_ausgeschlossen(con):
    buche(con, "2026-11-02", -4.0, "Bäcker A", vorgemerkt=1)
    buche(con, "2026-11-02", -5.0, "Bäcker A")
    assert [r["betrag"] for r in fs.auswahl(con, regel(gegenparteien=["Bäcker A"]))] == [-5.0]


def test_buchung_mit_gegenkonto_ausgeschlossen(con):
    buche(con, "2026-11-02", -50.0, "Max Muster", gegenkonto="gk")
    buche(con, "2026-11-03", -5.0, "Max Muster")
    assert [r["betrag"] for r in fs.auswahl(con, regel(gegenparteien=["Max Muster"]))] == [-5.0]


# --------------------------------------------------------------------------- Kontenauswahl
def test_konten_liste_standard_ist_nur_das_girokonto(con):
    liste = fs.konten_liste(con)
    assert [(k["id"], k["name"], k["standard"]) for k in liste] == [
        ("giro", "Girokonto", True), ("gk", "Gemeinschaftskonto", False), ("bar", "Bargeld", False)]


def test_ohne_kontenangabe_zaehlt_nur_das_standardkonto(con):
    buche(con, "2026-11-01", -10, "Bäcker", konto="giro")
    buche(con, "2026-11-02", -20, "Bäcker", konto="gk")
    buche(con, "2026-11-03", -5, "Bäcker", konto="bar")
    assert [r["betrag"] for r in fs.auswahl(con, regel(gegenparteien=["Bäcker"]))] == [-10]


def test_kontenauswahl_giro_und_gemeinschaft(con):
    buche(con, "2026-11-01", -10, "Bäcker", konto="giro")
    buche(con, "2026-11-02", -20, "Bäcker", konto="gk")
    buche(con, "2026-11-03", -5, "Bäcker", konto="bar")
    r = fs.auswahl(con, regel(gegenparteien=["Bäcker"], konten=["giro", "gk"]))
    assert sorted(x["betrag"] for x in r) == [-20, -10]


def test_bargeldkonto_waehlbar(con):
    buche(con, "2026-11-03", -5, "Bäcker", konto="bar")
    assert [x["betrag"] for x in fs.auswahl(con, regel(gegenparteien=["Bäcker"], konten=["bar"]))] == [-5]


def test_unbekanntes_oder_leeres_konten_faellt_auf_standard(con):
    buche(con, "2026-11-01", -10, "Bäcker", konto="giro")
    buche(con, "2026-11-02", -20, "Bäcker", konto="gk")
    assert len(fs.auswahl(con, regel(gegenparteien=["Bäcker"], konten=[]))) == 1
    assert len(fs.auswahl(con, regel(gegenparteien=["Bäcker"], konten=["gibtsnicht"]))) == 1


def test_kartenkonto_nie_waehlbar(con):
    con.execute("INSERT INTO konten VALUES ('kt','Karte','karte',1,4,0)")
    buche(con, "2026-11-01", -10, "Bäcker", konto="kt")
    assert fs.auswahl(con, regel(gegenparteien=["Bäcker"], konten=["kt"])) == []
    assert "kt" not in [k["id"] for k in fs.konten_liste(con)]


def test_gegenparteienliste_folgt_der_kontenauswahl(con):
    buche(con, "2026-11-01", -10, "Bäcker", konto="giro")
    buche(con, "2026-11-02", -20, "Metzger", konto="gk")
    assert [g["name"] for g in fs.gegenparteien(con)] == ["Bäcker"]
    assert [g["name"] for g in fs.gegenparteien(con, konten=["giro", "gk"])] == ["Bäcker", "Metzger"]


def test_berechne_nennt_die_beruecksichtigten_konten(con):
    buche(con, "2026-11-01", -10, "Bäcker", konto="giro")
    buche(con, "2026-11-02", -20, "Bäcker", konto="gk")
    e = fs.berechne(con, regel(gegenparteien=["Bäcker"], konten=["giro", "gk"]), heute=D(2026, 11, 30))
    assert e["konten"] == ["Girokonto", "Gemeinschaftskonto"]
    assert e["zeitraum"]["summe"] == 30
    assert fs.berechne(con, regel(gegenparteien=["Bäcker"]), heute=D(2026, 11, 30))["konten"] == ["Girokonto"]


def test_speichern_behaelt_kontenauswahl(con):
    fs.statistiken_tabelle(con)
    fs.stat_speichern(con, "Bäcker", regel(gegenparteien=["Bäcker"], konten=["giro", "gk"]), None, None)
    assert fs.stat_laden(con, "Bäcker")["regel"]["konten"] == ["giro", "gk"]
    fs.stat_speichern(con, "Alt", regel(gegenparteien=["X"]), None, None)
    assert "konten" not in fs.stat_laden(con, "Alt")["regel"]


def test_nur_ausgabenkonten_waehlbar(con):
    con.execute("INSERT INTO konten VALUES ('tg','Tagesgeld','tagesgeld',1,4,0), ('rk','Ratenkredit','kredit',1,5,0),"
                " ('dp','Depot','depot',1,6,0), ('kk','Kreditkarte','kreditkarte',1,7,0)")
    assert [k["id"] for k in fs.konten_liste(con)] == ["giro", "gk", "bar", "kk"]
    buche(con, "2026-11-01", -10, "Bank", konto="tg")
    assert fs.auswahl(con, regel(gegenparteien=["Bank"], konten=["tg"])) == []


# --------------------------------------------------------------------------- Notiz und Amazon-Bestellnummer je Einzelumsatz
def test_umsaetze_notiz_wird_mitgeliefert(con):
    buche(con, "2026-11-03", -5.0, "Bäcker A", notiz="Geburtstagskuchen")
    buche(con, "2026-11-04", -5.0, "Bäcker A", notiz="   ")
    z = {r["datum"]: r["notiz"] for r in umsaetze(con, None, "2026-11-01", "2026-11-30")["zeilen"]}
    assert z == {"2026-11-03": "Geburtstagskuchen", "2026-11-04": ""}


def test_umsaetze_bestellnummer_nur_bei_amazon_mit_nummer(con):
    amazon = regel(gegenparteien=["AMAZON PAYMENTS EUROPE S.C.A.", "Bäcker A"])
    buche(con, "2026-11-03", -20.0, "AMAZON PAYMENTS EUROPE S.C.A.",
          zweck="mandatereference:x,creditorid:y,remittanceinformation:028-4654924-1234567 AMZN Mktp DE")
    buche(con, "2026-11-04", -9.0, "AMAZON PAYMENTS EUROPE S.C.A.", zweck="remittanceinformation:AMZN Mktp DE ohne Nummer")
    buche(con, "2026-11-05", -5.0, "Bäcker A", zweck="Beleg 111-2222222-3333333")   # Nummer, aber kein Amazon
    z = {r["datum"]: r["bestellnr"] for r in umsaetze(con, amazon, "2026-11-01", "2026-11-30")["zeilen"]}
    assert z == {"2026-11-03": "028-4654924-1234567", "2026-11-04": None, "2026-11-05": None}


def test_umsaetze_bestellnummer_auch_aus_langem_zweck(con):
    # Die Anzeige kürzt auf 160 Zeichen, die Nummer wird aber aus dem vollständigen Text gesucht
    buche(con, "2026-11-03", -20.0, "Bäcker A", zweck="Amazon " + "x" * 200 + " 028-4654924-1234567")
    assert umsaetze(con, None, "2026-11-01", "2026-11-30")["zeilen"][0]["bestellnr"] == "028-4654924-1234567"


# --------------------------------------------------------------------------- Bekannte Händler (Erfassen-Maske)
def test_haendler_haeufigste_zuerst_nur_ausgaben_der_letzten_12_monate(con):
    for tag in ("02", "03", "04"):
        buche(con, f"2026-11-{tag}", -5.0, "Bäcker A")
    buche(con, "2026-11-05", -9.0, "Metzger B")
    buche(con, "2026-11-06", 50.0, "Erstattung C")              # Erstattung zählt nicht
    buche(con, "2025-10-01", -4.0, "Alter Händler")             # älter als 12 Monate
    buche(con, "2026-11-07", -3.0, "Vormerkung D", vorgemerkt=1)  # Vormerkung zählt nicht
    buche(con, "2026-11-08", -100.0, "Eigenes Konto", kat="umb")  # Umbuchung zählt nicht
    h = fs.haendler(con, heute=D(2026, 11, 23))
    assert [(x["name"], x["anzahl"]) for x in h] == [("Bäcker A", 3), ("Metzger B", 1)]
    assert h[0]["zuletzt"] == "2026-11-04"


def test_haendler_schreibweisen_zaehlen_zusammen_haeufigste_wird_angezeigt(con):
    buche(con, "2026-11-02", -5.0, "BÄCKEREI MUSTER")
    buche(con, "2026-11-03", -5.0, "Bäckerei  Muster")
    buche(con, "2026-11-04", -5.0, "Bäckerei  Muster")
    h = fs.haendler(con, heute=D(2026, 11, 23))
    assert h == [{"name": "Bäckerei Muster", "anzahl": 3, "zuletzt": "2026-11-04"}]


def test_haendler_ausschluss_filtert_eigene_ueberweisungen(con, monkeypatch):
    buche(con, "2026-11-02", -5.0, "Bäcker A")
    buche(con, "2026-11-03", -2.0, "Kleingeld Plus - Sparen")
    buche(con, "2026-11-04", -100.0, "S. Muster od. M. Mustermann")
    assert len(fs.haendler(con, heute=D(2026, 11, 23))) == 3            # Standard: nichts ausgeschlossen
    monkeypatch.setattr(fs, "HAENDLER_AUSSCHLUSS", ("kleingeld plus", "mustermann"))
    assert [x["name"] for x in fs.haendler(con, heute=D(2026, 11, 23))] == ["Bäcker A"]


def test_haendler_limit_und_freigabe(con):
    for i in range(5):
        buche(con, "2026-11-02", -1.0, f"Laden {i}")
    assert len(fs.haendler(con, limit=3, heute=D(2026, 11, 23))) == 3
    assert "haendler" in fs.ERLAUBT


# --------------------------------------------------------------------------- Ohne Gegenpartei (ING Zins/Dividende)
def test_ohne_gegenpartei_nur_per_stichwort_im_verwendungszweck(con):
    buche(con, "2026-11-02", 5.43, None, zweck="Zins/Dividende ISIN XX0000000001")
    buche(con, "2026-11-03", 5.42, "", zweck="Zins/Dividende ISIN XX0000000002")
    buche(con, "2026-11-04", -4.0, "Bäcker A", zweck="Brötchen")
    assert fs.auswahl(con, regel(stichwoerter=["dividende"])) == []                      # ohne Schalter nichts
    rows = fs.auswahl(con, regel(stichwoerter=["dividende"], verwendungszweck=True))
    assert [r["gegenpartei"] for r in rows] == [fs.OHNE_GEGENPARTEI] * 2
    assert sum(r["betrag"] for r in rows) == pytest.approx(10.85)
    assert fs.OHNE_GEGENPARTEI not in [g["name"] for g in fs.gegenparteien(con)]         # nicht in der Gegenpartei-Liste
    assert fs.auswahl(con, regel(stichwoerter=["dividende"], verwendungszweck=True, ausschluesse=[fs.OHNE_GEGENPARTEI])) == []


# --------------------------------------------------------------------------- Ausblick (vorgemerkt & geplant)
import finanzen_geplant as fg  # noqa: E402

HEUTE_AB = D(2026, 12, 10)


def plane(con, datum, betrag, text, wiederholung="einmalig", kategorie=None, konto="giro"):
    fg._tabelle(con)
    return fg.anlegen(con, datum, konto, abs(betrag), text, "ausgabe", kategorie, wiederholung)["id"]


def test_ausblick_nur_mit_schalter_und_ist_unveraendert(con):
    buche(con, "2026-12-01", -5.0, "Bäcker A")
    plane(con, "2026-12-08", -10.0, "Bäcker Muster")
    ohne = fs.berechne(con, regel(stichwoerter=["bäcker"]), heute=HEUTE_AB)
    mit = fs.berechne(con, regel(stichwoerter=["bäcker"], planung=True), heute=HEUTE_AB)
    assert ohne["ausblick"] is None and mit["ausblick"] is not None
    for k in ("zeitraum", "jahr_laufend", "rollierend_12m"):
        assert ohne[k] == mit[k]                          # Vormerkungen mischen sich nie in die Ist-Zahlen


def test_ausblick_vorgemerkt_geplant_und_jahr_hochgerechnet(con):
    buche(con, "2026-12-01", -5.0, "Bäcker A")
    plane(con, "2026-12-08", -10.0, "Bäcker Muster")                       # vorgemerkt (Datum bis heute)
    plane(con, "2026-12-20", -12.0, "Bäcker extra")                        # geplant
    plane(con, "2026-12-15", -3.0, "Bäcker Abo", "monatlich")              # Termine 15.12. und 15.01.
    plane(con, "2026-12-12", -99.0, "Rewe")                                # passt nicht zur Auswahl
    e = fs.berechne(con, regel(stichwoerter=["bäcker"], planung=True), bis="2027-01-31", heute=HEUTE_AB)["ausblick"]
    assert e["bis"] == "2027-01-31"
    assert e["vorgemerkt"] == {"summe": 10.0, "anzahl": 1, "alt": 0}
    assert (e["geplant"]["summe"], e["geplant"]["anzahl"]) == (18.0, 3)    # 12 + 3 + 3
    assert e["jahr"] == {"bis": "2026-12-31", "ist": 5.0, "plan": 25.0, "summe": 30.0}   # 10 + 12 + 3 bis 31.12.


def test_ausblick_ohne_zukuenftiges_bis_reicht_bis_jahresende(con):
    plane(con, "2026-12-20", -12.0, "Bäcker extra")
    plane(con, "2027-02-01", -7.0, "Bäcker spaeter")
    e = fs.berechne(con, regel(stichwoerter=["bäcker"], planung=True), heute=HEUTE_AB)["ausblick"]
    assert e["bis"] == "2026-12-31" and (e["geplant"]["summe"], e["geplant"]["anzahl"]) == (12.0, 1)


def test_ausblick_ohne_kleingeld_und_umbuchung(con):
    plane(con, "2026-12-09", -1.5, "Kleingeld Plus - Sparen")
    plane(con, "2026-12-09", -50.0, "Sparen Extrakonto", kategorie="umb")
    plane(con, "2026-12-09", -4.0, "Sparen Brot", kategorie="brot")
    e = fs.berechne(con, regel(stichwoerter=["kleingeld", "sparen"], planung=True), heute=HEUTE_AB)["ausblick"]
    assert (e["vorgemerkt"]["summe"], e["vorgemerkt"]["anzahl"]) == (4.0, 1)


def test_ausblick_alte_vormerkung_wird_markiert(con):
    plane(con, "2026-11-20", -10.0, "Bäcker alt")
    e = fs.berechne(con, regel(stichwoerter=["bäcker"], planung=True), heute=HEUTE_AB)["ausblick"]
    assert e["vorgemerkt"]["alt"] == 1


def test_ausblick_exakte_gegenpartei_nur_bei_gleichem_text(con):
    plane(con, "2026-12-09", -4.0, "Bäcker A")
    plane(con, "2026-12-09", -5.0, "Bäcker B")
    e = fs.berechne(con, regel(gegenparteien=["bäcker a"], planung=True), heute=HEUTE_AB)["ausblick"]
    assert (e["vorgemerkt"]["summe"], e["vorgemerkt"]["anzahl"]) == (4.0, 1)


def test_umsaetze_liefert_plan_getrennt(con):
    buche(con, "2026-12-01", -5.0, "Bäcker A")
    plane(con, "2026-12-20", -12.0, "Bäcker extra")
    plane(con, "2026-12-08", -10.0, "Bäcker Muster")
    u = fs.umsaetze(con, regel(stichwoerter=["bäcker"], planung=True), heute=HEUTE_AB)
    assert u["anzahl"] == 1 and len(u["zeilen"]) == 1                                  # Ist-Liste bleibt rein
    assert [(p["datum"], p["status"], p["betrag"]) for p in u["plan"]] == [("2026-12-20", "geplant", 12.0), ("2026-12-08", "vorgemerkt", 10.0)]
    assert fs.umsaetze(con, regel(stichwoerter=["bäcker"]), heute=HEUTE_AB)["plan"] == []


def test_ausblick_ohne_treffer_im_ist_liefert_trotzdem_plan(con):
    plane(con, "2026-12-20", -12.0, "Bäcker extra")
    u = fs.umsaetze(con, regel(stichwoerter=["bäcker"], planung=True), heute=HEUTE_AB)
    assert u["zeilen"] == [] and len(u["plan"]) == 1


def test_gespeicherte_regel_merkt_planung(con):
    fs.statistiken_tabelle(con)
    fs.stat_speichern(con, "Brot", regel(stichwoerter=["brot"], planung=True), None, None)
    assert fs.stat_laden(con, "Brot")["regel"]["planung"] is True
    fs.stat_speichern(con, "Brot2", regel(stichwoerter=["brot"]), None, None)
    assert "planung" not in fs.stat_laden(con, "Brot2")["regel"]
