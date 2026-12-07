"""Fach-Tabellen: Taschengeld (Faktor-Positionen) zählt nicht im Plan, bleibt aber sichtbar."""
import datetime as dt
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "finanzen"))
import finanzen_fach as f  # noqa: E402
import finanzen_planspiel as ps  # noqa: E402

HEUTE = dt.date(2026, 12, 7)


@pytest.fixture
def con():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE kategorien (id TEXT, gruppe TEXT);
        INSERT INTO kategorien VALUES ('kind', 'fixkosten');
        CREATE TABLE plan (jahr INT, monat INT, kategorie_id TEXT, betrag REAL, quelle TEXT, geaendert_am TEXT,
                           UNIQUE (jahr, monat, kategorie_id));
        CREATE TABLE protokoll (zeit, aktion, tabelle, schluessel, alt, neu);
        CREATE TABLE konten (id TEXT, typ TEXT);
        CREATE TABLE buchungen (id, datum, betrag, gegenpartei, konto_id, gegenkonto_id, kategorie_id);
    """)
    f._schema(c)
    c.execute("INSERT INTO fach_tabellen VALUES ('kind', 'Weitere Ausgaben Kind', 'summe', 'kind', 0)")
    c.execute("INSERT INTO fach_zeilen (id, tabelle_id, name, art) VALUES (1, 'kind', 'Taschengeld je Sonntag', 'faktor'),"
              " (2, 'kind', 'Depot Sparplan', 'wert')")
    for m in range(1, 13):
        c.execute("INSERT INTO fach_werte VALUES (1, 2027, ?, 7)", (m,))
        c.execute("INSERT INTO fach_werte VALUES (2, 2027, ?, 100)", (m,))
    yield c
    c.close()


def test_taschengeld_nicht_im_plan(con):
    assert f.berechnen(con, "kind", 2027)["ergebnis"] == [100.0] * 12
    f.plan_schreiben(con, heute=HEUTE)
    plan = [r[0] for r in con.execute("SELECT betrag FROM plan WHERE jahr=2027 ORDER BY monat")]
    assert plan == [100.0] * 12


def test_taschengeld_sichtbar(con):
    seite = f.uebersicht(con, heute=HEUTE)["seiten"][0]
    namen = {z["name"]: z for z in seite["zeilen"]}
    tg = namen["   = Taschengeld (Faktor × Sonntage), bar – nicht im Plan"]
    assert tg["m1"] == 35.0          # Januar 2027 hat 5 Sonntage
    assert namen["Ergebnis"]["m1"] == 100.0


def test_schalter_zaehlt_wieder_mit(con, monkeypatch):
    monkeypatch.setattr(f, "FAKTOR_IM_PLAN", True)
    assert f.berechnen(con, "kind", 2027)["ergebnis"][0] == 135.0


def test_planspiel_gleiche_regel(con):
    ps._cache["fach"] = f
    assert ps.selbsttest(con)["abweichungen"] == []
