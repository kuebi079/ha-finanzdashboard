import datetime as dt
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "finanzen"))
import finanzen_automatik as au  # noqa: E402

D = dt.date
ALT = ("sparen_invest", "Notgroschen")
NEU = ("sparen_invest", "Anschaffungen")


@pytest.fixture
def con():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE konten (id TEXT PRIMARY KEY, name TEXT, typ TEXT);
        CREATE TABLE buchungen (id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT, konto_id TEXT, betrag REAL, gegenpartei TEXT, quelle TEXT);
        CREATE TABLE fach_zeilen (id INTEGER PRIMARY KEY, tabelle_id TEXT, name TEXT, aktiv INTEGER DEFAULT 1);
        CREATE TABLE fach_werte (zeile_id INTEGER, jahr INTEGER, monat INTEGER, betrag REAL, PRIMARY KEY (zeile_id, jahr, monat));
        INSERT INTO konten VALUES ('giro', 'Girokonto', 'giro');
        INSERT INTO fach_zeilen VALUES (1, 'sparen_invest', 'Notgroschen', 1), (2, 'sparen_invest', 'Anschaffungen', 1);
        -- erster Bankumsatz im Januar: nur Monate ab dem Folgemonat gelten als vollständig abgedeckt
        INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, quelle) VALUES ('2026-01-02', 'giro', -1.0, 'Start', 'bank');
    """)
    yield c
    c.close()


def buche(con, datum, betrag, gegenpartei="Kleingeld Plus - Sparen"):
    con.execute("INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, quelle) VALUES (?, 'giro', ?, ?, 'bank')",
                (datum, betrag, gegenpartei))


def wert(con, zeile, jahr, monat):
    r = con.execute("SELECT betrag FROM fach_werte WHERE zeile_id=? AND jahr=? AND monat=?", (zeile, jahr, monat)).fetchone()
    return r[0] if r else None


def test_einfaches_muster_summiert_den_monat(con, monkeypatch):
    monkeypatch.setattr(au, "AUTOMATIK", {ALT: "kleingeld plus"})
    buche(con, "2026-11-03", -1.5)
    buche(con, "2026-11-20", -2.0)
    buche(con, "2026-11-21", -9.0, "Bäcker")
    au.nachfuehren(con, D(2026, 11, 23))
    assert wert(con, 1, 2026, 11) == 3.5


def test_zeitfenster_trennt_alte_und_neue_position_am_stichtag(con, monkeypatch):
    monkeypatch.setattr(au, "AUTOMATIK", {ALT: {"muster": "kleingeld plus", "bis": "2026-11-22"},
                                          NEU: {"muster": "kleingeld plus", "ab": "2026-11-23"}})
    buche(con, "2026-11-10", -4.0)
    buche(con, "2026-11-22", -1.0)     # letzter Tag der alten Position
    buche(con, "2026-11-23", -2.0)     # erster Tag der neuen Position
    buche(con, "2026-11-23", -0.5)
    au.nachfuehren(con, D(2026, 11, 23))
    assert wert(con, 1, 2026, 11) == 5.0
    assert wert(con, 2, 2026, 11) == 2.5


def test_monat_nach_dem_ende_der_alten_position_bleibt_unberuehrt(con, monkeypatch):
    monkeypatch.setattr(au, "AUTOMATIK", {ALT: {"muster": "kleingeld plus", "bis": "2026-11-22"},
                                          NEU: {"muster": "kleingeld plus", "ab": "2026-11-23"}})
    buche(con, "2026-11-10", -4.0)
    buche(con, "2026-12-05", -3.0)
    au.nachfuehren(con, D(2026, 12, 10))
    assert wert(con, 1, 2026, 11) == 4.0
    assert wert(con, 1, 2026, 12) is None      # alte Position: Dezember liegt hinter "bis"
    assert wert(con, 2, 2026, 11) == 0.0       # neue Position: im November zählt nur ab dem 23.11.
    assert wert(con, 2, 2026, 12) == 3.0


def test_handeingaben_vor_dem_fenster_werden_nicht_angefasst(con, monkeypatch):
    monkeypatch.setattr(au, "AUTOMATIK", {NEU: {"muster": "kleingeld plus", "ab": "2026-11-23"}})
    con.execute("INSERT INTO fach_werte VALUES (2, 2026, 10, 7.0)")
    buche(con, "2026-10-05", -1.0)
    buche(con, "2026-12-02", -2.0)
    au.nachfuehren(con, D(2026, 12, 10))
    assert wert(con, 2, 2026, 10) == 7.0       # Oktober liegt komplett vor "ab"
    assert wert(con, 2, 2026, 12) == 2.0


def test_januar_zieht_nachzuegler_aus_dem_dezember_nach(con, monkeypatch):
    monkeypatch.setattr(au, "AUTOMATIK", {NEU: {"muster": "kleingeld plus", "ab": "2026-11-23"}})
    buche(con, "2026-12-30", -2.0)
    au.nachfuehren(con, D(2027, 1, 2))
    assert wert(con, 2, 2026, 12) == 2.0
    assert wert(con, 2, 2027, 1) == 0.0


def test_buchungen_am_monatsletzten_mit_uhrzeit_zaehlen_mit(con, monkeypatch):
    monkeypatch.setattr(au, "AUTOMATIK", {ALT: "kleingeld plus"})
    buche(con, "2026-11-30T23:59:59", -1.0)
    au.nachfuehren(con, D(2026, 11, 30))
    assert wert(con, 1, 2026, 11) == 1.0


def test_aenderungen_werden_gemeldet_und_sind_idempotent(con, monkeypatch):
    monkeypatch.setattr(au, "AUTOMATIK", {ALT: "kleingeld plus"})
    buche(con, "2026-11-03", -1.5)
    erst = au.nachfuehren(con, D(2026, 11, 23))["geaendert"]
    assert {"position": "Notgroschen", "monat": "2026-11", "alt": None, "neu": 1.5} in erst
    assert all(e["neu"] == 0 for e in erst if e["monat"] != "2026-11")      # Monate ohne Treffer werden mit 0 gefüllt
    assert au.nachfuehren(con, D(2026, 11, 23))["geaendert"] == []
