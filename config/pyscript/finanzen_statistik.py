"""Finanzen: Statistik über Gegenparteien (Dienste mit Rückgabewert für die Karte finanzen-statistik-card).

Ablage:  /config/pyscript/finanzen_statistik.py   ·   Logik: /config/finanzen/finanzen_statistik.py

Dienste (alle supports_response="only", Antwort {"ok": true, ...} oder {"ok": false, "fehler": "Klartext"}):
finanzen_stat_konten, finanzen_stat_gegenparteien, finanzen_stat_haendler, finanzen_stat_trefferliste, finanzen_stat_berechnen, finanzen_stat_speichern,
finanzen_stat_liste, finanzen_stat_laden, finanzen_stat_umbenennen, finanzen_stat_loeschen.
Es gibt keine Sensoren und keine Attribute: nichts landet im Zustandsspeicher oder im Recorder.

Das Modul wird bei jedem Aufruf neu geladen (die Datei ist klein), damit Änderungen ohne Neustart wirken.
Fehler kommen bewusst als Antwort und nicht als Ausnahme (pyscript macht daraus sonst nur ein HTTP 500).
"""
DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_statistik.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_statistik_modul", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _json(wert):
    import json
    return json.loads(json.dumps(wert, ensure_ascii=False, default=str))


def _s(name, *args, **kwargs):
    """Funktion des Statistik-Moduls aufrufen; ValueError (fachlicher Fehler) wird als Antwort gemeldet."""
    try:
        modul = task.executor(_lade, PFAD)
        ergebnis = task.executor(modul.ausfuehren, DB, name, *args, **kwargs)
        return _json(ergebnis)
    except Exception as err:
        if type(err).__name__ == "ValueError":
            return {"ok": False, "fehler": str(err)}
        log.error(f"Finanzen-Statistik: {name} fehlgeschlagen: {err!r}")
        return {"ok": False, "fehler": f"Interner Fehler ({err})"}


def _ok(daten):
    if isinstance(daten, dict) and daten.get("ok") is False:
        return daten
    antwort = dict(daten) if isinstance(daten, dict) else {"daten": daten}
    antwort.setdefault("ok", True)
    return antwort


@service(supports_response="only")
def finanzen_stat_konten():
    """yaml
name: Statistik - Konten
description: Wählbare Konten (ohne Kartenkonten); standard=true ist vorbelegt (Girokonto).
"""
    return _ok({"konten": _s("konten_liste")})


@service(supports_response="only")
def finanzen_stat_gegenparteien(suche="", limit=50, konten=None):
    """yaml
name: Statistik - Gegenparteien suchen
description: Gegenpartei-Einträge der gewählten Konten (ohne Umbuchungen) mit Anzahl Buchungen; optional gefiltert.
fields:
  suche: {description: "Teilstring, Groß-/Kleinschreibung und Umlaute egal", selector: {text: {}}}
  limit: {description: "Höchstzahl Einträge", selector: {number: {min: 1, max: 500, mode: box}}}
  konten: {description: "Konto-IDs; leer = Standardkonto", selector: {object: {}}}
"""
    return _ok({"gegenparteien": _s("gegenparteien", str(suche or ""), int(limit or 50), list(konten or []))})


@service(supports_response="only")
def finanzen_stat_haendler(monate=12, limit=300, konten=None):
    """yaml
name: Statistik - Bekannte Händler
description: Gegenparteien echter Ausgaben der letzten Monate (Standard 12, Girokonto), häufigste zuerst; für die Vorschlagsliste im Feld Händler / Notiz der Erfassen-Maske.
fields:
  monate: {description: "Zeitraum in Monaten (1-36)", selector: {number: {min: 1, max: 36, mode: box}}}
  limit: {description: "Höchstzahl Einträge", selector: {number: {min: 1, max: 1000, mode: box}}}
  konten: {description: "Konto-IDs; leer = Standardkonto", selector: {object: {}}}
"""
    return _ok({"haendler": _s("haendler", int(monate or 12), int(limit or 300), list(konten or []))})


@service(supports_response="only")
def finanzen_stat_trefferliste(regel=None):
    """yaml
name: Statistik - Trefferliste
description: Treffer einer Auswahlregel je Gegenpartei (Anzahl, Summe).
fields:
  regel: {description: "gegenparteien, stichwoerter, ausschluesse, verwendungszweck, konten", selector: {object: {}}}
"""
    return _ok({"treffer": _s("trefferliste", dict(regel or {}))})


