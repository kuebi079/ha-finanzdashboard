"""Finanzen: Umsätze prüfen – Sensor sensor.finanzen_pruefen und Dienst zum Zuordnen.

Die Seiten liegen nicht mehr als Sensor-Attribut im Zustandsspeicher, sondern als JSON unter
/config/finanzen/cache/pruefen.json; die Karte finanzen-grid-card-q holt sie per pyscript.finanzen_app_lesen.
"""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_pruefen.py"
SENSOR = "sensor.finanzen_pruefen"
CACHE_DIR = "/config/finanzen/cache"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_pruefen", pfad)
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


pr = task.executor(_lade, PFAD)


def _p(name, *args, **kwargs):
    try:
        return task.executor(pr.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ in ("PruefFehler", "FinanzFehler"):
            raise HomeAssistantError(f"Prüfen: {err}")
        log.error(f"Finanzen-Prüfen: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Prüfen: interner Fehler ({err})")


def _sensor():
    u = _p("uebersicht")
    task.executor(_cache, CACHE_DIR, "pruefen", u["seiten"])   # erst die Daten, dann das Signal (berechnet)
    state.set(SENSOR, u["offen"], new_attributes={
        "friendly_name": "Umsätze prüfen", "icon": "mdi:tray-full", "berechnet": u["berechnet"]})


@time_trigger("startup")
@state_trigger("sensor.finanzen_gesamt.berechnet")
def finanzen_pruefen_aktualisieren(**kwargs):
    try:
        _sensor()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Prüfen: {err}")


@service
def finanzen_pruefen_zuordnen(buchung_id=None, kategorie=None, gleiche=False):
    """yaml
name: Umsatz kategorisieren
description: Setzt die Kategorie eines Bankumsatzes, optional auch für alle offenen Umsätze derselben Gegenpartei.
fields:
  buchung_id: {description: "ID der Buchung", selector: {number: {min: 1, max: 1000000, mode: box}}}
  kategorie: {description: "Kategorie-ID, leer = zurück auf zu prüfen", selector: {text: {}}}
  gleiche: {description: "Auch offene Umsätze derselben Gegenpartei", selector: {boolean: {}}}
"""
    r = _p("zuordnen", buchung_id, kategorie, gleiche)
    log.info(f"Finanzen-Prüfen: {r['n']} Umsätze zugeordnet")
    service.call("pyscript", "finanzen_aktualisieren")


@service
def finanzen_kategorie_gruppe(kategorie=None, gruppe=None):
    """yaml
name: Kategorie-Gruppe ändern
description: Verschiebt eine Kategorie in eine andere Budget-Gruppe.
fields:
  kategorie: {description: "Kategorie-ID oder Name", selector: {text: {}}}
  gruppe: {description: "einnahme, fixkosten, gk_umlage, rueckstellung, sparen, kredit, erstattung, variabel, umbuchung", selector: {text: {}}}
"""
    r = _p("kategorie_gruppe_setzen", kategorie, gruppe)
    log.info(f"Finanzen-Prüfen: Kategorie-Gruppe {r}")
    service.call("pyscript", "finanzen_aktualisieren")
