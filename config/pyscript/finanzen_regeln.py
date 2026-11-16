"""Finanzen: Regeln für den Bankimport (Vorschläge, Anlegen, Anwenden)."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
REGELN_PFAD = "/config/finanzen/finanzen_regeln.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_regeln", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


regeln = task.executor(_lade, REGELN_PFAD)


def _r(name, *args, **kwargs):
    try:
        return task.executor(regeln.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "RegelFehler":
            raise HomeAssistantError(f"Regeln: {err}")
        log.error(f"Finanzen-Regeln: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Regeln: interner Fehler ({err})")


def _liste_aktualisieren():
    o = _r("offen", 30)
    state.set("sensor.finanzen_zu_pruefen", o["n"], new_attributes={
        "friendly_name": "Umsätze zu prüfen", "icon": "mdi:tray-full", "umsaetze": o["liste"]})


@service(supports_response="only")
def finanzen_regeln_vorschlaege(anzahl=40):
    """yaml
name: Regelvorschläge
description: Unkategorisierte Bankumsätze nach Gegenpartei gruppiert.
fields:
  anzahl: {selector: {number: {min: 5, max: 200}}}
"""
    return {"uebersicht": _r("uebersicht"), "gruppen": _r("vorschlaege", int(anzahl))}


@service
def finanzen_regel_anlegen(muster, kategorie, feld="beide", konto=None):
    """yaml
name: Regel anlegen
description: Legt eine Zuordnungsregel an und wendet sie auf offene Umsätze an.
fields:
  muster: {required: true, selector: {text: {}}}
  kategorie: {required: true, selector: {text: {}}}
  feld: {selector: {select: {options: [beide, gegenpartei, verwendungszweck]}}}
  konto: {selector: {text: {}}}
"""
    _r("regel_anlegen", muster, kategorie, feld, konto)
    _liste_aktualisieren()


@service
def finanzen_regeln_anwenden():
    """yaml
name: Regeln anwenden
description: Wendet alle Regeln auf noch unkategorisierte Bankumsätze an.
"""
    _r("regeln_anwenden")
    _liste_aktualisieren()