@service(supports_response="only")
def finanzen_stat_berechnen(regel=None, von=None, bis=None):
    """yaml
name: Statistik - Berechnen
description: Summe und Durchschnitte (Woche, Monat, Quartal, Jahr) der Auswahl plus laufendes Jahr und 12 Monate rollierend.
fields:
  regel: {description: "gegenparteien, stichwoerter, ausschluesse, verwendungszweck, konten", selector: {object: {}}}
  von: {description: "JJJJ-MM-TT, leer = erste Buchung der Auswahl", selector: {text: {}}}
  bis: {description: "JJJJ-MM-TT, leer = heute", selector: {text: {}}}
"""
    return _ok(_s("berechne", dict(regel or {}), von or None, bis or None))


@service(supports_response="only")
def finanzen_stat_umsaetze(regel=None, von=None, bis=None, limit=300):
    """yaml
name: Statistik - Einzelumsätze
description: Einzelumsätze der Auswahl im Zeitraum (neueste zuerst, Vorzeichen wie die Ergebnisanzeige), höchstens limit Zeilen.
fields:
  regel: {description: "gegenparteien, stichwoerter, ausschluesse, verwendungszweck, konten", selector: {object: {}}}
  von: {description: "JJJJ-MM-TT, leer = erste Buchung der Auswahl", selector: {text: {}}}
  bis: {description: "JJJJ-MM-TT, leer = heute", selector: {text: {}}}
  limit: {description: "höchstens so viele Zeilen (Standard 300)", selector: {number: {min: 1, max: 1000}}}
"""
    try:
        grenze = max(1, min(1000, int(limit)))
    except (TypeError, ValueError):
        grenze = 300
    return _ok(_s("umsaetze", dict(regel or {}), von or None, bis or None, limit=grenze))


@service(supports_response="only")
def finanzen_stat_speichern(name=None, regel=None, von=None, bis=None, ueberschreiben=False):
    """yaml
name: Statistik - Speichern
description: Speichert die Auswahlregel unter einem Namen. Vorhandener Name ohne ueberschreiben=true wird nicht geändert (existiert=true).
fields:
  name: {required: true, description: "Name der Statistik", selector: {text: {}}}
  regel: {required: true, description: "gegenparteien, stichwoerter, ausschluesse, verwendungszweck, konten", selector: {object: {}}}
  von: {description: "optional JJJJ-MM-TT", selector: {text: {}}}
  bis: {description: "optional JJJJ-MM-TT", selector: {text: {}}}
  ueberschreiben: {description: "vorhandene Statistik ersetzen", selector: {boolean: {}}}
"""
    r = _s("stat_speichern", str(name or ""), dict(regel or {}), von or None, bis or None,
           ueberschreiben in (True, "true", "True", 1))
    return r if r.get("ok") is False and "fehler" in r else {"ok": True, "gespeichert": r["ok"], "existiert": r["existiert"]}


@service(supports_response="only")
def finanzen_stat_liste():
    """yaml
name: Statistik - Liste
description: Namen aller gespeicherten Statistiken.
"""
    return _ok({"namen": _s("stat_liste")})


@service(supports_response="only")
def finanzen_stat_laden(name=None):
    """yaml
name: Statistik - Laden
description: Auswahlregel und Zeitraum einer gespeicherten Statistik.
fields:
  name: {required: true, description: "Name der Statistik", selector: {text: {}}}
"""
    r = _s("stat_laden", str(name or ""))
    if r is None:
        return {"ok": False, "fehler": f"Statistik '{name}' existiert nicht"}
    return _ok({"statistik": r})


@service(supports_response="only")
def finanzen_stat_umbenennen(alt=None, neu=None):
    """yaml
name: Statistik - Umbenennen
description: Benennt eine gespeicherte Statistik um (existiert=true, wenn der neue Name schon vergeben ist).
fields:
  alt: {required: true, description: "bisheriger Name", selector: {text: {}}}
  neu: {required: true, description: "neuer Name", selector: {text: {}}}
"""
    r = _s("stat_umbenennen", str(alt or ""), str(neu or ""))
    return r if "fehler" in r else {"ok": True, "umbenannt": r["ok"], "existiert": r["existiert"]}


@service(supports_response="only")
def finanzen_stat_loeschen(name=None):
    """yaml
name: Statistik - Löschen
description: Löscht eine gespeicherte Statistik.
fields:
  name: {required: true, description: "Name der Statistik", selector: {text: {}}}
"""
    r = _s("stat_loeschen", str(name or ""))
    return {"ok": True, "geloescht": bool(r)} if not isinstance(r, dict) else r
