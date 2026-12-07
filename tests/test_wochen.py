import datetime as dt
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "finanzen"))
import finanzen_wochen as w  # noqa: E402

HEUTE = dt.date(2026, 12, 7)
KATS = [{"id": "lm", "name": "Lebensmittel"}, {"id": "bae", "name": "Bäcker"}, {"id": "ges", "name": "Geschenke"}]


@pytest.fixture
def con():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE konten (id TEXT, typ TEXT);
        CREATE TABLE kategorien (id TEXT, name TEXT, gruppe TEXT);
        CREATE TABLE plan (jahr INT, monat INT, kategorie_id TEXT, betrag REAL);
        CREATE TABLE buchungen (datum TEXT, konto_id TEXT, betrag REAL, kategorie_id TEXT);
        INSERT INTO konten VALUES ('giro', 'giro'), ('bar', 'bargeld');
        INSERT INTO kategorien VALUES ('lm', 'Lebensmittel', 'variabel'), ('bae', 'Bäcker', 'variabel'),
                                      ('ges', 'Geschenke', 'variabel');
        INSERT INTO plan VALUES (2026, 12, 'lm', 450), (2026, 12, 'bae', 43.3);
        INSERT INTO buchungen VALUES ('2026-11-30', 'giro', -20, 'lm'), ('2026-12-01', 'giro', -30, 'lm'),
                                     ('2026-12-05', 'giro', -5.5, 'bae'), ('2026-12-03', 'bar', -99, 'lm'),
                                     ('2026-12-07', 'giro', -10, 'lm'), ('2026-12-02', 'giro', -5, 'ges');
    """)
    w._schema(c)
    return c


def _zeilen(con):
    return {z["name"]: z for z in w.monat_uebersicht(con, HEUTE, KATS, {})["zeilen"]}


def test_monat_tagesgenau_ohne_vormonat_und_bargeld(con):
    z = _zeilen(con)
    assert z["Lebensmittel"]["ist"] == 40.0      # 30.11. gehört zu November, Bargeld zählt nicht
    assert z["Bäcker"]["ist"] == 5.5
    assert z["Bäcker"]["rest"] == 37.8


def test_ohne_planwert_nicht_in_monatsuebersicht(con):
    assert "Geschenke" not in _zeilen(con)


def test_eigener_wochen_eintrag_anteilig(con):
    w.ist_setzen(con, "bae", "2026-12-01", "12,50")   # KW 49: 6 von 7 Tagen im Dezember
    assert _zeilen(con)["Bäcker"]["ist"] == 11.5      # 5,50 + (12,50 - 5,50) * 6/7
