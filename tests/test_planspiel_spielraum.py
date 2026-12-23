"""Planspiel: Das persönliche Budget zählt zum Spielraum und wird nicht abgezogen."""
import importlib
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "config" / "finanzen"))
kern = importlib.import_module("finanzen_kern")
planspiel = importlib.import_module("finanzen_planspiel")

GRUPPEN = {"gehalt": "einnahme", "miete": "fixkosten", "persoenliches_budget": "fixkosten", "essen": "variabel"}


def test_spielraum_enthaelt_persoenliches_budget():
    plan = {"gehalt": 3000.0, "miete": 800.0, "persoenliches_budget": 200.0, "essen": 400.0}
    assert planspiel._spielraum(plan, GRUPPEN, kern) == 3000 - 800
