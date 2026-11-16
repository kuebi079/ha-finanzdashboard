"""Finanzen: PayPal – Freigabe, Umsätze, Zahlungsart (30 Tage / Ratenkauf), Sensor sensor.finanzen_paypal."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_paypal.py"
SENSOR = "sensor.finanzen_paypal"
RUECKGABE = "input_text.finanzen_paypal_ruckgabe_adresse"
P_ID = "input_number.finanzen_paypal_id"
P_ART = "input_select.finanzen_paypal_art"
P_RATEN = "input_number.finanzen_paypal_raten"
OFFSET = "input_number.finanzen_tag_offset"
KONTO = "input_select.finanzen_tag_konto"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_paypal", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


pp = task.executor(_lade, PFAD)


def _p(name, *args, **kwargs):
    try:
        return task.executor(pp.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "PayPalFehler":
            raise HomeAssistantError(f"PayPal: {err}")
        log.error(f"Finanzen-PayPal: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"PayPal: interner Fehler bei {name} ({err})")


def _schreiben():
    s = _p("status")
    l = _p("liste")
    state.set(SENSOR, l["offen"], new_attributes={
        "friendly_name": "PayPal offen", "icon": "mdi:alpha-p-circle-outline", "umsaetze": l["zeilen"],
        "zustand": s["zustand"], "gueltig_bis": s["gueltig_bis"], "tage_rest": s["tage_rest"],
        "letzter_abruf": s["letzter_abruf"], "unit_of_measurement": "offen"})
    return s


@time_trigger("startup")
def finanzen_paypal_start():
    try:
        _schreiben()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-PayPal: {err}")


@time_trigger("cron(40 6,18 * * *)")
def finanzen_paypal_taeglich():
    s = _p("status")
    if s["zustand"] == "Verbunden":
        try:
            _p("abrufen")
        except HomeAssistantError as err:
            log.warning(f"Finanzen-PayPal: Abruf fehlgeschlagen: {err}")
        _schreiben()
        service.call("pyscript", "finanzen_tage_aktualisieren")


@service
def finanzen_paypal_freigabe_starten():
    """yaml
name: PayPal-Freigabe starten
description: Erzeugt den Freigabe-Link für PayPal (als Benachrichtigung).
"""
    e = _p("auth_starten")
    persistent_notification.create(
        title="PayPal-Freigabe",
        message=f"[Hier bei PayPal freigeben]({e['url']})\n\nDanach landest du auf enablebanking.com. Komplette "
                "Adresse aus der Adresszeile in das Feld „Rückgabe-Adresse“ (Ansicht PayPal) einfügen und "
                "„Freigabe abschließen“ tippen.", notification_id="finanzen_paypal_freigabe")


@service
def finanzen_paypal_freigabe_abschliessen(adresse=None):
    """yaml
name: PayPal-Freigabe abschließen
description: Tauscht die Rückgabe-Adresse gegen eine PayPal-Sitzung und holt die Umsätze.
fields:
  adresse: {description: "Komplette Adresse (Standard: Feld im Dashboard)", selector: {text: {}}}
"""
    eingabe = adresse or state.get(RUECKGABE)
    if eingabe in (None, "", "unknown", "unavailable"):
        raise HomeAssistantError("PayPal: Bitte zuerst die Rückgabe-Adresse einfügen")
    _p("sitzung_einloesen", eingabe)
    input_text.set_value(entity_id=RUECKGABE, value="")
    persistent_notification.dismiss(notification_id="finanzen_paypal_freigabe")
    _p("abrufen")
    _schreiben()


@service
def finanzen_paypal_abrufen():
    """yaml
name: PayPal abrufen
description: Holt neue PayPal-Umsätze.
"""
    try:
        _p("abrufen")
    finally:
        _schreiben()


@service
def finanzen_formular_paypal():
    """yaml
name: PayPal-Zahlungsart setzen
description: Setzt Zahlungsart (und Raten) für den PayPal-Umsatz mit der ID aus der Maske und legt die Folgebuchungen auf dem Girokonto an.
"""
    e = _p("zahlungsart_setzen", int(float(state.get(P_ID))), state.get(P_ART), int(float(state.get(P_RATEN))))
    log.info(f"Finanzen-PayPal: {e}")
    _schreiben()
    service.call("pyscript", "finanzen_tage_aktualisieren")
    if e["tage_bis"] is not None:
        input_select.select_option(entity_id=KONTO, option="Girokonto")
        input_number.set_value(entity_id=OFFSET, value=max(-30, min(120, e["tage_bis"])))


@service
def finanzen_paypal_zeigen():
    """yaml
name: Folgebuchung in Tagesvorschau zeigen
description: Springt in der Tagesvorschau des Girokontos zum Datum der Folgebuchung des gewählten PayPal-Umsatzes.
"""
    tage = _p("tage_bis", int(float(state.get(P_ID))))
    input_select.select_option(entity_id=KONTO, option="Girokonto")
    input_number.set_value(entity_id=OFFSET, value=max(-30, min(120, tage)))
