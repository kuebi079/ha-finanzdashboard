"""Finanzen: Wochenbudget und Ist-Abgleich der variablen Ausgaben – Sensor sensor.finanzen_wochen und Dienste."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_wochen.py"
SENSOR = "sensor.finanzen_wochen"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_wochen", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


wo = task.executor(_lade, PFAD)


def _w(name, *args, **kwargs):
    try:
        return task.executor(wo.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "WochenFehler":
            raise HomeAssistantError(f"Wochen: {err}")
        log.error(f"Finanzen-Wochen: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Wochen: interner Fehler bei {name} ({err})")


def _neu_rechnen():
    u = _w("uebersicht")
    state.set(SENSOR, u["seiten"][u["aktuell"]]["summe"]["budget"], new_attributes={
        "friendly_name": "Wochenbudget", "icon": "mdi:calendar-week", "unit_of_measurement": "€",
        "seiten": u["seiten"], "aktuell": u["aktuell"], "monat": u["monat"], "extra": u.get("extra"), "berechnet": u["berechnet"]})


@time_trigger("startup")
@time_trigger("cron(5 0 * * *)")
@state_trigger("sensor.finanzen_gesamt.berechnet")
def finanzen_wochen_automatisch(**kwargs):
    try:
        _neu_rechnen()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Wochen: {err}")


@service
def finanzen_wochen_aktualisieren():
    """yaml
name: Wochenbudget neu berechnen
description: Berechnet Wochenbudget und Ist-Abgleich neu.
"""
    _neu_rechnen()


@service
def finanzen_wochen_ist(kategorie=None, woche=None, betrag=None):
    """yaml
name: Wochen-Ist eintragen
description: Trägt das Ist einer Kategorie für eine Woche ein. Leerer Betrag setzt auf die Buchungen zurück.
fields:
  kategorie: {description: "ID oder Name der variablen Kategorie", selector: {text: {}}}
  woche: {description: "Datum innerhalb der Woche (JJJJ-MM-TT)", selector: {text: {}}}
  betrag: {description: "Ist-Betrag in Euro, leer = aus Buchungen", selector: {text: {}}}
"""
    e = _w("ist_setzen", kategorie, woche, betrag)
    log.info(f"Finanzen-Wochen: {e}")
    _neu_rechnen()
