"""Finanzen: geplante und vorgemerkte Umsätze (Sensor sensor.finanzen_geplant) – Dienste für die Tagesvorschau."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_geplant.py"
PFAD_KAT = "/config/finanzen/finanzen_geplant_kat.py"
PFAD_GK = "/config/finanzen/finanzen_gegenkonto.py"
PFAD_PLAN = "/config/finanzen/finanzen_geplant_plan.py"
SENSOR = "sensor.finanzen_geplant"
F_DATUM = "input_datetime.finanzen_buchung_datum"
F_BETRAG = "input_number.finanzen_buchung_betrag"
F_ART = "input_select.finanzen_buchung_art"
F_KONTO = "input_select.finanzen_buchung_konto"
F_KATEGORIE = "input_select.finanzen_buchung_kategorie"
F_TEXT = "input_text.finanzen_buchung_text"
F_WIEDERHOLUNG = "input_select.finanzen_geplant_wiederholung"
F_HERKUNFT = "input_select.finanzen_buchung_herkunft"
F_ZAHLART = "input_select.finanzen_buchung_zahlart"      # Visa / Girocard / Keine Karte (Kleingeld Plus)
SENSOR_TAGE = "sensor.finanzen_tage"
KARTEN = ("visa", "girocard")


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_geplant", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _lade_tolerant(pfad):
    """Wie _lade, aber ein fehlender oder defekter Gegenkonto-Kern legt die Tagesvorschau nicht lahm."""
    try:
        return _lade(pfad)
    except Exception:
        return None


gp = task.executor(_lade, PFAD)
kt = task.executor(_lade, PFAD_KAT)
pl = task.executor(_lade, PFAD_PLAN)
gk = task.executor(_lade_tolerant, PFAD_GK)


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


def _gk(name, *args, **kwargs):
    if gk is None:
        raise HomeAssistantError("Bargeld: Modul finanzen_gegenkonto.py konnte nicht geladen werden")
    try:
        return task.executor(gk.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "GegenkontoFehler":
            raise HomeAssistantError(f"Bargeld: {err}")
        log.error(f"Finanzen-Geplant: Gegenkonto {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Bargeld: interner Fehler bei {name} ({err})")


def _sensor():
    u = _g("uebersicht")
    state.set(SENSOR, u["anzahl"], new_attributes={
        "friendly_name": "Geplante Umsätze", "icon": "mdi:calendar-plus", "seiten": u["seiten"],
        "berechnet": u["berechnet"]})


def _vorschau():
    """Tagesvorschau aller Konten aus sensor.finanzen_tage (für die 20-€-Grenze von Kleingeld Plus); None ohne Sensor."""
    try:
        if not state.exist(SENSOR_TAGE):
            return None
        konten = state.getattr(SENSOR_TAGE).get("konten")
        return dict(konten) if konten else None
    except Exception:
        return None


def _kleingeld(haupt_id, zahlart):
    """Kartenzahlung (Visa/Girocard) auf dem Girokonto: Kleingeld-Plus-Vormerkung am selben Tag anlegen."""
    if str(zahlart or "").strip().lower() not in KARTEN:
        return None
    try:
        r = task.executor(gp.ausfuehren, DB, "kleingeld_anlegen", haupt_id, _vorschau())
    except Exception as err:
        log.error(f"Finanzen-Geplant: Kleingeld Plus für Eintrag {haupt_id} fehlgeschlagen: {err!r}")
        return None
    if r.get("kleingeld"):
        _k("kategorisieren", r["kleingeld"]["id"])
    log.info(f"Finanzen-Geplant: Kleingeld Plus zu Eintrag {haupt_id}: {r}")
    return r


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
def finanzen_geplant_neu(datum=None, konto=None, betrag=None, text=None, art=None, wiederholung=None, kategorie=None,
                         zahlart=None):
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
  zahlart: {description: "Visa, Girocard oder Keine Karte; bei Karte auf dem Girokonto zusätzlich Kleingeld Plus vormerken", selector: {text: {}}}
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
    if art != "einnahme":
        _kleingeld(neu["id"], zahlart if zahlart is not None else _wert(F_ZAHLART))
    try:
        input_select.select_option(entity_id=F_WIEDERHOLUNG, option="einmalig")
    except Exception:
        pass
    input_number.set_value(entity_id=F_BETRAG, value=0)
    input_text.set_value(entity_id=F_TEXT, value="")
    service.call("pyscript", "finanzen_tage_aktualisieren")
    _sensor()


def _bargeld_einbuchen(konto):
    """Bargeld vom Girokonto: Umbuchung aufs Bargeldkonto plus Vormerkung der Abhebung (Kern finanzen_gegenkonto)."""
    r = _gk("bargeld_einbuchen", _wert(F_DATUM), _wert(F_BETRAG), _wert(F_TEXT), konto)
    log.info(f"Finanzen-Geplant: Bargeld eingebucht {r}")
    input_number.set_value(entity_id=F_BETRAG, value=0)
    input_text.set_value(entity_id=F_TEXT, value="")
    service.call("pyscript", "finanzen_tage_aktualisieren", blocking=True)
    service.call("pyscript", "finanzen_aktualisieren")
    _sensor()


@service
def finanzen_erfassen():
    """yaml
