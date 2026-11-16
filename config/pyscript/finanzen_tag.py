"""Finanzen: Tagesvorschau (wiederkehrende Umsätze, Tagessaldo) – Dienste und Sensor sensor.finanzen_tage."""
import datetime
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
TAG_PFAD = "/config/finanzen/finanzen_tag.py"
SENSOR = "sensor.finanzen_tage"
S_ID = "input_number.finanzen_serie_id"
S_AB = "input_datetime.finanzen_serie_endet_ab"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_tag", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tag = task.executor(_lade, TAG_PFAD)


def _t(name, *args, **kwargs):
    try:
        return task.executor(tag.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "TagFehler":
            raise HomeAssistantError(f"Tage: {err}")
        log.error(f"Finanzen-Tage: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Tage: interner Fehler bei {name} ({err})")


def _neu_rechnen():
    v = _t("alles")
    aktiv = len([s for s in v["serien"] if s["status"].startswith("aktiv")])
    state.set(SENSOR, aktiv, new_attributes={
        "friendly_name": "Tagesvorschau", "icon": "mdi:calendar-clock", "namen": v["namen"],
        "konten": v["konten"], "serien": v["serien"], "berechnet": v["berechnet"],
        "abgleich": v["abgleich"], "erkennung": v["erkennung"]})
    return v


@time_trigger("startup")
@time_trigger("cron(10 0 * * *)")
@state_trigger("sensor.finanzen_gesamt.berechnet")
def finanzen_tage_automatisch(**kwargs):
    try:
        v = _neu_rechnen()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Tage: {err}")
        return
    if v["abgleich"]["entfernt"]:
        service.call("pyscript", "finanzen_aktualisieren")


@service
def finanzen_tage_aktualisieren():
    """yaml
name: Tagesvorschau neu berechnen
description: Erkennt wiederkehrende Umsätze neu und berechnet die Tagesvorschau.
"""
    _neu_rechnen()


@service
def finanzen_serie_umschalten(serie_id=None, ab=None):
    """yaml
name: Serie sperren/entsperren
description: Schaltet eine erkannte Serie in der Tagesvorschau aus oder wieder ein. Mit "ab" endet sie erst ab diesem Monat.
fields:
  serie_id: {description: "ID der Serie (Standard: Feld im Dashboard)", selector: {number: {min: 1, max: 99999}}}
  ab: {description: "Endet ab diesem Datum/Monat (Standard: Feld im Dashboard)", selector: {text: {}}}
"""
    if serie_id is None:
        serie_id = int(float(state.get(S_ID)))
    if ab is None:
        ab = state.get(S_AB)
    ergebnis = _t("serie_umschalten", int(serie_id), ab)
    log.info(f"Finanzen-Tage: Serie {ergebnis}")
    try:
        input_datetime.set_datetime(entity_id=S_AB, date=datetime.date.today().isoformat())
    except Exception:
        pass
    _neu_rechnen()


@service
def finanzen_formular_serie():
    """yaml
name: Serie umschalten (Formular)
description: Sperrt oder entsperrt die Serie mit der ID aus dem Dashboard-Feld.
"""
    service.call("pyscript", "finanzen_serie_umschalten")
