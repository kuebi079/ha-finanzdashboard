"""Fach-Tabellen: eine Änderung in der Tabelle gilt auch für E&A-Zellen, die vorher von Hand gesetzt waren."""
from test_fach_taschengeld import HEUTE, con, f  # noqa: F401


def _plan(con, monat):
    return tuple(con.execute("SELECT betrag, quelle FROM plan WHERE jahr=2027 AND monat=?", (monat,)).fetchone())


def _hand(con, monat, betrag):
    con.execute("UPDATE plan SET betrag=?, quelle='manuell' WHERE jahr=2027 AND monat=?", (betrag, monat))


def test_tabellenaenderung_ueberschreibt_handwert(con):
    f.plan_schreiben(con, heute=HEUTE)
    _hand(con, 3, 80)
    _hand(con, 4, 90)
    f.mit_vorrang(con, "wert_setzen", 2, 2027, 3, 120, heute=HEUTE)
    f.plan_schreiben(con, heute=HEUTE)
    assert _plan(con, 3) == (120.0, "fach")
    assert _plan(con, 4) == (90.0, "manuell")   # unveränderter Tabellenmonat: Handwert bleibt


def test_ohne_ergebnisaenderung_bleibt_handwert(con):
    f.plan_schreiben(con, heute=HEUTE)
    _hand(con, 3, 80)
    f.mit_vorrang(con, "wert_setzen", 2, 2027, 3, 100, heute=HEUTE)   # gleicher Wert wie vorher
    f.mit_vorrang(con, "wert_setzen", 1, 2027, 3, 9, heute=HEUTE)     # Taschengeld zählt nicht im Plan
    f.plan_schreiben(con, heute=HEUTE)
    assert _plan(con, 3) == (80.0, "manuell")