name: Umsatz erfassen
description: Eine Eingabemaske für alles. Girokonto, Gemeinschaftskonto und Extra-Konten mit Gegenkonto werden vorgemerkt (zählen sofort im Stand und verschwinden, sobald der Bankumsatz da ist); Bargeld und Karten ohne Bankanbindung werden direkt gebucht. Bargeld-Einnahme mit Herkunft Girokonto wird als Umbuchung gebucht und die Abhebung 2 Werktage später auf dem Girokonto vorgemerkt.
"""
    konto = _wert(F_KONTO)
    if not konto:
        raise HomeAssistantError("Erfassen: Bitte ein Konto wählen")
    wiederholung = _wert(F_WIEDERHOLUNG) or "einmalig"
    if _g("vormerkbar", konto):
        service.call("pyscript", "finanzen_geplant_neu")
    elif state.get(F_ART) == "Einnahme" and _wert(F_HERKUNFT) == "Girokonto" and konto in (_gk("bargeld_konten") or []):
        if wiederholung != "einmalig":
            raise HomeAssistantError("Erfassen: Eine Wiederholung gibt es nur bei vorgemerkten Konten (Girokonto, Gemeinschaftskonto, Extra-Konten)")
        _bargeld_einbuchen(konto)
    else:
        if wiederholung != "einmalig":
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


@service
def finanzen_geplant_plan(id=None, kategorie=None):
    """yaml
name: Geplanten Umsatz mit E&A oder Fachtabelle verknüpfen
description: Der Betrag folgt dann der Quelle. Kategorie = Plan der Kategorie (abzüglich anderer Einträge), rest:Kategorie = nur der Rest nach Einträgen und Serien, zeile:Nummer = Zeile einer Fachtabelle (60+61 = Summe, 59-5.00 = abzüglich festem Anteil), tabelle:ID = ganze Fachtabelle, leer = Verknüpfung lösen.
fields:
  id: {description: "Nummer des Eintrags", selector: {number: {min: 1, max: 99999}}}
  kategorie: {description: "Kategorie, rest:Kategorie, zeile:Nummer oder tabelle:ID", selector: {text: {}}}
"""
    try:
        r = task.executor(pl.ausfuehren, DB, "verknuepfen", int(float(id)), kategorie)
    except Exception as err:
        raise HomeAssistantError(f"Geplant: {err}")
    log.info(f"Finanzen-Geplant: Verknüpfung {r}")
    service.call("pyscript", "finanzen_tage_aktualisieren")
    _sensor()
