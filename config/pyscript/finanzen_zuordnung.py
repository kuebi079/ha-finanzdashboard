"""Finanzen: Zuordnung der durchlaufenden Umbuchungen zu Plankategorien (Dienste und Automatik)."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_zuordnung.py"
NEU_NAME = "input_text.finanzen_neue_kategorie"
NEU_GRUPPE = "input_select.finanzen_neue_kategorie_gruppe"
KAT_AUSWAHL = "input_select.finanzen_buchung_kategorie"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_zuordnung", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


zu = task.executor(_lade, PFAD)


def _z(name, *args, **kwargs):
    try:
        return task.executor(zu.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "ZuordnungFehler":
            raise HomeAssistantError(f"Zuordnung: {err}")
        log.error(f"Finanzen-Zuordnung: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Zuordnung: interner Fehler bei {name} ({err})")


@service
def finanzen_zuordnung_einrichten():
    """yaml
name: Umbuchungs-Zuordnung einrichten
description: Legt Kategorie und Standardregeln an und wendet sie auf die Girokonto-Umsätze an.
"""
    e = _z("einrichten")
    a = _z("anwenden")
    log.info(f"Finanzen-Zuordnung: {e} {a}")
    if a["geaendert"]:
        service.call("pyscript", "finanzen_aktualisieren")


@service
def finanzen_zuordnung_anwenden():
    """yaml
name: Umbuchungs-Zuordnung anwenden
description: Wendet die Zuordnungsregeln auf die Girokonto-Umsätze an.
"""
    a = _z("anwenden")
    log.info(f"Finanzen-Zuordnung: {a}")
    if a["geaendert"]:
        service.call("pyscript", "finanzen_aktualisieren")


@service
def finanzen_zuordnung_regel(muster=None, vorzeichen=-1, betrag=None, kategorie=None, ziel=""):
    """yaml
name: Zuordnungsregel hinzufügen
description: Ergänzt eine Zuordnungsregel für das Girokonto (Muster in der Gegenpartei, optional Betrag).
fields:
  muster: {description: "Teil des Namens der Gegenpartei", selector: {text: {}}}
  vorzeichen: {description: "-1 für Ausgang, 1 für Eingang", selector: {number: {min: -1, max: 1}}}
  betrag: {description: "Betrag (optional)", selector: {number: {min: 0, max: 100000, step: 0.01, mode: box}}}
  kategorie: {description: "Kategoriename", selector: {text: {}}}
  ziel: {description: "Zielkonto als Text (optional)", selector: {text: {}}}
"""
    a = _z("regel_hinzufuegen", muster, vorzeichen, betrag, kategorie, ziel)
    if a["geaendert"]:
        service.call("pyscript", "finanzen_aktualisieren")


@service
def finanzen_kategorie_anlegen(name=None, gruppe=None):
    """yaml
name: Eigene Kategorie anlegen
description: Legt eine neue Kategorie an (Name und Gruppe aus der Maske) und wählt sie in der Kategorieliste aus.
fields:
  name: {description: "Name der neuen Kategorie", selector: {text: {}}}
  gruppe: {description: "Gruppe der Kategorie", selector: {text: {}}}
"""
    name = name or state.get(NEU_NAME)
    gruppe = gruppe or state.get(NEU_GRUPPE)
    e = _z("kategorie_anlegen", name, gruppe)
    log.info(f"Finanzen-Zuordnung: Kategorie angelegt {e}")
    service.call("pyscript", "finanzen_aktualisieren")
    input_select.select_option(entity_id=KAT_AUSWAHL, option=e["name"])
    input_text.set_value(entity_id=NEU_NAME, value="")


@state_trigger("sensor.finanzen_gesamt.berechnet")
def finanzen_zuordnung_automatisch(**kwargs):
    """Nach jeder Neuberechnung (z. B. nach dem Bankabruf) neue Umbuchungen zuordnen."""
    try:
        a = _z("anwenden")
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Zuordnung: {err}")
        return
    if a["geaendert"]:
        log.info(f"Finanzen-Zuordnung: {a['geaendert']} Umsätze zugeordnet")
        service.call("pyscript", "finanzen_aktualisieren")
