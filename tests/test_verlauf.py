"""Tests für den Simulator-Verlauf (Reiter „Verlauf“, Tiefstand erklären) und die Gehaltsregel der Tagesvorschau.
Aufruf: python3 tests/test_verlauf.py config/finanzen"""
import datetime as dt
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_sim as s  # noqa: E402
import finanzen_tag as tag  # noqa: E402

FEHLER = 0
D = dt.date.fromisoformat


def pruefe(name, ok, info=""):
    global FEHLER
    print(("OK    " if ok else "FEHLER ") + name + (f"  {info}" if not ok else ""))
    FEHLER += 0 if ok else 1


H = D("2026-12-01")
liste = [H + dt.timedelta(days=i) for i in range(6)]
# Giro: 100 → Miete −60 (Tag 1) → nichts → Einkauf −30 und simulierter Zugang +10 (Tag 3) → Tag 4 −5 ohne benannte Bewegung → gleich
basis = {"giro": [100.0, 40.0, 40.0, 10.0, 5.0, 5.0]}
bew = {"giro": {"2026-12-02": [["Miete", -60.0, "Serie"]],
                "2026-12-04": [["Einkauf", -30.0, "geplant"], ["Szenario: Urlaub", 10.0, "Simulation"]]}}
v = s._verlauf_bauen(liste, basis, {"giro": "Girokonto"}, bew)
pruefe("Konto und Gesamt vorhanden", set(v) == {"Girokonto", "Gesamt"}, list(v))
pruefe("Tag ohne Bewegung fehlt", "2026-12-03" not in v["Girokonto"], v["Girokonto"].keys())
pruefe("Miete steht am Tag", v["Girokonto"]["2026-12-02"] == [["Miete", -60.0, "Serie"]], v["Girokonto"]["2026-12-02"])
pruefe("Simulation steht hinter den Basisposten", [x[2] for x in v["Girokonto"]["2026-12-04"]] == ["geplant", "Simulation"], v["Girokonto"]["2026-12-04"])
pruefe("Nicht benannte Änderung wird zur Rest-Zeile",
       v["Girokonto"]["2026-12-05"] == [["Sonstiges (Rest zur Linie)", -5.0, "Rest"]], v["Girokonto"].get("2026-12-05"))
pruefe("Gesamt trägt den Kontonamen", v["Gesamt"]["2026-12-02"][0][0] == "[Girokonto] Miete", v["Gesamt"]["2026-12-02"])
# Simulation heute wirkt schon am ersten Tag
v0 = s._verlauf_bauen(liste, {"giro": [90.0] + [90.0] * 5}, {"giro": "G"}, {"giro": {"2026-12-01": [["x", -1.0, "Bank"], ["Sim", -10.0, "Simulation"]]}})
pruefe("Tag 0: nur Simulation, keine Basisposten", v0["G"]["2026-12-01"] == [["Sim", -10.0, "Simulation"]], v0["G"])
# Tiefstand über mehrere Tage
pruefe("gleich_bis: Linie bleibt gleich", s._gleich_bis(liste, [5, 3, 1, 1, 1, 9], 2, 5) == 4)
pruefe("gleich_bis: Endgrenze", s._gleich_bis(liste, [5, 3, 1, 1, 1, 1], 2, 5) == 5)
# Gehaltsregel: Zahlung ab Tag 20 gilt den Planbetrag des Folgemonats
tag._PLAN_CACHE.clear()
tag._PLAN_CACHE[(2027, 1)] = {"gehalt": 4824.53}
serie = {"betrag": 5201.53, "kategorie_id": "gehalt"}
kat = {"gehalt": "Gehalt", "x": "Sonstiges"}
pruefe("Dezember-Gehalt = Januar-Plan", tag._serienbetrag(None, serie, D("2026-12-29"), kat) == 4824.53)
pruefe("Gehalt vor Tag 20 bleibt", tag._serienbetrag(None, serie, D("2026-12-15"), kat) == 5201.53)
pruefe("andere Kategorie bleibt", tag._serienbetrag(None, {"betrag": 5201.53, "kategorie_id": "x"}, D("2026-12-29"), kat) == 5201.53)
pruefe("Ausgabe bleibt", tag._serienbetrag(None, {"betrag": -50.0, "kategorie_id": "gehalt"}, D("2026-12-29"), kat) == -50.0)
tag._PLAN_CACHE[(2027, 2)] = {}
pruefe("ohne Planbetrag bleibt der Serienbetrag", tag._serienbetrag(None, serie, D("2027-01-29"), kat) == 5201.53)
print(f"FEHLER: {FEHLER}")
sys.exit(1 if FEHLER else 0)
