"""Finanzen: neue Plan-Kategorie an bestimmter Stelle einfügen (Dienst finanzen_kategorie_zwischen)."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_kategorie_neu.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_kategorie_neu", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kn = task.executor(_lade, PFAD)


@service
def finanzen_kategorie_zwischen(name=None, gruppe="rueckstellung", nach=None, betrag=0, ab_jahr=2026, ab_monat=11, bis_jahr=2027):
    """yaml
name: Kategorie an Stelle einfügen
description: Legt eine Kategorie hinter einer bestehenden an und plant einen Monatsbetrag.
fields:
  name: {description: Name der Kategorie, selector: {text: {}}}
  gruppe: {description: Gruppe (z. B. rueckstellung), selector: {text: {}}}
  nach: {description: id der Kategorie, hinter der eingefügt wird, selector: {text: {}}}
  betrag: {description: Monatsbetrag, selector: {number: {min: 0, max: 100000, step: 0.01, mode: box}}}
  ab_jahr: {description: Startjahr, selector: {number: {min: 2026, max: 2040, mode: box}}}
  ab_monat: {description: Startmonat, selector: {number: {min: 1, max: 12, mode: box}}}
  bis_jahr: {description: Letztes Jahr, selector: {number: {min: 2026, max: 2040, mode: box}}}
"""
    try:
        e = task.executor(kn.ausfuehren, DB, "zwischen_anlegen", name, gruppe, nach, float(betrag),
                          int(ab_jahr), int(ab_monat), int(bis_jahr))
    except Exception as err:
        if type(err).__name__ == "KategorieFehler":
            raise HomeAssistantError(f"Kategorie: {err}")
        log.error(f"Finanzen-Kategorie: fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Kategorie: interner Fehler ({err})")
    log.info(f"Finanzen-Kategorie angelegt: {e}")
    service.call("pyscript", "finanzen_aktualisieren")
