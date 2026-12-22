"""Finanzen: einzelne Termine der Vorschau korrigieren (Dienste zu finanzen/finanzen_termin.py).

Ablage in HA: /config/pyscript/finanzen_termin.py
Antwort: {"ok": true, ...} oder {"ok": false, "fehler": "Klartext"}
"""
DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_termin.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_termin", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


tm = task.executor(_lade, PFAD)


def _t(name, *args):
    try:
        r = task.executor(tm.ausfuehren, DB, name, *args)
    except Exception as err:
        if type(err).__name__ != "TerminFehler":
            log.error(f"Finanzen-Termin: {name} fehlgeschlagen: {err!r}")
        return {"ok": False, "fehler": str(err)}
    r["ok"] = True
    return r


@service(supports_response="optional")
def finanzen_termin_aktion(aktion=None, art=None, id=None, termin=None, betrag=None, bank_id=None):
    """yaml
name: Einzelnen Termin korrigieren
description: Markiert einen Termin der Vorschau als erledigt, ändert seinen Betrag nur diesmal oder lässt ihn aus.
fields:
  aktion: {required: true, description: "erledigt, betrag oder auslassen", selector: {select: {options: [erledigt, betrag, auslassen]}}}
  art: {required: true, description: "geplant oder serie", selector: {select: {options: [geplant, serie]}}}
  id: {required: true, description: "Nummer des Eintrags bzw. der Serie", selector: {number: {min: 1, max: 999999, mode: box}}}
  termin: {required: true, description: "Angezeigtes Datum JJJJ-MM-TT", selector: {text: {}}}
  betrag: {description: "Nur bei aktion betrag; leer = wieder der normale Betrag", selector: {text: {}}}
  bank_id: {description: "Nur bei erledigt - Nummer des Bankumsatzes (optional)", selector: {number: {min: 0, max: 99999999, mode: box}}}
"""
    r = _t("aktion", aktion, art, id, termin, betrag, bank_id)
    if r["ok"]:
        log.info(f"Finanzen-Termin: {r}")
        service.call("pyscript", "finanzen_tage_aktualisieren")
    return r


@service(supports_response="only")
def finanzen_termin_buchungen(art=None, id=None):
    """yaml
name: Buchungen zur Auswahl für „Erledigt“
description: Liefert passende Bankumsätze der letzten 30 Tage.
fields:
  art: {required: true, description: "geplant oder serie", selector: {select: {options: [geplant, serie]}}}
  id: {required: true, description: "Nummer des Eintrags bzw. der Serie", selector: {number: {min: 1, max: 999999, mode: box}}}
"""
    return _t("buchungen_zur_wahl", art, id)
