"""Finanzen: Kredite – Sensor sensor.finanzen_kredit und Dienste (Monat nachtragen, Sondertilgung, Was-wäre-wenn)."""
import datetime
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_kredit.py"
SENSOR = "sensor.finanzen_kredit"
H_DATUM = "input_datetime.finanzen_kredit_datum"
H_ZINSEN = "input_number.finanzen_kredit_zinsen"
H_RATE = "input_number.finanzen_kredit_rate"
H_SONDER = "input_number.finanzen_kredit_sonder"
H_EXTRA = "input_number.finanzen_kredit_extra"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_kredit", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kr = task.executor(_lade, PFAD)


def _k(name, *args, **kwargs):
    try:
        return task.executor(kr.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "KreditFehler":
            raise HomeAssistantError(f"Kredit: {err}")
        log.error(f"Finanzen-Kredit: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Kredit: interner Fehler bei {name} ({err})")


def _zahl(entity):
    try:
        return float(state.get(entity))
    except Exception:
        return 0.0


def _neu_rechnen():
    u = _k("uebersicht", None, _zahl(H_EXTRA))
    state.set(SENSOR, u["rest_gesamt"], new_attributes={
        "friendly_name": "Kredite Restschuld", "icon": "mdi:bank-minus", "unit_of_measurement": "€",
        "kredite": u["kredite"], "seiten": u["seiten"], "hinweise": u["hinweise"], "berechnet": u["berechnet"]})
    return u


@time_trigger("startup")
@time_trigger("cron(20 0 * * *)")
@state_trigger("sensor.finanzen_gesamt.berechnet")
@state_trigger(H_EXTRA)
def finanzen_kredit_automatisch(**kwargs):
    try:
        _neu_rechnen()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Kredit: {err}")


@service
def finanzen_kredit_aktualisieren():
    """yaml
name: Kredite neu berechnen
description: Berechnet Restschuld, Zinsen, Tilgung und Prognose der Kredite neu.
"""
    _neu_rechnen()


@service
def finanzen_kredit_monat(datum=None, zinsen=None, rate=None, kredit_id=None):
    """yaml
name: Kreditrate mit echten Zinsen eintragen
description: Trägt eine Rate samt Zinsanteil vom Kontoauszug ein und ersetzt den Eintrag desselben Monats.
fields:
  datum: {description: "Buchungsdatum der Rate", selector: {date: {}}}
  zinsen: {description: "Zinsen laut Kontoauszug (EUR)", selector: {number: {min: 0, max: 5000, step: 0.01, mode: box}}}
  rate: {description: "Rate (leer oder 0 = vertragliche Rate)", selector: {number: {min: 0, max: 100000, step: 0.01, mode: box}}}
  kredit_id: {description: "Kredit (Standard: der erste)", selector: {text: {}}}
"""
    r = _k("monat_speichern", datum, zinsen, rate, kredit_id)
    log.info(f"Finanzen-Kredit: {r}")
    _neu_rechnen()


@service
def finanzen_kredit_sonder(datum=None, betrag=None, kredit_id=None):
    """yaml
name: Sondertilgung eintragen
description: Trägt eine Sondertilgung ein. Sie senkt die Restschuld, die Rate bleibt gleich.
fields:
  datum: {description: "Datum der Sondertilgung", selector: {date: {}}}
  betrag: {description: "Betrag (EUR)", selector: {number: {min: 1, max: 1000000, step: 0.01, mode: box}}}
  kredit_id: {description: "Kredit (Standard: der erste)", selector: {text: {}}}
"""
    r = _k("sonder_speichern", datum, betrag, kredit_id)
    log.info(f"Finanzen-Kredit: {r}")
    _neu_rechnen()


@service
def finanzen_kredit_letzten_loeschen(kredit_id=None):
    """yaml
name: Letzten Kredit-Eintrag löschen
description: Löscht den zuletzt von Hand eingetragenen Monat oder die letzte Sondertilgung.
fields:
  kredit_id: {description: "Kredit (Standard: der erste)", selector: {text: {}}}
"""
    r = _k("letzten_loeschen", kredit_id)
    log.info(f"Finanzen-Kredit: gelöscht {r}")
    _neu_rechnen()


def _heute():
    return datetime.date.today().isoformat()


@service
def finanzen_formular_kredit_monat():
    """yaml
name: Kreditrate eintragen (Formular)
description: Trägt Datum, Zinsen und Rate aus den Feldern im Dashboard ein.
"""
    zinsen = _zahl(H_ZINSEN)
    if zinsen <= 0:
        raise HomeAssistantError("Kredit: Bitte die Zinsen laut Kontoauszug eintragen")
    service.call("pyscript", "finanzen_kredit_monat", datum=state.get(H_DATUM), zinsen=zinsen, rate=_zahl(H_RATE))
    input_number.set_value(entity_id=H_ZINSEN, value=0)
    input_number.set_value(entity_id=H_RATE, value=0)


@service
def finanzen_formular_kredit_sonder():
    """yaml
name: Sondertilgung eintragen (Formular)
description: Trägt Datum und Betrag der Sondertilgung aus den Feldern im Dashboard ein.
"""
    betrag = _zahl(H_SONDER)
    if betrag <= 0:
        raise HomeAssistantError("Kredit: Bitte den Betrag der Sondertilgung eintragen")
    service.call("pyscript", "finanzen_kredit_sonder", datum=state.get(H_DATUM), betrag=betrag)
    input_number.set_value(entity_id=H_SONDER, value=0)
