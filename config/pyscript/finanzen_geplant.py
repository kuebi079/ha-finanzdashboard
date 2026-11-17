"""Finanzen: geplante und vorgemerkte Umsätze (Sensor sensor.finanzen_geplant) – Dienste für die Tagesvorschau."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_geplant.py"
PFAD_KAT = "/config/finanzen/finanzen_geplant_kat.py"
SENSOR = "sensor.finanzen_geplant"
F_DATUM = "input_datetime.finanzen_buchung_datum"
F_BETRAG = "input_number.finanzen_buchung_betrag"
F_ART = "input_select.finanzen_buchung_art"
F_KONTO = "input_select.finanzen_buchung_konto"
F_KATEGORIE = "input_select.finanzen_buchung_kategorie"
F_TEXT = "input_text.finanzen_buchung_text"
F_WIEDERHOLUNG = "input_select.finanzen_geplant_wiederholung"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_geplant", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


gp = task.executor(_lade, PFAD)
kt = task.executor(_lade, PFAD_KAT)


def _k(name, *args, **kwargs):
    try:
        return task.executor(kt.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        log.error(f"Finanzen-Geplant: Kategorie {name} fehlgeschlagen: {err!r}")
        return {"offen": []}


def _g(name, *args, **kwargs):
    try:
        return task.executor(gp.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "GeplantFehler":
            raise HomeAssistantError(f"Geplant: {err}")
        log.error(f"Finanzen-Geplant: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Geplant: interner Fehler bei {name} ({err})")


def _sensor():
    u = _g("uebersicht")
    state.set(SENSOR, u["anzahl"], new_attributes={
        "friendly_name": "Geplante Umsätze", "icon": "mdi:calendar-plus", "seiten": u["seiten"],
        "berechnet": u["berechnet"]})


def _wert(entity):
    v = state.get(entity)
    return None if v in (None, "unknown", "unavailable", "") else v


@time_trigger("startup")
@state_trigger("sensor.finanzen_tage.berechnet")
def finanzen_geplant_sensor(**kwargs):
    try:
        _sensor()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Geplant: {err}")


@service
def finanzen_geplant_neu(datum=None, konto=None, betrag=None, text=None, art=None, wiederholung=None, kategorie=None):
    """yaml
name: Geplanten Umsatz vormerken
description: Trägt einen geplanten oder vorgemerkten Umsatz für die Tagesvorschau ein (ohne Angaben aus der Eingabemaske).
fields:
  datum: {description: "Datum", selector: {text: {}}}
  konto: {description: "Konto", selector: {text: {}}}
  betrag: {description: "Betrag (positiv)", selector: {text: {}}}
  text: {description: "Händler / Notiz", selector: {text: {}}}
  art: {description: "ausgabe oder einnahme", selector: {text: {}}}
  wiederholung: {description: "einmalig, monatlich, alle 3 Monate, halbjährlich oder jährlich", selector: {text: {}}}
  kategorie: {description: "Kategorie (leer = automatisch zuordnen)", selector: {text: {}}}
"""
    datum = datum or _wert(F_DATUM)
    konto = konto or _wert(F_KONTO)
    betrag = betrag if betrag is not None else _wert(F_BETRAG)
    text = text or _wert(F_TEXT)
    if art is None:
        art = "einnahme" if state.get(F_ART) == "Einnahme" else "ausgabe"
    wiederholung = wiederholung or _wert(F_WIEDERHOLUNG) or "einmalig"
    kategorie = kategorie or _wert(F_KATEGORIE)
    kategorie = None if kategorie == "(keine)" else kategorie
    neu = _g("anlegen", datum, konto, betrag, text, art, kategorie, wiederholung)
    if not kategorie:
        _k("kategorisieren", neu["id"])
    try:
        input_select.select_option(entity_id=F_WIEDERHOLUNG, option="einmalig")
    except Exception:
        pass
    input_number.set_value(entity_id=F_BETRAG, value=0)
    input_text.set_value(entity_id=F_TEXT, value="")
    service.call("pyscript", "finanzen_tage_aktualisieren")
    _sensor()


@service
def finanzen_erfassen():
    """yaml
name: Umsatz erfassen
description: Eine Eingabemaske für alles. Girokonto, Gemeinschaftskonto und Extra-Konten mit Gegenkonto werden vorgemerkt (zählen sofort im Stand und verschwinden, sobald der Bankumsatz da ist); Bargeld und Karten ohne Bankanbindung werden direkt gebucht.
"""
    konto = _wert(F_KONTO)
    if not konto:
        raise HomeAssistantError("Erfassen: Bitte ein Konto wählen")
    if _g("vormerkbar", konto):
        service.call("pyscript", "finanzen_geplant_neu")
    else:
        if (_wert(F_WIEDERHOLUNG) or "einmalig") != "einmalig":
            raise HomeAssistantError("Erfassen: Eine Wiederholung gibt es nur bei vorgemerkten Konten (Girokonto, Gemeinschaftskonto, Extra-Konten)")
        service.call("pyscript", "finanzen_formular_buchen")
    try:
        input_select.select_option(entity_id=F_KATEGORIE, option="(keine)")
    except Exception:
        pass


@service
def finanzen_geplant_loeschen(id=None):
    """yaml
name: Geplanten Umsatz löschen
description: Entfernt einen geplanten oder vorgemerkten Umsatz aus der Tagesvorschau.
fields:
  id: {description: "Nummer des Eintrags", selector: {number: {min: 1, max: 99999}}}
"""
    _g("loeschen", int(float(id)))
    service.call("pyscript", "finanzen_tage_aktualisieren")
    _sensor()


@service
def finanzen_geplant_datum(id=None, datum=None):
    """yaml
name: Datum eines geplanten Umsatzes ändern
description: Setzt das Datum eines geplanten oder vorgemerkten Umsatzes neu (bei wiederkehrenden Einträgen den Starttermin).
fields:
  id: {description: "Nummer des Eintrags", selector: {number: {min: 1, max: 99999}}}
  datum: {description: "Neues Datum (JJJJ-MM-TT)", selector: {text: {}}}
"""
    _g("datum_aendern", int(float(id)), datum)
    service.call("pyscript", "finanzen_tage_aktualisieren")
    _sensor()


@service
def finanzen_geplant_empfaenger(id=None, empfaenger=None):
    """yaml
name: Empfänger-Stichwort eines geplanten Umsatzes setzen
description: Mit Stichwort (z. B. octopus) gilt ein Bankumsatz dieses Empfängers als Gegenstück zum Eintrag, auch bei anderem Betrag; der Planbetrag bleibt in der Planung. Leer = nur nach Betrag zuordnen.
fields:
  id: {description: "Nummer des Eintrags", selector: {number: {min: 1, max: 99999}}}
  empfaenger: {description: "Stichwort aus Gegenpartei oder Verwendungszweck", selector: {text: {}}}
"""
    _g("empfaenger_setzen", int(float(id)), empfaenger)
    service.call("pyscript", "finanzen_tage_aktualisieren")
    _sensor()


@service
def finanzen_geplant_kategorisieren():
    """yaml
name: Kategorien der geplanten Umsätze neu zuordnen
description: Ordnet alle geplanten und vorgemerkten Umsätze automatisch einer Kategorie zu (Regeln und Stichworte). Unklares bleibt leer und erscheint als "zu prüfen".
"""
    r = _k("kategorisieren")
    log.info(f"Finanzen-Geplant: ohne Kategorie bleiben {r['offen']}")
    service.call("pyscript", "finanzen_tage_aktualisieren")
    _sensor()
