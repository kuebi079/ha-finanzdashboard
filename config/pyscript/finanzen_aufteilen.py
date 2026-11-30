"""Finanzen: Bankumsätze aufteilen – Dienste für Dashboard (Notiz-Dialog der Umsatzliste) und App.

Ablage: /config/pyscript/finanzen_aufteilen.py   ·   Logik: /config/finanzen/finanzen_aufteilen.py
Alle Dienste antworten {"ok": true, ...} oder {"ok": false, "fehler": "Klartext"} (supports_response optional).
"""
DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_aufteilen.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_aufteilen", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _json(wert):
    import json
    return json.loads(json.dumps(wert, ensure_ascii=False, default=str))


at = task.executor(_lade, PFAD)


@time_trigger("startup")
def finanzen_aufteilen_start():
    """Spalten und Sperr-Trigger anlegen (idempotent)."""
    try:
        task.executor(at.ausfuehren, DB, "_schema")
    except Exception as err:
        log.error(f"Finanzen-Aufteilen: Schema fehlgeschlagen: {err!r}")


def _a(name, *args):
    try:
        return _json(task.executor(at.ausfuehren, DB, name, *args))
    except Exception as err:
        if type(err).__name__ in ("AufteilenFehler", "IntegrityError"):
            return {"ok": False, "fehler": str(err)}
        log.error(f"Finanzen-Aufteilen: {name} fehlgeschlagen: {err!r}")
        return {"ok": False, "fehler": f"Interner Fehler ({err})"}


def _neu_berechnen():
    """Tagesvorschau (eine Bargeld-Vormerkung kann entfernt worden sein), dann E&A und Umsatzliste."""
    try:
        service.call("pyscript", "finanzen_tage_aktualisieren", blocking=True)
        service.call("pyscript", "finanzen_aktualisieren", blocking=True)
        return None
    except Exception as err:
        log.warning(f"Finanzen-Aufteilen: Neuberechnung fehlgeschlagen: {err!r}")
        return "Gespeichert, aber die Anzeige wurde noch nicht neu berechnet."


def _fertig(r):
    antwort = dict(r)
    antwort["ok"] = True
    h = _neu_berechnen()
    if h:
        antwort["hinweis"] = h
    return antwort


@service(supports_response="optional")
def finanzen_aufteilen_teil(buchung_id=None, betrag=None, kategorie=None):
    """yaml
name: Umsatz aufteilen – Teil abtrennen
description: Trennt von einem Bankumsatz einen Teil mit eigener Kategorie ab; der Rest bleibt in der bisherigen Kategorie. Der Bankumsatz selbst bleibt unverändert.
fields:
  buchung_id: {required: true, description: "ID des Bankumsatzes", selector: {number: {min: 1, max: 10000000, mode: box}}}
  betrag: {required: true, description: "Betrag des Teils (positiv)", selector: {text: {}}}
  kategorie: {required: true, description: "Kategorie (ID oder Name) des Teils", selector: {text: {}}}
"""
    r = _a("abtrennen", buchung_id, betrag, kategorie)
    if r.get("ok") is False:
        return r
    return _fertig(r)


@service(supports_response="optional")
def finanzen_aufteilen_aufheben(buchung_id=None):
    """yaml
name: Umsatz aufteilen – Aufteilung aufheben
description: Entfernt alle Teile; der Bankumsatz zählt wieder ganz in seiner Kategorie.
fields:
  buchung_id: {required: true, description: "ID des Bankumsatzes", selector: {number: {min: 1, max: 10000000, mode: box}}}
"""
    r = _a("aufheben", buchung_id)
    if r.get("ok") is False:
        return r
    return _fertig(r)


@service(supports_response="only")
def finanzen_aufteilen_teile(buchung_id=None):
    """yaml
name: Umsatz aufteilen – Teile lesen
description: Teile eines aufgeteilten Bankumsatzes (leer = nicht aufgeteilt).
fields:
  buchung_id: {required: true, description: "ID des Bankumsatzes", selector: {number: {min: 1, max: 10000000, mode: box}}}
"""
    r = _a("teile", buchung_id)
    if isinstance(r, dict) and r.get("ok") is False:
        return r
    return {"ok": True, "teile": r}
