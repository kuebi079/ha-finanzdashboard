"""Finanzen: Fach-Tabellen (Rückstellungs-Durchschnitte, Sammelpositionen) – Sensor sensor.finanzen_fach und Dienste.

Die Seiten (ca. 100 KB) liegen nicht mehr als Sensor-Attribut im Zustandsspeicher, sondern als JSON unter
/config/finanzen/cache/fach.json; die Karte finanzen-grid-card-q holt sie per pyscript.finanzen_app_lesen.
"""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_fach.py"
SEEDS = ["/config/finanzen/fach_seed.json", "/config/finanzen/fach_seed2.json",
         "/config/finanzen/fach_seed3.json"]
PFAD_AUTO = "/config/finanzen/finanzen_automatik.py"
SENSOR = "sensor.finanzen_fach"
CACHE_DIR = "/config/finanzen/cache"
F_TABELLE = "input_select.finanzen_fach_tabelle"
F_ZEILE = "input_text.finanzen_fach_zeile"
F_POSITION = "input_select.finanzen_fach_position_auswahl"   # Auswahl der vorhandenen Positionen der gewählten Tabelle
F_JAHR = "input_select.finanzen_fach_jahr"                   # "Position entfernen ab Jahr"
PLATZHALTER = "– Position wählen –"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_fach", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _cache(ordner, name, daten):
    """Daten als JSON ablegen (erst in eine Temp-Datei, dann umbenennen: nie eine halbe Datei lesbar)."""
    import json
    import os
    os.makedirs(ordner, exist_ok=True)
    tmp = f"{ordner}/{name}.json.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False, default=str)
    os.replace(tmp, f"{ordner}/{name}.json")


fa = task.executor(_lade, PFAD)
au = task.executor(_lade, PFAD_AUTO)


