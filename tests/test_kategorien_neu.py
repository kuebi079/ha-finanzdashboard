"""Sichtbare Kategorien: Unterkategorie -> Hauptkategorie, Anzeige, Regeln mit Betrag, Auswahl („Weitere“)."""
import importlib.util
import os
import sqlite3

import pytest

ORDNER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "finanzen")


def _modul(datei, name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ORDNER, datei))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kat = _modul("finanzen_kat_neu.py", "kat_neu_t")
kern = _modul("finanzen_kern.py", "kern_kat_t")
regeln = _modul("finanzen_regeln.py", "regeln_kat_t")
pruefen = _modul("finanzen_pruefen.py", "pruefen_kat_t")


@pytest.fixture
def con(monkeypatch):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    with open(os.path.join(ORDNER, "schema.sql"), encoding="utf-8") as f:
        c.executescript(f.read())
    c.executescript("""
        INSERT INTO konten (id, name, typ, sortierung) VALUES ('giro', 'Giro', 'giro', 1);
        INSERT INTO kategorien (id, name, gruppe, sortierung) VALUES
            ('persoenliches_budget', 'persönliches Budget', 'fixkosten', 1),
            ('versicherungen', 'persönliche Versicherungen', 'fixkosten', 2),
            ('shopping', 'Shopping', 'variabel', 3),
            ('lebensmittel', 'Lebensmittel', 'variabel', 4),
            ('person_a', 'Person A', 'fixkosten', 5);
        INSERT INTO plan VALUES (2027, 1, 'shopping', 50, 'manuell', NULL), (2027, 1, 'persoenliches_budget', 264, 'manuell', NULL);
        INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, kategorie_id, kategorie_quelle, quelle, erstellt_am)
            VALUES ('2026-11-20', 'giro', -10, 'Alt', 'shopping', 'manuell', 'manuell', 'x'),
                   ('2026-12-05', 'giro', -20, 'Neu', 'shopping', 'manuell', 'manuell', 'x');
    """)
    monkeypatch.setattr(kat, "UNTERKATEGORIEN", [("shopping", "Shopping", "persoenliches_budget"),
                                                 ("abos", "Abos", "persoenliches_budget")])
    monkeypatch.setattr(kat, "PLAN_ENDET", {"shopping": (2027, 1)})
    monkeypatch.setattr(kat, "HINTEN", ("lebensmittel", "gibt_es_nicht"))
    return c


def test_pruefen_aendert_nichts(con):
    b = kat.einrichten(con, nur_pruefen=True)
    assert "buchungen.anzeige_id" in b["spalten"] and b["neu"] == ["abos"] and b["umgestellt"] == {"shopping": 1}
    assert "anzeige_id" not in [r[1] for r in con.execute("PRAGMA table_info(buchungen)")]


def test_einrichten_rollt_ab_stichtag_auf_hauptkategorie(con):
    kat.einrichten(con)
    r = {x["datum"]: (x["kategorie_id"], x["anzeige_id"]) for x in con.execute("SELECT datum, kategorie_id, anzeige_id FROM buchungen")}
    assert r["2026-12-05"] == ("persoenliches_budget", "shopping")   # ab Stichtag: Hauptkategorie + Anzeige
    assert r["2026-11-20"] == ("shopping", None)                      # davor unverändert
    assert con.execute("SELECT COUNT(*) FROM plan WHERE kategorie_id='shopping'").fetchone()[0] == 0
    assert con.execute("SELECT haupt_id FROM kategorien WHERE id='abos'").fetchone()[0] == "persoenliches_budget"
    kat.einrichten(con)   # idempotent
    assert con.execute("SELECT COUNT(*) FROM kategorien WHERE id='abos'").fetchone()[0] == 1


def test_buchung_anlegen_und_aendern_setzen_haupt_und_anzeige(con):
    kat.einrichten(con)
    i = kern.buchung_anlegen(con, "2026-12-10", "giro", 12.5, kategorie="abos")
    z = con.execute("SELECT kategorie_id, anzeige_id FROM buchungen WHERE id=?", (i,)).fetchone()
    assert (z[0], z[1]) == ("persoenliches_budget", "abos")
    kern.buchung_aendern(con, i, kategorie="lebensmittel")
    z = con.execute("SELECT kategorie_id, anzeige_id FROM buchungen WHERE id=?", (i,)).fetchone()
    assert (z[0], z[1]) == ("lebensmittel", None)      # Hauptkategorie ohne Anzeige


