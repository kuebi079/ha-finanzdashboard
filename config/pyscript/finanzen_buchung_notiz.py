"""Finanzen: Notiz je Buchung – Dienst finanzen_buchung_notiz und Sensor sensor.finanzen_buchung_notizen.

Die Notiz liegt in der vorhandenen Spalte buchungen.notiz (Bank- und manuelle Buchungen).
Der Dienst ändert nur die Notiz (Kategorie, Betrag und Prognose bleiben unberührt, keine Neuberechnung).
Der Sensor liefert {buchung_id: notiz} für die Oberfläche (finanzen-notiz.js); Bank-Neuabrufe überschreiben
Notizen nicht (INSERT OR IGNORE auf bank_tx_id).
"""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
KERN_PFAD = "/config/finanzen/finanzen_kern.py"
SENSOR = "sensor.finanzen_buchung_notizen"
MAX_LAENGE = 500


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_kern_notiz", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _lesen(db):
    """Alle Notizen der letzten 400 Tage (und aller späteren Buchungen) als {id: text}."""
    import sqlite3
    con = sqlite3.connect(db, timeout=20)
    try:
        return {str(r[0]): r[1] for r in con.execute(
            "SELECT id, notiz FROM buchungen WHERE notiz IS NOT NULL AND TRIM(notiz) <> '' "
            "AND datum >= date('now', '-400 days')")}
    finally:
        con.close()


@pyscript_compile
def _bereinigen(text):
    """Eine Zeile, überflüssige Leerzeichen entfernt, höchstens MAX_LAENGE Zeichen."""
    return " ".join(str(text or "").split())[:500]


kern = task.executor(_lade, KERN_PFAD)


def _sensor():
    notizen = task.executor(_lesen, DB)
    state.set(SENSOR, len(notizen), new_attributes={
        "friendly_name": "Buchungsnotizen", "icon": "mdi:note-text-outline", "notizen": notizen})


@time_trigger("startup")
@state_trigger("sensor.finanzen_gesamt.berechnet")
def finanzen_buchung_notizen_aktualisieren(**kwargs):
    try:
        _sensor()
    except Exception as err:
        log.warning(f"Finanzen-Notizen: Sensor nicht aktualisiert: {err!r}")


@service
def finanzen_buchung_notiz(buchung_id=None, notiz=None):
    """yaml
name: Buchungsnotiz setzen
description: Speichert die Notiz einer Bank- oder manuellen Buchung (leer = Notiz löschen). Ändert nichts an Kategorie, Betrag oder Prognose.
fields:
  buchung_id: {description: "ID der Buchung", required: true, selector: {number: {min: 1, max: 1000000, mode: box}}}
  notiz: {description: "Notiz, höchstens 500 Zeichen (leer = löschen)", selector: {text: {}}}
"""
    if buchung_id in (None, "", "unknown"):
        raise HomeAssistantError("Notiz: buchung_id fehlt")
    text = _bereinigen(notiz)
    try:
        task.executor(kern.ausfuehren, DB, "buchung_aendern", int(float(buchung_id)), notiz=text)
    except Exception as err:
        if type(err).__name__ == "FinanzFehler":
            raise HomeAssistantError(f"Notiz: {err}")
        log.error(f"Finanzen-Notiz: Speichern fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Notiz: interner Fehler ({err})")
    _sensor()