def _f(name, *args, **kwargs):
    try:
        return task.executor(fa.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "FachFehler":
            raise HomeAssistantError(f"Fach-Tabellen: {err}")
        log.error(f"Finanzen-Fach: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Fach-Tabellen: interner Fehler bei {name} ({err})")


def _sensor():
    u = _f("uebersicht")
    task.executor(_cache, CACHE_DIR, "fach", u["seiten"])   # erst die Daten, dann das Signal (berechnet)
    state.set(SENSOR, len(u["seiten"]), new_attributes={
        "friendly_name": "Fach-Tabellen", "icon": "mdi:table-edit",
        "tabellen": u["tabellen"], "berechnet": u["berechnet"]})
    return u


def _optionen():
    """Auswahllisten pflegen: Jahre (aus den Daten) und Positionen der gewählten Tabelle im gewählten Jahr."""
    try:
        # Auswahl "Tabelle" aus den vorhandenen Fach-Tabellen füllen (Titel wie im Reiter Tabellen)
        tabellen = list((state.getattr(SENSOR) or {}).get("tabellen") or [])
        tabelle = state.get(F_TABELLE)
        if tabellen:
            if (state.getattr(F_TABELLE) or {}).get("options") != tabellen:
                input_select.set_options(entity_id=F_TABELLE, options=tabellen)
            if tabelle not in tabellen:
                tabelle = tabellen[0]
                input_select.select_option(entity_id=F_TABELLE, option=tabelle)
        r = _f("positionen", tabelle, state.get(F_JAHR))
        jahre = [str(j) for j in r["jahre"]]
        if jahre and (state.getattr(F_JAHR) or {}).get("options") != jahre:
            input_select.set_options(entity_id=F_JAHR, options=jahre)
        namen = [PLATZHALTER] + r["positionen"]
        if (state.getattr(F_POSITION) or {}).get("options") != namen:
            input_select.set_options(entity_id=F_POSITION, options=namen)
    except Exception as err:
        log.warning(f"Finanzen-Fach: Auswahllisten nicht aktualisiert: {err!r}")


def _nachrechnen():
    """Ergebnisse in den Plan übernehmen (nur Folgemonate), Sensoren und E&A aktualisieren."""
    _f("fortschreiben")
    try:
        a = task.executor(au.ausfuehren, DB, "nachfuehren")   # Werte aus den Bankumsätzen (Kleingeld Plus)
        if a["geaendert"]:
            log.info(f"Finanzen-Fach: automatisch nachgeführt {a['geaendert']}")
    except Exception as err:
        log.warning(f"Finanzen-Fach: Nachführung aus Bankumsätzen fehlgeschlagen: {err!r}")
    r = _f("plan_schreiben")
    _sensor()
    _optionen()
    if r["geaendert"]:
        log.info(f"Finanzen-Fach: {r['geaendert']} Planwerte angepasst")
        service.call("pyscript", "finanzen_aktualisieren", blocking=True)
    # Verknüpfte Vorschau-Einträge folgen auch Zeilenänderungen, die den Plan nicht ändern
    service.call("pyscript", "finanzen_tage_aktualisieren", blocking=True)


@time_trigger("startup")
def finanzen_fach_start(**kwargs):
    try:
        e = _f("einrichten", SEEDS)
        if e["importiert"]:
            log.info(f"Finanzen-Fach: {e['importiert']} Positionen importiert")
        _nachrechnen()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Fach: {err}")


@state_trigger(F_TABELLE, F_JAHR)
def finanzen_fach_auswahl(**kwargs):
    _optionen()


@time_trigger("cron(15 0 * * *)")
@state_trigger("sensor.finanzen_gesamt.berechnet")
def finanzen_fach_taeglich(**kwargs):
    try:
        _nachrechnen()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Fach: {err}")


@service
def finanzen_fach_einrichten():
    """yaml
name: Fach-Tabellen einrichten
description: Legt die Fach-Tabellen an (Startdaten aus Budget 2026/2027) und berechnet den Plan der Folgemonate.
"""
    e = _f("einrichten", SEEDS)
    log.info(f"Finanzen-Fach: {e}")
    _nachrechnen()


@service
def finanzen_fach_wert(zeile=None, jahr=None, monat=None, betrag=None):
    """yaml
name: "Fach-Tabelle: Wert eintragen"
description: Setzt den Betrag einer Position für einen Monat und rechnet den Plan ab dem Folgemonat neu.
fields:
  zeile: {description: "ID der Position", selector: {number: {min: 1, max: 99999}}}
  jahr: {description: "Jahr", selector: {number: {min: 2024, max: 2100}}}
  monat: {description: "Monat 1-12", selector: {number: {min: 1, max: 12}}}
  betrag: {description: "Betrag", selector: {text: {}}}
"""
    _f("wert_setzen", zeile, jahr, monat, betrag)
    _nachrechnen()


@service
def finanzen_fach_avg(zeile=None, jahr=None, betrag=None):
    """yaml
name: "Fach-Tabelle: Durchschnitt überschreiben"
description: Überschreibt den Monatsdurchschnitt einer Position (leer = automatisch) und rechnet den Plan ab dem Folgemonat neu.
fields:
  zeile: {description: "ID der Position", selector: {number: {min: 1, max: 99999}}}
  jahr: {description: "Jahr", selector: {number: {min: 2024, max: 2100}}}
  betrag: {description: "Durchschnitt, leer = automatisch", selector: {text: {}}}
"""
    _f("avg_setzen", zeile, jahr, betrag)
    _nachrechnen()


@service
def finanzen_fach_zeile_neu(tabelle=None, name=None):
    """yaml
name: "Fach-Tabelle: Position hinzufügen"
description: Fügt einer Tabelle eine neue Position hinzu (Tabelle und Name aus der Maske). Eine zuvor entfernte Position mit gleichem Namen wird in allen Jahren wiederhergestellt.
fields:
  tabelle: {description: "Titel der Tabelle", selector: {text: {}}}
  name: {description: "Name der Position", selector: {text: {}}}
"""
    tabelle = tabelle or state.get(F_TABELLE)
    name = name or state.get(F_ZEILE)
    _f("zeile_neu", tabelle, name)
    input_text.set_value(entity_id=F_ZEILE, value="")
    _nachrechnen()


@service
def finanzen_fach_zeile_entfernen(tabelle=None, name=None, jahr=None):
    """yaml
name: "Fach-Tabelle: Position entfernen"
description: Blendet eine Position ab dem gewählten Jahr aus (frühere Jahre behalten sie samt Werten). Ohne Angaben gelten Tabelle, Position und Jahr aus der Maske. Plan der Monate bis heute bleibt unverändert.
fields:
  tabelle: {description: "Titel der Tabelle", selector: {text: {}}}
  name: {description: "Name der Position", selector: {text: {}}}
  jahr: {description: "Entfernen ab diesem Jahr (leer = Jahr aus der Maske)", selector: {number: {min: 2024, max: 2100}}}
"""
    tabelle = tabelle or state.get(F_TABELLE)
    if not name:
        gewaehlt = state.get(F_POSITION)
        name = gewaehlt if gewaehlt not in (None, "unknown", "unavailable", PLATZHALTER) else state.get(F_ZEILE)
    if not name:
        raise HomeAssistantError("Fach-Tabellen: Bitte zuerst eine Position wählen.")
    if jahr is None:
        j = state.get(F_JAHR)
        jahr = int(j) if j not in (None, "unknown", "unavailable", "") else None
    _f("zeile_entfernen", tabelle, name, jahr)
    input_text.set_value(entity_id=F_ZEILE, value="")
    log.info(f"Finanzen-Fach: Position „{name}“ in „{tabelle}“ ab {jahr} entfernt")
    _nachrechnen()


@service
def finanzen_fach_kopieren(tabelle=None, zeile=None, jahr=None, nach=None, modus="monate"):
    """yaml
name: "Fach-Tabelle: Werte ins Folgejahr kopieren"
description: Kopiert die Monatswerte einer Position oder einer ganzen Tabelle von einem Jahr ins nächste (monate = 1 zu 1, letzter = reguläre Beträge durch den letzten Betrag des Vorjahres ersetzen).
fields:
  tabelle: {description: "ID oder Titel der Tabelle (wenn keine Position angegeben ist)", selector: {text: {}}}
  zeile: {description: "ID der Position (optional)", selector: {number: {min: 1, max: 99999}}}
  jahr: {description: "Quelljahr", selector: {number: {min: 2024, max: 2100}}}
  nach: {description: "Zieljahr (Standard: Quelljahr + 1)", selector: {number: {min: 2024, max: 2100}}}
  modus: {description: "monate oder letzter", selector: {select: {options: [monate, letzter]}}}
"""
    r = _f("kopieren", tabelle, zeile, jahr, nach, modus)
    log.info(f"Finanzen-Fach: kopiert {r}")
    _nachrechnen()
