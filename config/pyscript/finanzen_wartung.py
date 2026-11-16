"""Finanzen: Wartungsdienste (Reihenfolge der Kategorien)."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_wartung.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_wartung", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


wt = task.executor(_lade, PFAD)


@service
def finanzen_kategorie_nach(kategorie=None, nach=None):
    """yaml
name: Kategorie in der Reihenfolge verschieben
description: Setzt eine Kategorie (ID) in der E&A-Tabelle direkt hinter eine andere (ID).
fields:
  kategorie: {description: "ID der zu verschiebenden Kategorie", selector: {text: {}}}
  nach: {description: "ID der Kategorie, hinter der sie stehen soll", selector: {text: {}}}
"""
    try:
        r = task.executor(wt.ausfuehren, DB, "kategorie_nach", kategorie, nach)
    except Exception as err:
        log.error(f"Finanzen-Wartung: {err!r}")
        raise HomeAssistantError(f"Wartung: {err}")
    log.info(f"Finanzen-Wartung: Reihenfolge {r}")
    service.call("pyscript", "finanzen_aktualisieren")
