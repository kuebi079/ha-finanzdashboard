"""Finanzen: Klarna – Historie, neue Käufe/Raten, Sensor sensor.finanzen_klarna."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_klarna.py"
SENSOR = "sensor.finanzen_klarna"
K_ID = "input_number.finanzen_klarna_id"
K_HAENDLER = "input_text.finanzen_klarna_haendler"
K_BETRAG = "input_number.finanzen_klarna_betrag"
K_DATUM = "input_datetime.finanzen_klarna_faellig"
K_RATEN = "input_number.finanzen_klarna_raten"
OFFSET = "input_number.finanzen_tag_offset"
KONTO = "input_select.finanzen_tag_konto"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_klarna", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kl = task.executor(_lade, PFAD)


def _k(name, *args, **kwargs):
    try:
        return task.executor(kl.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "KlarnaFehler":
            raise HomeAssistantError(f"Klarna: {err}")
        log.error(f"Finanzen-Klarna: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Klarna: interner Fehler bei {name} ({err})")


def _schreiben():
    l = _k("liste")
    state.set(SENSOR, l["geplant"], new_attributes={
        "friendly_name": "Klarna geplant", "icon": "mdi:credit-card-clock-outline", "umsaetze": l["zeilen"],
        "monate": l["monate"], "unit_of_measurement": "geplant"})


def _aktualisieren():
    _schreiben()
    service.call("pyscript", "finanzen_tage_aktualisieren")


@time_trigger("startup")
def finanzen_klarna_start():
    try:
        _schreiben()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Klarna: {err}")


@time_trigger("cron(50 6,18 * * *)")
def finanzen_klarna_taeglich():
    _schreiben()


@service
def finanzen_klarna_importieren(daten=None):
    """yaml
name: Klarna-Historie importieren
description: Liest eine Liste bezahlter Klarna-Umsätze (d, h, b, n, g, s) in die Datenbank.
fields:
  daten: {description: "Liste von Umsätzen", selector: {object: {}}}
"""
    e = _k("importieren", daten or [])
    log.info(f"Finanzen-Klarna: Import {e}")
    _schreiben()


@service
def finanzen_formular_klarna():
    """yaml
name: Klarna-Kauf vormerken
description: Legt Händler, Betrag, erste Fälligkeit und Raten aus der Maske als Buchungen auf dem Girokonto an.
"""
    e = _k("hinzufuegen", state.get(K_HAENDLER), float(state.get(K_BETRAG)), state.get(K_DATUM),
           int(float(state.get(K_RATEN))))
    log.info(f"Finanzen-Klarna: {e}")
    _aktualisieren()
    input_select.select_option(entity_id=KONTO, option="Girokonto")
    input_number.set_value(entity_id=OFFSET, value=max(-30, min(120, e["tage_bis"])))


@service
def finanzen_klarna_entfernen():
    """yaml
name: Geplanten Klarna-Eintrag entfernen
description: Entfernt den geplanten Eintrag mit der ID aus der Maske samt zukünftiger Buchungen.
"""
    _k("entfernen", int(float(state.get(K_ID))))
    _aktualisieren()


@service
def finanzen_klarna_zeigen():
    """yaml
name: Klarna-Folgebuchung in Tagesvorschau zeigen
description: Springt in der Tagesvorschau des Girokontos zur nächsten Buchung des gewählten Klarna-Eintrags.
"""
    tage = _k("tage_bis", int(float(state.get(K_ID))))
    input_select.select_option(entity_id=KONTO, option="Girokonto")
    input_number.set_value(entity_id=OFFSET, value=max(-30, min(120, tage)))
