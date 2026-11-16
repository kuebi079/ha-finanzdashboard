"""Finanzen: Bankanbindung (Enable Banking) – Dienste, Status-Sensor, tägliche Abfrage.

Ablage: /config/pyscript/finanzen_bank.py
Logik:  /config/finanzen/finanzen_bank.py   ·   Schlüssel: /config/.finanzen_keys/*.pem
"""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
BANK_PFAD = "/config/finanzen/finanzen_bank.py"
RUECKGABE = "input_text.finanzen_bank_ruckgabe_adresse"
STATUS = "sensor.finanzen_bank_status"
LISTE = "sensor.finanzen_zu_pruefen"

TEXTE = {"nicht_verbunden": "Nicht verbunden", "verbunden": "Verbunden",
         "laeuft_bald_ab": "Läuft bald ab", "abgelaufen": "Abgelaufen"}


@pyscript_compile
def _lade_bank(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_bank", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


bank = task.executor(_lade_bank, BANK_PFAD)


def _bank(name, *args, **kwargs):
    try:
        return task.executor(bank.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "BankFehler":
            raise HomeAssistantError(f"Bank: {err}")
        log.error(f"Finanzen-Bank: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Bank: interner Fehler bei {name} ({err})")


def _status_schreiben():
    s = _bank("status")
    liste = _bank("zu_pruefen", 30)
    state.set(STATUS, TEXTE.get(s["zustand"], s["zustand"]), new_attributes={
        "friendly_name": "Bankverbindung", "icon": "mdi:bank-check",
        "zustand": s["zustand"], "gueltig_bis": s["gueltig_bis"], "tage_rest": s["tage_rest"],
        "letzter_abruf": s["letzter_abruf"], "letzter_fehler": s["letzter_fehler"]})
    state.set(LISTE, s["zu_pruefen"], new_attributes={
        "friendly_name": "Umsätze zu prüfen", "icon": "mdi:tray-full", "umsaetze": liste})
    return s


def _aktualisieren():
    service.call("pyscript", "finanzen_aktualisieren")


def _melden(titel, text, nid):
    persistent_notification.create(title=titel, message=text, notification_id=nid)


@time_trigger("startup")
def finanzen_bank_start():
    try:
        _status_schreiben()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Bank: Status nicht verfügbar: {err}")


@time_trigger("cron(30 6,18 * * *)")
def finanzen_bank_taeglich():
    """Zweimal täglich Salden und Umsätze holen (PSD2: höchstens 4 automatische Abrufe pro Tag);
    vor Ablauf der Freigabe erinnern."""
    s = _bank("status")
    if s["zustand"] in ("verbunden", "laeuft_bald_ab"):
        try:
            _bank("abrufen")
        except HomeAssistantError as err:
            log.warning(f"Finanzen-Bank: Abruf fehlgeschlagen: {err}")
        s = _status_schreiben()
        _aktualisieren()
    else:
        _status_schreiben()
    if s["zustand"] in ("laeuft_bald_ab", "abgelaufen"):
        _melden("Bankfreigabe erneuern",
                f"Die Bank-Freigabe für das Finanz-Dashboard läuft am {s['gueltig_bis']} ab "
                f"({s['tage_rest']} Tage). Im Dashboard unter „Bank“ neu freigeben.", "finanzen_bank_ablauf")


@service
def finanzen_bank_freigabe_starten():
    """yaml
name: Bankfreigabe starten
description: Erzeugt den Link für die Freigabe bei der Bank (öffnet sich als Benachrichtigung).
"""
    ergebnis = _bank("auth_starten")
    _melden("Bank-Freigabe",
            f"[Hier bei der Bank freigeben]({ergebnis['url']})\n\nDanach landest du auf enablebanking.com. "
            "Kopiere die komplette Adresse aus der Adresszeile in das Feld „Rückgabe-Adresse“ "
            "im Dashboard (Ansicht Bank) und tippe auf „Freigabe abschließen“.", "finanzen_bank_freigabe")


@service
def finanzen_bank_freigabe_abschliessen(adresse=None):
    """yaml
name: Bankfreigabe abschließen
description: Tauscht die Rückgabe-Adresse gegen eine Bank-Sitzung und startet den ersten Abruf.
fields:
  adresse: {description: "Komplette Adresse nach der Weiterleitung (Standard: Feld im Dashboard)", selector: {text: {}}}
"""
    eingabe = adresse or state.get(RUECKGABE)
    if eingabe in (None, "", "unknown", "unavailable"):
        raise HomeAssistantError("Bank: Bitte zuerst die Rückgabe-Adresse einfügen")
    ergebnis = _bank("sitzung_einloesen", eingabe)
    input_text.set_value(entity_id=RUECKGABE, value="")
    persistent_notification.dismiss(notification_id="finanzen_bank_freigabe")
    log.info(f"Finanzen-Bank: Sitzung eingerichtet für {ergebnis['konten']}")
    _bank("abrufen")
    _status_schreiben()
    _aktualisieren()


@service
def finanzen_bank_abrufen():
    """yaml
name: Bank abrufen
description: Holt Salden und neue Umsätze der verbundenen Bankkonten.
"""
    try:
        _bank("abrufen")
    finally:
        _status_schreiben()
        _aktualisieren()


@service
def finanzen_bank_gegenkonten_nachtragen(tage=90):
    """yaml
name: Gegenkonten nachtragen
description: Holt die Gegen-IBAN der letzten Tage (höchstens 90) für bereits gespeicherte Bankumsätze nach und paart Überweisungen zwischen den eigenen Konten.
fields:
  tage: {description: "Zeitraum in Tagen (höchstens 90)", selector: {number: {min: 1, max: 90, mode: box}}}
"""
    r = _bank("nachtragen", int(tage))
    log.info(f"Finanzen-Bank: Gegenkonten nachgetragen {r}")
    _aktualisieren()