def test_ohne_einrichten_bleibt_alles_wie_vorher(con):
    i = kern.buchung_anlegen(con, "2026-12-10", "giro", 5, kategorie="shopping")
    assert con.execute("SELECT kategorie_id FROM buchungen WHERE id=?", (i,)).fetchone()[0] == "shopping"


def test_regel_mit_betrag_und_anzeige(con):
    kat.einrichten(con)
    con.executescript("""
        INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, quelle, erstellt_am) VALUES
            ('2026-12-10', 'giro', -5.89, 'Anbieter X', 'bank', 'x'),
            ('2026-12-10', 'giro', -3.92, 'Anbieter X', 'bank', 'x'),
            ('2026-12-10', 'giro', -9.99, 'Anbieter X', 'bank', 'x');
    """)
    assert kat.regel_mit_betrag(con, "anbieter x", "versicherungen", 5.89, anzeige_id="person_a")
    assert not kat.regel_mit_betrag(con, "anbieter x", "versicherungen", 5.89, anzeige_id="person_a")   # idempotent
    kat.regel_mit_betrag(con, "anbieter x", "versicherungen", 3.92)
    con.execute("INSERT INTO regeln (muster, kategorie_id, prioritaet) VALUES ('anbieter', 'lebensmittel', 100)")
    regeln.regeln_anwenden(con)
    z = {round(r["betrag"], 2): (r["kategorie_id"], r["anzeige_id"]) for r in con.execute(
        "SELECT betrag, kategorie_id, anzeige_id FROM buchungen WHERE gegenpartei='Anbieter X'")}
    assert z[-5.89] == ("versicherungen", "person_a")
    assert z[-3.92] == ("versicherungen", None)
    assert z[-9.99] == ("lebensmittel", None)          # anderer Betrag: nur die allgemeine Regel


def test_regel_auf_sichtbare_kategorie_schreibt_haupt_und_anzeige(con):
    kat.einrichten(con)
    con.execute("INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, quelle, erstellt_am) "
                "VALUES ('2026-12-11', 'giro', -7, 'Streaming GmbH', 'bank', 'x')")
    con.execute("INSERT INTO regeln (muster, kategorie_id) VALUES ('streaming', 'abos')")
    regeln.regeln_anwenden(con)
    z = con.execute("SELECT kategorie_id, anzeige_id FROM buchungen WHERE gegenpartei='Streaming GmbH'").fetchone()
    assert (z[0], z[1]) == ("persoenliches_budget", "abos")


def test_auswahl_setzen_und_weitere_flag(con):
    kat.einrichten(con)
    b = kat.auswahl_setzen(con, nur_pruefen=False)
    assert b["fehlt"] == ["gibt_es_nicht"] and b["weitere"] == 1
    opt = {o["v"]: o for o in pruefen.uebersicht(con)["seiten"][0]["optionen"]}
    assert opt["lebensmittel"].get("w") == 1 and "w" not in opt["abos"]


def test_pruefen_zeigt_sichtbare_kategorie(con):
    kat.einrichten(con)
    con.execute("INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, kategorie_id, anzeige_id, kategorie_quelle, quelle, erstellt_am) "
                "VALUES ('2026-12-12', 'giro', -4, 'Netflix', 'persoenliches_budget', 'abos', 'manuell', 'bank', 'x')")
    zeilen = pruefen.uebersicht(con)["seiten"][1]["zeilen"]
    assert zeilen[0]["kat"] == "abos"


def test_haupt_von(con):
    kat.einrichten(con)
    assert kat.haupt_von(con, "abos") == ("persoenliches_budget", "abos")
    assert kat.haupt_von(con, "lebensmittel") == ("lebensmittel", None)
    assert kat.haupt_von(con, "") == (None, None)
