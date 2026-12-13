"""Finanzen: „Aufteilen“ bei Vormerkungen – Dienste für Dashboard (Dialog der Umsatzliste) und App.

Ablage: /config/pyscript/finanzen_geplant_teile.py   ·   Logik: /config/finanzen/finanzen_geplant_teile.py
Dashboard: pyscript.finanzen_geplant_teil / finanzen_geplant_teil_aufheben  (Antwort {ok, ...} oder {ok: false, fehler})
App:       pyscript.finanzen_app_geplant_teil / finanzen_app_geplant_teil_aufheben (prüfen zusätzlich Text und Betrag der Vormerkung)
"""
DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_geplant_teile.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_geplant_teile", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _json(wert):
    import json
    return json.loads(json.dumps(wert, ensure_ascii=False, default=str))


@pyscript_compile
def _pruefen(db, id, text, betrag):
    """App: stimmt die Vormerkung noch mit dem überein, was die App angezeigt hat? Fehlertext oder None."""
    import sqlite3
    con = sqlite3.connect(db, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        r = con.execute("SELECT text, betrag FROM geplant WHERE id=?", (int(float(id)),)).fetchone()
    except (TypeError, ValueError):
        return "Ungültige Nummer"
    finally:
        con.close()
    if not r:
        return "Die Vormerkung existiert nicht mehr (schon vom Bankumsatz erledigt oder gelöscht)"
    if text is None or betrag is None:
        return "Die App ist veraltet – bitte die App neu laden und nochmal versuchen"
    try:
        gleich = abs(float(betrag) - float(r["betrag"])) < 0.005
    except (TypeError, ValueError):
        gleich = False
    if " ".join(str(text).split()) != " ".join(str(r["text"] or "").split()) or not gleich:
        return "Der Eintrag hat sich inzwischen geändert – bitte die Liste neu laden"
    return None


at = task.executor(_lade, PFAD)


def _a(name, *args):
    try:
        return _json(task.executor(at.ausfuehren, DB, name, *args))
    except Exception as err:
        if type(err).__name__ == "TeileFehler":
            return {"ok": False, "fehler": str(err)}
        log.error(f"Finanzen-Vormerkung-Aufteilen: {name} fehlgeschlagen: {err!r}")
        return {"ok": False, "fehler": f"Interner Fehler ({err})"}


def _neu_berechnen():
    """Tagesvorschau und Tabelle „Geplant“ (eine Bargeld-Vormerkung kann entfallen sein), dann E&A und Umsatzliste."""
    try:
        service.call("pyscript", "finanzen_tage_aktualisieren", blocking=True)
        service.call("pyscript", "finanzen_aktualisieren", blocking=True)
        return None
    except Exception as err:
        log.warning(f"Finanzen-Vormerkung-Aufteilen: Neuberechnung fehlgeschlagen: {err!r}")
        return "Gespeichert, aber die Anzeige wurde noch nicht neu berechnet."


def _fertig(r):
    antwort = dict(r)
    antwort["ok"] = True
    h = _neu_berechnen()
    if h:
        antwort["hinweis"] = h
    return antwort


def _abtrennen(id, betrag, kategorie):
    r = _a("abtrennen", id, betrag, kategorie)
    return r if r.get("ok") is False else _fertig(r)


def _aufheben(id):
    r = _a("aufheben", id)
    return r if r.get("ok") is False else _fertig(r)


@service(supports_response="optional")
def finanzen_geplant_teil(id=None, betrag=None, kategorie=None):
    """yaml
name: Vormerkung aufteilen – Teil abtrennen
description: Trennt von einer Vormerkung einen Teil mit eigener Kategorie ab (z. B. 50 € Bargeld an der Kasse). Die Vormerkung bleibt ganz stehen; ein Bargeld-Teil entfernt die doppelte Vormerkung „Bargeldauszahlung“. Der Bankumsatz wird später genauso aufgeteilt.
fields:
  id: {required: true, description: "Nummer der Vormerkung", selector: {number: {min: 1, max: 999999, mode: box}}}
  betrag: {required: true, description: "Betrag des Teils (positiv)", selector: {text: {}}}
  kategorie: {required: true, description: "Kategorie (ID oder Name) des Teils", selector: {text: {}}}
"""
    return _abtrennen(id, betrag, kategorie)


@service(supports_response="optional")
def finanzen_geplant_teil_aufheben(id=None):
    """yaml
name: Vormerkung aufteilen – Aufteilung aufheben
description: Entfernt alle Teile der Vormerkung (eine entfernte Vormerkung „Bargeldauszahlung“ kommt nicht zurück).
fields:
  id: {required: true, description: "Nummer der Vormerkung", selector: {number: {min: 1, max: 999999, mode: box}}}
"""
    return _aufheben(id)


@service(supports_response="only")
def finanzen_app_geplant_teil(id=None, betrag=None, kategorie=None, text=None, vormerkung_betrag=None):
    """yaml
name: Finanzen-App - Teil einer Vormerkung abtrennen
description: Wie finanzen_geplant_teil, mit Schutz gegen neu vergebene Nummern.
fields:
  id: {required: true, description: "Nummer der Vormerkung", selector: {number: {min: 1, max: 999999, mode: box}}}
  betrag: {required: true, description: "Betrag des Teils (positiv)", selector: {text: {}}}
  kategorie: {required: true, description: "Kategorie (ID oder Name) des Teils", selector: {text: {}}}
  text: {required: true, description: "Text der Vormerkung, wie die App ihn zeigt", selector: {text: {}}}
  vormerkung_betrag: {required: true, description: "Betrag der Vormerkung mit Vorzeichen, wie die App ihn zeigt", selector: {text: {}}}
"""
    f = task.executor(_pruefen, DB, id, text, vormerkung_betrag)
    if f:
        return {"ok": False, "fehler": f}
    return _abtrennen(id, betrag, kategorie)


@service(supports_response="only")
def finanzen_app_geplant_teil_aufheben(id=None, text=None, vormerkung_betrag=None):
    """yaml
name: Finanzen-App - Aufteilung einer Vormerkung aufheben
description: Wie finanzen_geplant_teil_aufheben, mit Schutz gegen neu vergebene Nummern.
fields:
  id: {required: true, description: "Nummer der Vormerkung", selector: {number: {min: 1, max: 999999, mode: box}}}
  text: {required: true, description: "Text der Vormerkung, wie die App ihn zeigt", selector: {text: {}}}
  vormerkung_betrag: {required: true, description: "Betrag der Vormerkung mit Vorzeichen, wie die App ihn zeigt", selector: {text: {}}}
"""
    f = task.executor(_pruefen, DB, id, text, vormerkung_betrag)
    if f:
        return {"ok": False, "fehler": f}
    return _aufheben(id)
