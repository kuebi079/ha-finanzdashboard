"""Finanzen: Bargeld/Firmenkarte (Kassensturz), manuelle Kategorie-Änderung, Migration, Standardregeln."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
VIRTUELL_PFAD = "/config/finanzen/finanzen_virtuell.py"
MIGRATION_PFAD = "/config/finanzen/finanzen_migration.py"
F_KONTO = "input_select.finanzen_buchung_konto"
F_KATEGORIE = "input_select.finanzen_buchung_kategorie"
S_SALDO = "input_number.finanzen_saldo_betrag"
K_ID = "input_number.finanzen_kategorie_buchung_id"
K_MERKEN = "input_boolean.finanzen_regel_merken"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_virtuell", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


virtuell = task.executor(_lade, VIRTUELL_PFAD)
migration = task.executor(_lade, MIGRATION_PFAD)


def _v(name, *args, **kwargs):
    try:
        return task.executor(virtuell.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "VirtuellFehler":
            raise HomeAssistantError(f"Finanzen: {err}")
        log.error(f"Finanzen-Virtuell: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Finanzen: interner Fehler bei {name} ({err})")


def _alles():
    o = _v("offen", 30)
    state.set("sensor.finanzen_zu_pruefen", o["n"], new_attributes={
        "friendly_name": "Umsätze zu prüfen", "icon": "mdi:tray-full", "umsaetze": o["liste"]})
    service.call("pyscript", "finanzen_aktualisieren")


@service
def finanzen_migration_ausfuehren():
    """yaml
name: Datenbank migrieren
description: Legt Bargeld, Firmenkarte, die Kategorie Umbuchung usw. an (einmalig, mit Sicherung).
"""
    try:
        ergebnis = task.executor(migration.ausfuehren, DB, "migrieren")
    except Exception as err:
        log.error(f"Finanzen-Migration fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Finanzen: Migration fehlgeschlagen ({err})")
    log.info(f"Finanzen: Migration {ergebnis}")
    _alles()


@service
def finanzen_standardregeln_anlegen():
    """yaml
name: Standardregeln anlegen
description: Legt die erste Runde Zuordnungsregeln an und wendet sie an.
"""
    ergebnis = _v("standard_regeln")
    log.info(f"Finanzen: Standardregeln {ergebnis}")
    _alles()


@service
def finanzen_formular_kassensturz():
    """yaml
name: Kassensturz
description: Gezählten Bestand von Bargeld bzw. Firmenkarte eintragen (Konto und Betrag aus der Maske).
"""
    ergebnis = _v("kassensturz", state.get(F_KONTO), state.get(S_SALDO))
    log.info(f"Finanzen: Kassensturz {ergebnis}")
    _alles()


@service
def finanzen_formular_kategorie():
    """yaml
name: Kategorie ändern
description: Setzt die Kategorie einer Buchung (ID und Kategorie aus der Maske).
"""
    kat = state.get(F_KATEGORIE)
    ergebnis = _v("kategorie_setzen", int(float(state.get(K_ID))), kat, state.get(K_MERKEN) == "on")
    log.info(f"Finanzen: Kategorie gesetzt {ergebnis}")
    _alles()
