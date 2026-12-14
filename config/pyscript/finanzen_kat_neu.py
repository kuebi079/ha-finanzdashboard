"""Finanzen: sichtbare Kategorien einrichten (Unterkategorien -> Hauptkategorie), Dienst pyscript.finanzen_kat_einrichten."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_kat_neu.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_kat_neu", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def _nur(wert):
    return not (wert is False or str(wert).lower() == "false")


@service(supports_response="only")
def finanzen_kat_einrichten(nur_pruefen=True):
    """yaml
name: Kategorien neu ordnen (einrichten)
description: Legt Spalten und sichtbare Unterkategorien an (Liste UNTERKATEGORIEN in finanzen_kat_neu.py). Standard nur prüfen; nur_pruefen=false führt die Änderung aus.
fields:
  nur_pruefen: {description: "true = nur anzeigen, was geändert würde", selector: {boolean: {}}}
"""
    kn = task.executor(_lade, PFAD)
    nur = _nur(nur_pruefen)
    try:
        r = task.executor(kn.ausfuehren, DB, "einrichten", nur)
    except Exception as err:
        log.error(f"Finanzen-Kategorien: einrichten fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Kategorien: Fehler ({err})")
    if not nur:
        service.call("pyscript", "finanzen_aktualisieren")
    return {"nur_pruefen": nur, "bericht": r}


@service(supports_response="only")
def finanzen_kat_lesen(ids=None):
    """yaml
name: Kategorien neu ordnen - Buchungen lesen
description: Zeigt Haupt- und Anzeige-Kategorie einiger Buchungen (nur lesen).
fields:
  ids: {description: "Buchungs-IDs", selector: {object: {}}}
"""
    kn = task.executor(_lade, PFAD)
    return task.executor(kn.ausfuehren, DB, "lesen", list(ids or []))


@service(supports_response="only")
def finanzen_kat_haendlerregeln(nur_pruefen=True):
    """yaml
name: Kategorien neu ordnen - Händlerregeln
description: Prüft (Standard) oder legt die Händlerregeln aus HAENDLER_REGELN an und entfernt pauschale Zahlungsdienst-Zuordnungen.
fields:
  nur_pruefen: {description: "true = nur anzeigen", selector: {boolean: {}}}
"""
    kn = task.executor(_lade, PFAD)
    nur = _nur(nur_pruefen)
    r = task.executor(kn.ausfuehren, DB, "haendlerregeln", nur)
    if not nur:
        service.call("pyscript", "finanzen_aktualisieren")
    return {"nur_pruefen": nur, "bericht": r}


@service(supports_response="only")
def finanzen_kat_auswahl_kuerzen(nur_pruefen=True):
    """yaml
name: Kategorien neu ordnen - Auswahlliste kürzen
description: Setzt die Kernauswahl (Kategorien aus HINTEN stehen unter „Weitere anzeigen …“). Standard nur prüfen.
fields:
  nur_pruefen: {description: "true = nur anzeigen", selector: {boolean: {}}}
"""
    kn = task.executor(_lade, PFAD)
    nur = _nur(nur_pruefen)
    r = task.executor(kn.ausfuehren, DB, "auswahl_setzen", nur)
    if not nur:
        service.call("pyscript", "finanzen_aktualisieren")
    return {"nur_pruefen": nur, "bericht": r}
