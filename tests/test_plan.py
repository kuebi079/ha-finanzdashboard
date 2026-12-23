"""Geplante Einträge folgen E&A bzw. den Fachtabellen (finanzen_geplant_plan)."""
import datetime as dt
import importlib.util
import sqlite3
from pathlib import Path

import pytest

ORDNER = Path(__file__).resolve().parents[1] / "config" / "finanzen"


def _lade(name):
    spec = importlib.util.spec_from_file_location(name, ORDNER / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gp, pl = _lade("finanzen_geplant"), _lade("finanzen_geplant_plan")
HEUTE = dt.date(2026, 12, 20)


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript("""
        CREATE TABLE konten(id TEXT PRIMARY KEY, name TEXT, typ TEXT);
        CREATE TABLE kategorien(id TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE plan(jahr INT, monat INT, kategorie_id TEXT, betrag REAL);
        CREATE TABLE fach_werte(zeile_id INT, jahr INT, monat INT, betrag REAL);
        CREATE TABLE fach_zeilen(id INT, tabelle_id TEXT, aktiv INT DEFAULT 1, bis_jahr INT);
        CREATE TABLE buchungen(id INTEGER PRIMARY KEY, konto_id, datum, betrag, gegenpartei,
                               verwendungszweck, quelle, kategorie_id);
        CREATE TABLE serien(id INTEGER PRIMARY KEY, konto_id, kategorie_id, betrag REAL, intervall INT,
                            letzte TEXT, gesperrt INT DEFAULT 0, ende_ab TEXT);
        INSERT INTO konten VALUES('giro','Girokonto','giro'), ('gk','Gemeinschaftskonto','gemeinschaft');
        INSERT INTO kategorien VALUES('netz','Netz'), ('abo','Abos'), ('vers','Versicherung');
    """)
    gp._tabelle(con)
    return con


def _eintrag(con, id, betrag, kat="netz", datum="2027-01-20", w=1, konto="giro", stichwort=None):
    con.execute("""INSERT INTO geplant(id,konto_id,datum,betrag,text,kategorie_id,erstellt_am,wiederholung,empfaenger)
                   VALUES(?,?,?,?,?,?,?,?,?)""", (id, konto, datum, betrag, f"E{id}", kat, "2026-11-01", w, stichwort))


def _plan(con, kat, *betraege, jahr=2027):
    for m, b in enumerate(betraege, 1):
        con.execute("INSERT INTO plan VALUES(?,?,?,?)", (jahr, m, kat, b))


def _g(con, id):
    return con.execute("SELECT * FROM geplant WHERE id=?", (id,)).fetchone()


def _wert(con, id, monat=1):
    return pl.betrag_fuer(con, _g(con, id), dt.date(2027, monat, 20))


def test_verknuepfter_eintrag_nimmt_plan_minus_andere_eintraege_der_kategorie():
    con = _db()
    _eintrag(con, 1, -70.0)
    _eintrag(con, 2, -5.0, datum="2027-01-10")
    _plan(con, "netz", 60.0, 50.0)
    pl.verknuepfen(con, 1, "Netz")
    assert _g(con, 1)["betrag"] == -55.0
    assert _wert(con, 1, 2) == -45.0


def test_bereits_weitergerueckter_eintrag_zaehlt_im_laufenden_monat_weiter():
    con = _db()
    _eintrag(con, 1, -70.0)
    _eintrag(con, 2, -5.0, datum="2027-02-10")        # Januar schon abgebucht
    _plan(con, "netz", 60.0)
    pl.verknuepfen(con, 1, "netz")
    assert _wert(con, 1) == -55.0


def test_anderes_konto_zaehlt_nicht_mit():
    con = _db()
    _eintrag(con, 1, -70.0)
    _eintrag(con, 2, -5.0, konto="gk")
    _plan(con, "netz", 60.0)
    pl.verknuepfen(con, 1, "netz")
    assert _wert(con, 1) == -60.0


def test_plan_null_blendet_den_termin_aus_ohne_planzeile_bleibt_der_betrag():
    con = _db()
    _eintrag(con, 1, -70.0)
    _plan(con, "netz", 0.0)
    pl.verknuepfen(con, 1, "netz")
    assert _wert(con, 1, 1) is None
    assert pl.betrag_fuer(con, dict(_g(con, 1), betrag=-70.0), dt.date(2027, 3, 20)) == -70.0


def test_rest_eintrag_zieht_auch_serien_ab():
    con = _db()
    _eintrag(con, 1, -1.0, kat="vers")
    _eintrag(con, 2, -4.0, kat="vers")
    con.execute("INSERT INTO serien VALUES(1,'giro','vers',-100.0,1,'2026-12-01',0,NULL)")
    con.execute("INSERT INTO serien VALUES(2,'giro','vers',-30.0,3,'2026-12-01',0,NULL)")   # nur Mär, Jun, ...
    con.execute("INSERT INTO serien VALUES(3,'giro','vers',-7.0,1,'2026-12-01',1,NULL)")    # gesperrt
    _plan(con, "vers", 110.0, 110.0, 140.0)
    pl.verknuepfen(con, 1, "rest:Versicherung")
    assert _wert(con, 1, 1) == -6.0
    assert _wert(con, 1, 3) == -6.0


def test_rest_ohne_differenz_entfaellt():
    con = _db()
    _eintrag(con, 1, -1.0, kat="vers")
    con.execute("INSERT INTO serien VALUES(1,'giro','vers',-100.0,1,'2026-12-01',0,NULL)")
    _plan(con, "vers", 100.0)
    pl.verknuepfen(con, 1, "rest:vers")
    assert _wert(con, 1) is None


def test_tabellenzeile_gilt_fuer_jaehrliche_eintraege():
    con = _db()
    _eintrag(con, 1, -200.0, kat="vers", w=12, datum="2027-09-15", konto="gk")
    con.execute("INSERT INTO fach_zeilen(id, tabelle_id) VALUES(9,'v')")
    con.execute("INSERT INTO fach_werte VALUES(9,2027,9,240.0)")
    pl.verknuepfen(con, 1, "zeile:9")
    assert _g(con, 1)["betrag"] == -240.0
    assert pl._kategorie(con, 1) is None


def test_vorschau_und_liste_zeigen_den_planwert():
    con = _db()
    _eintrag(con, 1, -70.0)
    _plan(con, "netz", 60.0, 50.0)
    pl.verknuepfen(con, 1, "netz")
    betraege = [g["betrag"] for _d, g, _v in gp.posten(con, "giro", HEUTE, dt.date(2027, 2, 28))]
    assert betraege == [-60.0, -50.0]
    con.execute("UPDATE plan SET betrag=65.0 WHERE monat=1")
    assert gp.uebersicht(con, HEUTE)["seiten"][0]["zeilen"][0]["betrag"] == -65.0


def test_rest_zaehlt_eine_vom_eintrag_abgedeckte_serie_nicht_doppelt():
    con = _db()
    _eintrag(con, 1, -1.0, kat="vers")
    _eintrag(con, 2, -100.0, kat="vers")                    # deckt die Serie ab, die Vorschau zeigt nur den Eintrag
    con.execute("INSERT INTO serien VALUES(1,'giro','vers',-100.0,1,'2026-12-01',0,NULL)")
    _plan(con, "vers", 110.0)
    pl.verknuepfen(con, 1, "rest:vers")
    assert _wert(con, 1) == -10.0


def _zeilen(con, *zeilen):
    """(zeile_id, tabelle, betrag, bis_jahr) mit dem Betrag im Januar 2027."""
    for nr, tid, betrag, bis in zeilen:
        con.execute("INSERT INTO fach_zeilen(id, tabelle_id, bis_jahr) VALUES(?,?,?)", (nr, tid, bis))
        con.execute("INSERT INTO fach_werte VALUES(?,2027,1,?)", (nr, betrag))


def test_mehrere_zeilen_ergeben_eine_abbuchung():
    con = _db()
    _eintrag(con, 1, -1.0, datum="2027-01-04")
    _zeilen(con, (1, "v", 80.0, None), (2, "v", 7.5, None), (3, "v", 7.5, None))
    pl.verknuepfen(con, 1, "zeile:1+2+3")
    assert _g(con, 1)["betrag"] == -95.0


def test_zeile_minus_fester_anteil():
    con = _db()
    _eintrag(con, 1, -1.0)
    _zeilen(con, (1, "v", 60.0, None))
    pl.verknuepfen(con, 1, "zeile:1-4.5")
    assert _wert(con, 1) == -55.5


def test_ganze_tabelle_ohne_entfernte_zeilen():
    con = _db()
    _eintrag(con, 1, -1.0, w=3, datum="2027-01-15")
    _zeilen(con, (1, "stadt", 100.0, None), (2, "stadt", 20.0, None), (3, "stadt", 9.0, 2026), (4, "andere", 5.0, None))
    pl.verknuepfen(con, 1, "tabelle:stadt")
    assert _g(con, 1)["betrag"] == -120.0
    assert pl._kategorie(con, 1) is None


def test_unbekannte_zeile_oder_tabelle_wird_abgelehnt():
    con = _db()
    _eintrag(con, 1, -1.0)
    _zeilen(con, (1, "v", 80.0, None))
    for angabe in ("zeile:1+9", "tabelle:nix", "zeile:"):
        with pytest.raises(ValueError):
            pl.verknuepfen(con, 1, angabe)
