"""Finanzen: Schnittstelle fuer Handy und spaetere App (Dienste mit Rueckgabewert).

Ablage:  /config/pyscript/finanzen_app.py   ·   Logik: /config/finanzen/finanzen_app.py

Lese-Dienste liefern ihre Daten als Dienst-Antwort (supports_response="only") statt ueber grosse
Sensor-Attribute: finanzen_app_uebersicht, finanzen_app_katalog, finanzen_app_lesen.
Schreib-Dienst: finanzen_app_buchen (idempotent ueber eine Eingabe-ID vom Geraet).

Grosse Listen (CACHE_FELDER) liegen nicht mehr im Sensor, sondern als JSON in /config/finanzen/cache/<quelle>.json;
finanzen_app_lesen ergaenzt sie aus dieser Datei, solange das Attribut im Sensor fehlt.

Antwort-Format (alle Dienste):  {"ok": true, ...Daten}  oder  {"ok": false, "fehler": "Klartext"}
Fehler kommen bewusst als Antwort und nicht als Ausnahme: pyscript macht aus einer Ausnahme in einem
Dienst mit Rueckgabewert nur ein unverstaendliches HTTP 500.

Aufruf per REST:  POST /api/services/pyscript/<dienst>?return_response   (Antwort unter service_response)
Aufruf per WebSocket: call_service mit "return_response": true            (Antwort unter result.response)
"""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
APP_PFAD = "/config/finanzen/finanzen_app.py"
CACHE_DIR = "/config/finanzen/cache"

# Freigegebene Datenquellen fuer finanzen_app_lesen (Name -> Sensor). Weitere Namen: ea_<Jahr>, saldo_<Konto-ID>.
# Quellen, die es in einer Installation nicht gibt, melden sich beim Lesen als "noch nicht berechnet".
QUELLEN = {
    "monat": "sensor.finanzen_monat",
    "prognose": "sensor.finanzen_prognose",
    "prognose_reihen": "sensor.finanzen_prognose_reihen",
    "frei_verfuegbar": "sensor.finanzen_frei_verfuegbar",
    "gesamt": "sensor.finanzen_gesamt",
    "buchungen": "sensor.finanzen_buchungen",
    "tage": "sensor.finanzen_tage",
    "geplant": "sensor.finanzen_geplant",
    "umsaetze": "sensor.finanzen_umsaetze",
    "pruefen": "sensor.finanzen_pruefen",
    "wochen": "sensor.finanzen_wochen",
    "fach": "sensor.finanzen_fach",
    "kredit": "sensor.finanzen_kredit",
    "rahmenkredit": "sensor.finanzen_rahmenkredit",
    "sim": "sensor.finanzen_sim",
    "planspiel": "sensor.finanzen_planspiel",
    "konto_plan": "sensor.finanzen_konto_plan",
    "paypal": "sensor.finanzen_paypal",
    "klarna": "sensor.finanzen_klarna",
    "notizen": "sensor.finanzen_notizen",
    "bank": "sensor.finanzen_bank_status",
    "sicherung": "sensor.finanzen_sicherung",
}
# Quelle -> Attribute, die (auch) aus der Cache-Datei kommen koennen
CACHE_FELDER = {"umsaetze": ["seiten"], "pruefen": ["seiten"], "fach": ["seiten"]}
NICHT_ZEIGEN = ("icon", "device_class", "state_class", "unit_of_measurement")


