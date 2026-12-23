import datetime as dt
import os
import sqlite3
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "finanzen"))
import finanzen_kern as kern  # noqa: E402

HEUTE = dt.date(2026, 11, 24)


@pytest.fixture
def k():
    return {n: getattr(kern, n) for n in ("ea_planwert_setzen", "ea_zeile_loeschen", "FinanzFehler")}


@pytest.fixture
def con():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""
        CREATE TABLE kategorien (id TEXT PRIMARY KEY, name TEXT, gruppe TEXT, sortierung INTEGER, aktiv INTEGER DEFAULT 1, ziel_konto TEXT);
        CREATE TABLE plan (jahr INTEGER, monat INTEGER, kategorie_id TEXT, betrag REAL, quelle TEXT, geaendert_am TEXT,
                           UNIQUE (jahr, monat, kategorie_id));
        CREATE TABLE protokoll (id INTEGER PRIMARY KEY, zeit TEXT, aktion TEXT, tabelle TEXT, schluessel TEXT, alt TEXT, neu TEXT);
        CREATE TABLE fach_tabellen (id TEXT PRIMARY KEY, titel TEXT, typ TEXT, kategorie_id TEXT, sortierung INTEGER);
        INSERT INTO kategorien VALUES ('miete','Miete','fixkosten',10,1,NULL), ('telekom_mobil','Telekom Mobil','fixkosten',20,1,NULL);
        INSERT INTO fach_tabellen VALUES ('telekom_mobil','Telekom Mobil','summe','telekom_mobil',10);
    """)
    for jahr in (2026, 2027):
        for m in range(1, 13):
            c.execute("INSERT INTO plan VALUES (?,?,?,?,?,NULL)", (jahr, m, "miete", 800.0, "excel"))
            c.execute("INSERT INTO plan VALUES (?,?,?,?,?,NULL)", (jahr, m, "telekom_mobil", 100.0, "fach"))
    c.commit()
    return c


def plan(con, jahr, kat="miete"):
    return {r["monat"]: (r["betrag"], r["quelle"]) for r in
            con.execute("SELECT monat, betrag, quelle FROM plan WHERE jahr=? AND kategorie_id=?", (jahr, kat))}


def test_aendern_ab_monat(k, con):
    erg = k["ea_planwert_setzen"](con, 2027, 4, "miete", 700.0, True, heute=HEUTE)
    p = plan(con, 2027)
    assert erg["monate"] == list(range(4, 13))
    assert all(p[m] == (700.0, "manuell") for m in range(4, 13))
    assert all(p[m][0] == 800.0 for m in (1, 2, 3))


def test_nur_ein_monat(k, con):
    k["ea_planwert_setzen"](con, 2027, 4, "miete", 700.0, False, heute=HEUTE)
    p = plan(con, 2027)
    assert p[4][0] == 700.0 and p[5][0] == 800.0


def test_betrag_zwei_nachkommastellen(k, con):
    k["ea_planwert_setzen"](con, 2027, 4, "miete", 700.456, False, heute=HEUTE)
    assert plan(con, 2027)[4][0] == 700.46


def test_tabellenzeile_gesperrt(k, con):
    with pytest.raises(k["FinanzFehler"], match="Tabelle"):
        k["ea_planwert_setzen"](con, 2027, 4, "telekom_mobil", 50.0, True, heute=HEUTE)
    assert plan(con, 2027, "telekom_mobil")[4][0] == 100.0


def test_vergangenheit_gesperrt(k, con):
    with pytest.raises(k["FinanzFehler"], match="Vergangen"):
        k["ea_planwert_setzen"](con, 2026, 10, "miete", 700.0, False, heute=HEUTE)
    assert k["ea_planwert_setzen"](con, 2026, 11, "miete", 700.0, False, heute=HEUTE)["monate"] == [11]


def test_folgejahre_aus_und_an(k, con):
    k["ea_planwert_setzen"](con, 2026, 12, "miete", 700.0, True, False, heute=HEUTE)
    assert all(v[0] == 800.0 for v in plan(con, 2027).values())
    erg = k["ea_planwert_setzen"](con, 2026, 12, "miete", 700.0, True, True, heute=HEUTE)
    assert erg["folgejahre"] == [2027]
    assert all(v == (700.0, "manuell") for v in plan(con, 2027).values())


def test_folgejahre_ohne_bis_jahresende_abgelehnt(k, con):
    with pytest.raises(k["FinanzFehler"]):
        k["ea_planwert_setzen"](con, 2026, 12, "miete", 700.0, False, True, heute=HEUTE)


def test_letztes_planjahr_folgejahre_leer(k, con):
    erg = k["ea_planwert_setzen"](con, 2027, 4, "miete", 700.0, True, True, heute=HEUTE)
    assert erg["folgejahre"] == []


def test_loeschen(k, con):
    erg = k["ea_zeile_loeschen"](con, 2026, 12, "miete", heute=HEUTE)
    assert sorted(plan(con, 2026)) == list(range(1, 12))
    assert plan(con, 2027) == {}
    assert len(plan(con, 2026, "telekom_mobil")) == 12
    assert erg["geloescht"] == 13
    n = con.execute("SELECT COUNT(*) FROM protokoll WHERE aktion='plan_loeschen'").fetchone()[0]
    assert n == 13
    alt = con.execute("SELECT alt FROM protokoll WHERE aktion='plan_loeschen' LIMIT 1").fetchone()[0]
    assert alt == "800.0"


def test_loeschen_dezember_und_tabellenzeile(k, con):
    k["ea_zeile_loeschen"](con, 2027, 12, "miete", heute=HEUTE)
    assert sorted(plan(con, 2027)) == list(range(1, 12))
    with pytest.raises(k["FinanzFehler"], match="Tabelle"):
        k["ea_zeile_loeschen"](con, 2027, 4, "telekom_mobil", heute=HEUTE)


def test_loeschen_vergangenheit_gesperrt(k, con):
    with pytest.raises(k["FinanzFehler"], match="Vergangen"):
        k["ea_zeile_loeschen"](con, 2026, 3, "miete", heute=HEUTE)


def test_manueller_wert_wird_ueberschrieben(k, con):
    con.execute("UPDATE plan SET quelle='manuell', betrag=650 WHERE jahr=2027 AND monat=4 AND kategorie_id='miete'")
    k["ea_planwert_setzen"](con, 2027, 4, "miete", 700.0, False, heute=HEUTE)
    assert plan(con, 2027)[4] == (700.0, "manuell")


def test_spielraum_zaehlt_persoenliches_budget_nicht_als_fixkosten(con):
    con.execute("INSERT INTO kategorien VALUES ('gehalt','Gehalt','einnahme',1,1,NULL), "
                "('persoenliches_budget','persönliches Budget','fixkosten',30,1,NULL)")
    for m in range(1, 13):
        con.execute("INSERT INTO plan VALUES (2027,?,'gehalt',3000,'excel',NULL), (2027,?,'persoenliches_budget',200,'excel',NULL)", (m, m))
    con.executescript("""CREATE TABLE konten (id TEXT PRIMARY KEY, typ TEXT);
        CREATE TABLE buchungen (id INTEGER PRIMARY KEY, konto_id TEXT, datum TEXT, betrag REAL, kategorie_id TEXT);""")
    k = kern.ea_jahr(con, 2027)["kennzahlen"]
    assert k["frei_verfuegbar"][0] == 3000 - 800 - 100 - 200
    assert k["spielraum"][0] == 3000 - 800 - 100


def test_rest_nach_variablen_rechnet_ab_spielraum(con):
    con.execute("INSERT INTO kategorien VALUES ('gehalt','Gehalt','einnahme',1,1,NULL), "
                "('persoenliches_budget','persönliches Budget','fixkosten',30,1,NULL), "
                "('essen','Lebensmittel','variabel',40,1,NULL)")
    for m in range(1, 13):
        con.execute("INSERT INTO plan VALUES (2027,?,'gehalt',3000,'excel',NULL), (2027,?,'persoenliches_budget',200,'excel',NULL), "
                    "(2027,?,'essen',433,'excel',NULL)", (m, m, m))
    con.executescript("""CREATE TABLE konten (id TEXT PRIMARY KEY, typ TEXT);
        CREATE TABLE buchungen (id INTEGER PRIMARY KEY, konto_id TEXT, datum TEXT, betrag REAL, kategorie_id TEXT);""")
    k = kern.ea_jahr(con, 2027)["kennzahlen"]
    spielraum = 3000 - 800 - 100
    assert k["rest"][0] == spielraum - 433
    assert k["wochenbudget"][0] == round(spielraum / 4.33, 2)
