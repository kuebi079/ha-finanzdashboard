"""Serien mit Ultimo-Abbuchung (letzter Bankarbeitstag des Monats) und Spielraum je Monat."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "config", "finanzen"))
import finanzen_tag as tag  # noqa: E402


def _serie(*daten, betrag=-200.0):
    return tag._serie_aus([{"datum": d, "betrag": betrag, "gegenpartei": "Beispielbank", "verwendungszweck": "Rate",
                            "kategorie_id": None} for d in daten])


def test_ultimo_wird_erkannt_auch_wenn_ein_aelterer_termin_abweicht():
    s = _serie("2026-07-30", "2026-08-31", "2026-09-30", "2026-10-30", "2026-11-30")
    assert s["tag"] == 31


def test_fester_tag_bleibt():
    assert _serie("2026-09-15", "2026-10-15", "2026-11-16")["tag"] == 15
    assert _serie("2026-07-30", "2026-08-28", "2026-09-30")["tag"] == 30


def test_ultimo_rueckt_auf_den_letzten_bankarbeitstag_zurueck():
    s = _serie("2026-09-30", "2026-10-30", "2026-11-30")
    termine = [d for d, _ in tag._naechste_vorkommen(s, dt.date(2026, 12, 1), dt.date(2027, 3, 31))]
    assert termine == [dt.date(2026, 12, 30), dt.date(2027, 1, 29), dt.date(2027, 2, 26), dt.date(2027, 3, 31)]


def test_silvester_ist_kein_bankarbeitstag():
    bk = tag._bankkal()
    assert not bk.ist_bankarbeitstag(dt.date(2026, 12, 31))
    assert bk.ist_bankarbeitstag(dt.date(2026, 12, 24))
