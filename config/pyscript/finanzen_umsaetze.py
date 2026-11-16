"""Finanzen: Umsatzliste nach Kategorien – Sensor sensor.finanzen_umsaetze und Dienst zum Ändern der Kategorie.

Die Seiten (ca. 600 KB) liegen nicht mehr als Sensor-Attribut im Zustandsspeicher, sondern als JSON unter
/config/finanzen/cache/umsaetze.json; die Karte finanzen-grid-card-q holt sie per pyscript.finanzen_app_lesen.
"""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_umsaetze.py"
SENSOR = "sensor.finanzen_umsaetze"
CACHE_DIR = "/config/finanzen/cache"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_umsaetze", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _cache(ordner, name, daten):
    """Daten als JSON ablegen (erst in eine Temp-Datei, dann umbenennen: nie eine halbe Datei lesbar)."""
    import json
    import os
    os.makedirs(ordner, exist_ok=True)
    tmp = f"{ordner}/{name}.json.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, default=str)
    os.replace(tmp, f"{ordner}/{name}.json")


um = task.executor(_lade, PFAD)


def _u(name, *args, **kwargs):
    try:
        return task.executor(um.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ in ("UmsatzFehler", "PruefFehler", "FinanzFehler"):
            raise HomeAssistantError(f"Umsätze: {err}")
        log.error(f"Finanzen-Umsätze: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Umsätze: interner Fehler ({err})")


def _sensor():
    u = _u("uebersicht")
    task.executor(_cache, CACHE_DIR, "umsaetze", u["seiten"])   # erst die Daten, dann das Signal (berechnet)
    state.set(SENSOR, u["anzahl"], new_attributes={
        "friendly_name": "Umsatzliste", "icon": "mdi:format-list-bulleted",
        "berechnet": u["berechnet"]})


@time_trigger("startup")
@state_trigger("sensor.finanzen_gesamt.berechnet", "sensor.finanzen_tage.berechnet")
def finanzen_umsaetze_aktualisieren(**kwargs):
    try:
        _sensor()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Umsätze: {err}")


@service
def finanzen_umsatz_kategorie(art=None, id=None, kategorie=None):
    """yaml
name: Kategorie eines Umsatzes ändern
description: Setzt die Kategorie eines Bank-/manuellen Umsatzes (art=buchung) oder eines geplanten Eintrags (art=geplant).
fields:
  art: {description: "buchung oder geplant", selector: {text: {}}}
  id: {description: "ID des Eintrags", selector: {number: {min: 1, max: 1000000, mode: box}}}
  kategorie: {description: "Kategorie-ID, leer = ohne Kategorie", selector: {text: {}}}
"""
    r = _u("kategorie_setzen", art, id, kategorie)
    log.info(f"Finanzen-Umsätze: {r}")
    if art == "geplant":
        service.call("pyscript", "finanzen_tage_aktualisieren")
    else:
        service.call("pyscript", "finanzen_aktualisieren")
    _sensor()
