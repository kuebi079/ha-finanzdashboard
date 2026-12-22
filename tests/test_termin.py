"""Korrektur einzelner Termine und „ein Bankumsatz nur einmal“ (finanzen_termin)."""
import datetime as dt
import importlib.util
import sqlite3
from pathlib import Path

ORDNER = Path(__file__).resolve().parents[1] / "config" / "finanzen"


def _lade(name):
    spec = importlib.util.spec_from_file_location(name, ORDNER / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gp, tm = _lade("finanzen_geplant"), _lade("finanzen_termin")
HEUTE = dt.date(2026, 12, 22)


def _db():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE buchungen(id INTEGER PRIMARY KEY, konto_id, datum, betrag, gegenpartei,
                   verwendungszweck, quelle, kategorie_id)""")
    gp._tabelle(con)
    return con


def _plan(con, id, datum, betrag, text, stichwort=None, w=1, kat="k"):
    con.execute("""INSERT INTO geplant(id,konto_id,datum,betrag,text,kategorie_id,erstellt_am,wiederholung,empfaenger)
                   VALUES(?,?,?,?,?,?,?,?,?)""", (id, "giro", datum, betrag, text, kat, "2026-11-01", w, stichwort))


def _bank(con, id, datum, betrag, name="Beispielnetz GmbH"):
    con.execute("INSERT INTO buchungen VALUES(?,'giro',?,?,?,'Internet','bank',NULL)", (id, datum, betrag, name))


def _daten(con):
    return {r["id"]: r["datum"] for r in con.execute("SELECT id, datum FROM geplant")}


def test_umsatz_erledigt_nur_einen_eintrag_auch_im_naechsten_lauf():
    con = _db()
    _plan(con, 27, "2026-12-24", -49.90, "Festnetz", "beispielnetz")
    _plan(con, 28, "2026-12-26", -29.90, "Mobil", "beispielnetz")
    _bank(con, 1, "2026-12-22", -39.90)
    gp.abgleichen(con, HEUTE)
    gp.abgleichen(con, HEUTE)
    assert _daten(con) == {27: "2027-01-24", 28: "2026-12-26"}


def test_betrag_nur_diesmal():
    con = _db()
    _plan(con, 27, "2026-12-24", -49.90, "Festnetz")
    tm.aktion(con, "betrag", "geplant", 27, "2026-12-24", "39,90", heute=HEUTE)
    betraege = [g["betrag"] for _d, g, _v in gp.posten(con, "giro", HEUTE, dt.date(2027, 2, 28))]
    assert betraege == [-39.90, -49.90, -49.90]
    tm.aktion(con, "betrag", "geplant", 27, "2026-12-24", "", heute=HEUTE)
    assert gp.posten(con, "giro", HEUTE)[0][1]["betrag"] == -49.90


def test_erledigt_mit_buchung_rueckt_weiter_und_verbraucht_sie():
    con = _db()
    _plan(con, 27, "2026-12-24", -49.90, "Festnetz")
    _bank(con, 1, "2026-12-22", -39.90)
    assert [b["id"] for b in tm.buchungen_zur_wahl(con, "geplant", 27, HEUTE)["buchungen"]] == [1]
    tm.aktion(con, "erledigt", "geplant", 27, "2026-12-24", bank_id=1, heute=HEUTE)
    assert _daten(con) == {27: "2027-01-24"}
    assert tm.verbraucht(con) == {1}


def test_auslassen_eines_spaeteren_termins():
    con = _db()
    _plan(con, 27, "2026-12-24", -49.90, "Festnetz")
    # 24.01.2027 ist ein Sonntag: die Vorschau zeigt den 25.01.
    anzeige = [d for d, _g, _v in gp.posten(con, "giro", HEUTE, dt.date(2027, 3, 1))][1]
    tm.aktion(con, "auslassen", "geplant", 27, anzeige.isoformat(), heute=HEUTE)
    termine = [d for d, _g, _v in gp.posten(con, "giro", HEUTE, dt.date(2027, 3, 1))]
    assert anzeige not in termine and len(termine) == 2
    assert _daten(con) == {27: "2026-12-24"}


def test_einmaligen_eintrag_als_erledigt_entfernen():
    con = _db()
    _plan(con, 5, "2026-12-24", -12.0, "Bäcker", w=0)
    tm.aktion(con, "erledigt", "geplant", 5, "2026-12-24", heute=HEUTE)
    assert _daten(con) == {}


def test_serie_abgedeckt_und_ausnahmen():
    con = _db()
    con.execute("CREATE TABLE serien(id INTEGER PRIMARY KEY, konto_id, betrag, kategorie_id)")
    con.execute("INSERT INTO serien VALUES(36,'giro',-49.90,'k')")
    con.execute("INSERT INTO serien VALUES(37,'giro',-14.95,'x')")
    _plan(con, 27, "2027-01-24", -49.90, "Festnetz")
    d = dt.date(2026, 12, 24)
    posten = lambda: {d: [{"a": "serie", "i": 36, "b": -49.90}, {"a": "serie", "i": 37, "b": -14.95},
                          {"a": "bank", "b": -5}]}
    tage = posten()
    tm.serien_anpassen(con, tage)
    assert [p.get("i") for p in tage[d]] == [37, None]
    tm.aktion(con, "betrag", "serie", 37, d.isoformat(), "20", heute=HEUTE)
    tage = posten()
    tm.serien_anpassen(con, tage)
    assert tage[d][0]["b"] == -20
    tm.aktion(con, "auslassen", "serie", 37, d.isoformat(), heute=HEUTE)
    tage = posten()
    tm.serien_anpassen(con, tage)
    assert [p.get("i") for p in tage[d]] == [None]


def test_datum_zurueck_holt_geloeschten_termin_wieder():
    con = _db()
    _plan(con, 27, "2026-12-24", -49.90, "Festnetz")
    tm.aktion(con, "auslassen", "geplant", 27, "2026-12-24", heute=HEUTE)
    assert _daten(con) == {27: "2027-01-24"}
    gp.datum_aendern(con, 27, "2026-12-24")
    gp.abgleichen(con, HEUTE)
    assert _daten(con) == {27: "2026-12-24"}


def test_wochenserie_nachbartermin_bleibt_eigenstaendig():
    con = _db()
    con.execute("CREATE TABLE serien(id INTEGER PRIMARY KEY, konto_id, betrag, kategorie_id, intervall)")
    con.execute("INSERT INTO serien VALUES(5,'giro',-10,'x',-7)")
    tm.aktion(con, "betrag", "serie", 5, "2027-04-01", "11", heute=HEUTE)
    tm.aktion(con, "betrag", "serie", 5, "2027-04-06", "12", heute=HEUTE)   # Feiertag: nur 5 Tage Abstand
    assert tm.ausnahme(con, "serie", 5, dt.date(2027, 4, 1))["betrag"] == -11
    assert tm.ausnahme(con, "serie", 5, dt.date(2027, 4, 6))["betrag"] == -12


def test_ein_planeintrag_blendet_nur_eine_serie_aus():
    con = _db()
    con.execute("CREATE TABLE serien(id INTEGER PRIMARY KEY, konto_id, betrag, kategorie_id, intervall)")
    con.execute("INSERT INTO serien VALUES(1,'giro',-35,'k',1)")
    con.execute("INSERT INTO serien VALUES(2,'giro',-36,'k',1)")
    _plan(con, 50, "2027-01-15", -36, "Sparplan")
    d = dt.date(2027, 1, 15)
    tage = {d: [{"a": "serie", "i": 1, "b": -35}, {"a": "serie", "i": 2, "b": -36}]}
    tm.serien_anpassen(con, tage)
    assert [p["i"] for p in tage[d]] == [1]


def test_zuordnung_deckt_so_viele_serien_wie_moeglich():
    serien = [{"id": i, "konto_id": "g", "kategorie_id": "k", "betrag": b} for i, b in ((1, -100), (2, -112))]
    eintraege = [{"id": i, "konto_id": "g", "kategorie_id": "k", "betrag": b} for i, b in ((10, -101), (11, -88))]
    assert tm._abgedeckte(serien, eintraege) == {1, 2}


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
            print("ok", name)