@pyscript_compile
def _lade(name, pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _json(wert):
    """Nur JSON-faehige Werte zurueckgeben (Dienst-Antworten muessen serialisierbar sein)."""
    import json
    return json.loads(json.dumps(wert, ensure_ascii=False, default=str))


@pyscript_compile
def _cache_lesen(ordner, name):
    """Cache-Datei einer Quelle (JSON) oder None, wenn es sie nicht gibt."""
    import json
    import os
    pfad = f"{ordner}/{name}.json"
    if not os.path.isfile(pfad):
        return None
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


@pyscript_compile
def _pfad_lesen(daten, pfad):
    """Punkt-Pfad in verschachtelten Daten: 'konten.ing_giro.tage' oder 'seiten.2.zeilen'."""
    for teil in str(pfad).split("."):
        if isinstance(daten, list):
            daten = daten[int(teil)]
        elif isinstance(daten, dict):
            daten = daten[teil]
        else:
            raise KeyError(teil)
    return daten


@pyscript_compile
def _zahl(wert):
    try:
        return round(float(wert), 2)
    except (TypeError, ValueError):
        return None


app = task.executor(_lade, "finanzen_app_modul", APP_PFAD)


def _app(name, *args, **kwargs):
    try:
        return task.executor(app.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "FinanzFehler":
            raise HomeAssistantError(f"{err}")
        log.error(f"Finanzen-App: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Interner Fehler bei {name} ({err})")


def _ok(daten):
    daten["ok"] = True
    return _json(daten)


def _fehler(err):
    return {"ok": False, "fehler": str(err)}


def _zustand(entity):
    """Zustand eines Sensors oder None, wenn es ihn in dieser Installation nicht gibt."""
    return state.get(entity) if state.exist(entity) else None


def _attr_von(entity):
    return dict(state.getattr(entity)) if state.exist(entity) else {}


def _sensor_fuer(quelle):
    q = str(quelle or "").strip().lower()
    if q in QUELLEN:
        return QUELLEN[q]
    for vorsatz in ("ea_", "saldo_"):
        rest = q[len(vorsatz):]
        if q.startswith(vorsatz) and rest and rest.replace("_", "").isalnum():
            return f"sensor.finanzen_{q}"
    raise HomeAssistantError(f"Unbekannte Quelle '{quelle}'. Erlaubt: {', '.join(sorted(QUELLEN))}, ea_<Jahr>, saldo_<Konto>")


def _attribute(entity):
    return {k: v for k, v in dict(state.getattr(entity)).items() if k not in NICHT_ZEIGEN}


@service(supports_response="only")
def finanzen_app_uebersicht():
    """yaml
name: App - Uebersicht
description: Kontostaende, frei verfuegbar im Monat, offene Umsaetze, Bankstatus und letzte Sicherung in einer Antwort.
"""
    vorsatz = "sensor.finanzen_saldo_"
    konten = []
    for entity in sorted(state.names("sensor")):
        if not entity.startswith(vorsatz):
            continue
        a = state.getattr(entity)
        konten.append({
            "id": entity[len(vorsatz):], "name": a.get("friendly_name"), "saldo": _zahl(state.get(entity)),
            "stand": a.get("stand"), "quelle": a.get("quelle"), "typ": a.get("typ"),
            "synchronisiert": a.get("synchronisiert"), "prognose_monatsende": a.get("prognose_monatsende"),
        })
    frei = _attr_von("sensor.finanzen_frei_verfuegbar")
    gesamt = _attr_von("sensor.finanzen_gesamt")
    bank = _attr_von("sensor.finanzen_bank_status")
    sicherung = _attr_von("sensor.finanzen_sicherung")
    return _ok({
        "konten": konten,
        "gesamt": {"saldo": _zahl(_zustand("sensor.finanzen_gesamt")), "ohne_saldo": gesamt.get("ohne_saldo"),
                   "berechnet": gesamt.get("berechnet")},
        "frei_verfuegbar": {"rest": _zahl(_zustand("sensor.finanzen_frei_verfuegbar")), "monat": frei.get("monat"),
                            "laut_plan": frei.get("frei_laut_plan"), "variabel_plan": frei.get("variabel_plan"),
                            "variabel_ist": frei.get("variabel_ist"), "einnahmen": frei.get("einnahmen"),
                            "fixkosten": frei.get("fixkosten"), "ohne_kategorie": frei.get("ohne_kategorie")},
        "offen": {"pruefen": _zahl(_zustand("sensor.finanzen_pruefen")),
                  "herkunft": _zahl(_zustand("sensor.finanzen_herkunft_offen"))},
        "bank": {"zustand": bank.get("zustand"), "gueltig_bis": bank.get("gueltig_bis"),
                 "tage_rest": bank.get("tage_rest"), "letzter_abruf": bank.get("letzter_abruf")},
        "sicherung": {"datum": _zustand("sensor.finanzen_sicherung"),
                      "zeit": sicherung.get("zeit"), "ok": sicherung.get("ok")},
    })


@service(supports_response="only")
def finanzen_app_katalog():
    """yaml
name: App - Konten und Kategorien
description: Konten und Kategorien fuer Auswahllisten (ohne IBAN und interne Felder).
"""
    try:
        return _ok(_app("katalog"))
    except HomeAssistantError as err:
        return _fehler(err)


@service(supports_response="only")
def finanzen_app_lesen(quelle=None, pfad=None, schluessel=None):
    """yaml
name: App - Daten lesen
description: Liefert die Daten einer freigegebenen Finanz-Quelle als Antwort. Optional ein Teilbereich (pfad) oder einzelne Schluessel.
fields:
  quelle: {required: true, description: "z. B. monat, tage, wochen, umsaetze, pruefen, fach, kredit, sim, planspiel, ea_2027, saldo_ing_giro", selector: {text: {}}}
  pfad: {description: "Punkt-Pfad in die Daten, z. B. konten.ing_giro.tage oder seiten.2", selector: {text: {}}}
  schluessel: {description: "Nur diese Attribute, kommagetrennt (z. B. seiten,berechnet)", selector: {text: {}}}
"""
    try:
        entity = _sensor_fuer(quelle)
        if not state.exist(entity):
            raise HomeAssistantError(f"Quelle '{quelle}' ist noch nicht berechnet ({entity} fehlt)")
        daten = _attribute(entity)
        q = str(quelle).strip().lower()
        for feld in CACHE_FELDER.get(q, []):
            if feld not in daten:
                aus_cache = task.executor(_cache_lesen, CACHE_DIR, q)
                if aus_cache is None:
                    raise HomeAssistantError(f"Quelle '{quelle}' ist noch nicht berechnet (Cache-Datei fehlt)")
                daten[feld] = aus_cache
        if schluessel:
            gewollt = [s.strip() for s in str(schluessel).split(",") if s.strip()]
            daten = {k: v for k, v in daten.items() if k in gewollt}
        if pfad:
            try:
                daten = _pfad_lesen(daten, pfad)
            except Exception:
                raise HomeAssistantError(f"Pfad '{pfad}' in '{quelle}' nicht gefunden")
        return _ok({"quelle": q, "zustand": state.get(entity), "daten": daten})
    except HomeAssistantError as err:
        return _fehler(err)


@service(supports_response="only")
def finanzen_app_buchen(eingabe_id=None, datum=None, konto=None, betrag=None, art="ausgabe",
                        kategorie=None, text=None, notiz=None):
    """yaml
name: App - Umsatz buchen
description: Legt einen manuellen Umsatz an. Dieselbe eingabe_id wirkt nur einmal, eine Wiederholung vom Geraet ist harmlos.
fields:
  eingabe_id: {required: true, description: "Vom Geraet erzeugte ID (8 bis 64 Zeichen, Buchstaben, Ziffern, - und _)", selector: {text: {}}}
  datum: {required: true, description: "JJJJ-MM-TT", selector: {text: {}}}
  konto: {required: true, description: "Konto-ID oder Name", selector: {text: {}}}
  betrag: {required: true, description: "Betrag in Euro, positiv (bis 100000)", selector: {text: {}}}
  art: {description: "ausgabe oder einnahme", selector: {text: {}}}
  kategorie: {description: "Kategorie-ID oder Name", selector: {text: {}}}
  text: {description: "Haendler / Gegenpartei", selector: {text: {}}}
  notiz: {description: "Notiz", selector: {text: {}}}
"""
    try:
        ergebnis = _app("buchen", eingabe_id, datum, konto, betrag, art, kategorie, text, notiz)
        if not ergebnis["doppelt"]:
            service.call("pyscript", "finanzen_aktualisieren")
        ergebnis["frei_verfuegbar"] = _zahl(_zustand("sensor.finanzen_frei_verfuegbar"))
        return _ok(ergebnis)
    except HomeAssistantError as err:
        return _fehler(err)
