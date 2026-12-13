"""Finanzen: Simulator (Was wäre, wenn …) – Sensor sensor.finanzen_sim und Dienste. Verändert keine echten Daten."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_sim.py"
SENSOR = "sensor.finanzen_sim"
F_DATUM = "input_datetime.finanzen_buchung_datum"
F_BETRAG = "input_number.finanzen_buchung_betrag"
F_ART = "input_select.finanzen_buchung_art"
F_KONTO = "input_select.finanzen_buchung_konto"
F_TEXT = "input_text.finanzen_buchung_text"
F_WIEDERHOLUNG = "input_select.finanzen_geplant_wiederholung"
S_SZENARIO = "input_text.finanzen_sim_szenario"
S_GEGEN = "input_select.finanzen_sim_gegenkonto"
S_ANZAHL = "input_number.finanzen_sim_anzahl"
S_ALLTAG = "input_number.finanzen_sim_alltag"
S_ANSICHT = "input_select.finanzen_sim_ansicht"
S_HORIZONT = "input_select.finanzen_sim_horizont"
HORIZONTE = {"1 Monat": 1, "2 Monate": 2, "3 Monate": 3, "6 Monate": 6, "9 Monate": 9, "12 Monate": 12}
KEINS = "(keins)"
_letzte = {"e": None}


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_sim", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


sim = task.executor(_lade, PFAD)


def _s(name, *args, **kwargs):
    try:
        return task.executor(sim.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "SimFehler":
            raise HomeAssistantError(f"Simulator: {err}")
        log.error(f"Finanzen-Sim: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Simulator: interner Fehler bei {name} ({err})")


def _wert(entity):
    w = state.get(entity)
    return None if w in (None, "unknown", "unavailable", "") else w


def _optionen(e):
    namen = ["Gesamt"] + [n for n in e["konten"]]
    for entity, opt in ((S_ANSICHT, namen), (S_GEGEN, [KEINS] + e["konten"])):
        if state.exist(entity) and state.getattr(entity).get("options") != opt:
            input_select.set_options(entity_id=entity, options=opt)


def _anzeigen(e=None):
    e = e or _letzte["e"]
    if e is None:
        return
    ansicht = _wert(S_ANSICHT)
    if ansicht not in e["reihen"]:
        ansicht = "Gesamt"
    monate = HORIZONTE.get(_wert(S_HORIZONT), 12)
    seiten = task.executor(sim.seiten_aus, e, monate, ansicht)
    zeile = [z for z in e["zeilen"] if z["name"] == ansicht]
    state.set(SENSOR, len([s for s in e["szenarien"] if s["aktiv"]]), new_attributes={
        "friendly_name": "Simulator", "icon": "mdi:chart-timeline-variant", "seiten": seiten,
        "linie": e["reihen"].get(ansicht), "ansicht": ansicht, "kennzahlen": zeile[0] if zeile else None,
        "berechnet": e["berechnet"]})


def _neu_rechnen():
    e = _s("simulation")
    _letzte["e"] = e
    _optionen(e)
    _anzeigen(e)


@time_trigger("startup")
@time_trigger("cron(15 0 * * *)")
@state_trigger("sensor.finanzen_gesamt.berechnet")
def finanzen_sim_automatisch(**kwargs):
    try:
        _neu_rechnen()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Sim: {err}")


@state_trigger(S_ANSICHT + " or " + S_HORIZONT)
def finanzen_sim_ansicht(**kwargs):
    _anzeigen()


@time_trigger("startup")
def finanzen_sim_alltag_anzeigen():
    """Regler auf den gespeicherten Wert stellen (wichtig beim ersten Start: Standard ist 100 %, nicht 0)."""
    if state.exist(S_ALLTAG):
        input_number.set_value(entity_id=S_ALLTAG, value=_s("alltag_prozent"))


@state_trigger(S_ALLTAG)
def finanzen_sim_alltag(**kwargs):
    task.unique("finanzen_sim_alltag")
    task.sleep(1)
    w = _wert(S_ALLTAG)
    if w is None:
        return
    _s("alltag_setzen", w)
    _neu_rechnen()


@service
def finanzen_sim_aktualisieren():
    """yaml
name: Simulator neu rechnen
description: Berechnet die Simulation neu (ändert keine echten Daten).
"""
    _neu_rechnen()


@service
def finanzen_sim_neu(szenario=None, datum=None, konto=None, gegenkonto=None, betrag=None, text=None, art=None,
                     wiederholung=None, anzahl=None):
    """yaml
name: Simulierten Umsatz anlegen
description: Legt einen simulierten Umsatz in einem Szenario an (ohne Angaben aus der Eingabemaske). Ändert keine echten Daten.
fields:
  szenario: {description: "Name des Szenarios", selector: {text: {}}}
  datum: {description: "Datum", selector: {text: {}}}
  konto: {description: "Konto", selector: {text: {}}}
  gegenkonto: {description: "Gegenkonto (Umbuchung), leer = keins", selector: {text: {}}}
  betrag: {description: "Betrag (positiv)", selector: {text: {}}}
  text: {description: "Notiz", selector: {text: {}}}
  art: {description: "Ausgabe oder Einnahme", selector: {text: {}}}
  wiederholung: {description: "einmalig, monatlich, alle 3 Monate, halbjährlich oder jährlich", selector: {text: {}}}
  anzahl: {description: "Anzahl Wiederholungen, 0 = unbegrenzt", selector: {text: {}}}
"""
    szenario = szenario or _wert(S_SZENARIO)
    datum = datum or _wert(F_DATUM)
    konto = konto or _wert(F_KONTO)
    gegenkonto = gegenkonto or _wert(S_GEGEN)
    betrag = betrag if betrag is not None else _wert(F_BETRAG)
    text = text if text is not None else _wert(F_TEXT)
    art = art or _wert(F_ART) or "Ausgabe"
    wiederholung = wiederholung or _wert(F_WIEDERHOLUNG) or "einmalig"
    anzahl = anzahl if anzahl is not None else (_wert(S_ANZAHL) or 0)
    r = _s("posten_anlegen", szenario, konto, datum, betrag, art.capitalize(), text, wiederholung, gegenkonto, anzahl)
    log.info(f"Finanzen-Sim: Posten {r['id']} im Szenario {r['szenario']}")
    try:
        input_number.set_value(entity_id=F_BETRAG, value=0)
        input_text.set_value(entity_id=F_TEXT, value="")
        input_select.select_option(entity_id=F_WIEDERHOLUNG, option="einmalig")
        input_number.set_value(entity_id=S_ANZAHL, value=0)
    except Exception:
        pass
    _neu_rechnen()


@service
def finanzen_sim_aktion(art=None, schluessel=None, aktion=None, gleiche=None):
    """yaml
name: Simulator-Eintrag bearbeiten
description: Löscht einen simulierten Umsatz oder schaltet bzw. löscht ein Szenario.
fields:
  art: {description: "posten oder szenario", selector: {text: {}}}
  schluessel: {description: "ID des Umsatzes bzw. Name des Szenarios", selector: {text: {}}}
  aktion: {description: "loeschen oder umschalten", selector: {text: {}}}
"""
    if not aktion:
        return
    _s("aktion", art, schluessel, aktion)
    _neu_rechnen()
