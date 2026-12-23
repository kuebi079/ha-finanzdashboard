"""Finanzen-Dashboard: Dienste, Sensoren und Trigger (pyscript).

Ablage: /config/pyscript/finanzen.py
Daten:  /config/finanzen/finanzen.db   ·   Logik: /config/finanzen/finanzen_kern.py

Alle Datenbankzugriffe laufen über task.executor im Hintergrund-Thread.
"""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
KERN_PFAD = "/config/finanzen/finanzen_kern.py"
OFFSET_HELPER = "input_number.finanzen_monat_offset"

# Eingabemaske (Helfer werden im Dashboard angezeigt)
F_DATUM = "input_datetime.finanzen_buchung_datum"
F_BETRAG = "input_number.finanzen_buchung_betrag"
F_ART = "input_select.finanzen_buchung_art"
F_KONTO = "input_select.finanzen_buchung_konto"
F_KATEGORIE = "input_select.finanzen_buchung_kategorie"
F_TEXT = "input_text.finanzen_buchung_text"
P_JAHR = "input_number.finanzen_plan_jahr"
P_MONAT = "input_number.finanzen_plan_monat"
P_KATEGORIE = "input_select.finanzen_plan_kategorie"
P_BETRAG = "input_number.finanzen_plan_betrag"
P_BIS_JAHRESENDE = "input_boolean.finanzen_plan_bis_jahresende"
S_SALDO = "input_number.finanzen_saldo_betrag"

GRUPPEN_LABEL = {
    "einnahme": "Einnahme", "fixkosten": "Fixkosten", "gk_umlage": "Umlage GK",
    "rueckstellung": "Rückstellung", "sparen": "Sparen", "kredit": "Kredit",
    "erstattung": "Erstattung", "variabel": "Variabel",
}


@pyscript_compile
def _lade_kern(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_kern", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


kern = task.executor(_lade_kern, KERN_PFAD)


def _kern(name, *args, **kwargs):
    """Kernfunktion ausführen; fachliche Fehler als lesbare Meldung ans Frontend."""
    try:
        return task.executor(kern.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "FinanzFehler":
            raise HomeAssistantError(f"Finanzen: {err}")
        log.error(f"Finanzen: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Finanzen: interner Fehler bei {name} ({err})")


def _offset():
    try:
        return int(float(state.get(OFFSET_HELPER)))
    except Exception:
        return 0


def _wert(entity):
    """Zustand eines Helfers; 'unknown'/'unavailable'/leer -> None."""
    try:
        v = state.get(entity)
    except Exception:
        return None
    return None if v in (None, "", "unknown", "unavailable") else v


def _eur(wert):
    """Betrag als Zustandstext mit immer zwei Nachkommastellen ('12.30', '0.00'); die Oberfläche macht daraus 12,30."""
    return None if wert is None else f"{round(wert, 2) + 0.0:.2f}"


# --------------------------------------------------------------------------- Sensoren
def _sensoren_schreiben(bild):
    prog = bild["prognose"]
    basis = {"unit_of_measurement": "€", "device_class": "monetary"}

    # Kontostände je Konto
    for kid, k in prog["konten"].items():
        monatsende = prog["monate"][0]["konten"].get(kid) if prog["monate"] else None
        state.set(f"sensor.finanzen_saldo_{kid}",
                  _eur(k["saldo"]) if k["saldo"] is not None else "unknown",
                  {**basis, "state_class": "total", "friendly_name": k["name"],
                   "icon": "mdi:credit-card-outline" if k["typ"] == "kreditkarte" else "mdi:bank",
                   "stand": k["stand"], "quelle": k["quelle"], "typ": k["typ"],
                   "synchronisiert": bool(k["sync"]), "prognose_monatsende": monatsende})

    bekannt = [k["saldo"] for k in prog["konten"].values() if k["saldo"] is not None]
    state.set("sensor.finanzen_gesamt", _eur(sum(bekannt)) if bekannt else "unknown",
              {**basis, "state_class": "total", "friendly_name": "Liquidität gesamt",
               "icon": "mdi:wallet", "ohne_saldo": prog["ohne_saldo"], "berechnet": prog["berechnet"]})

    # Prognose als Zeitreihe (für ApexCharts data_generator)
    in12 = prog["monate"][12]["gesamt"] if len(prog["monate"]) > 12 else None
    state.set("sensor.finanzen_prognose", _eur(in12) if in12 is not None else "unknown",
              {**basis, "friendly_name": "Prognose in 12 Monaten", "icon": "mdi:chart-line",
               "monate": prog["monate"], "tiefster_stand": prog["tiefster_stand"],
               "konten": {kid: k["name"] for kid, k in prog["konten"].items()},
               "ohne_saldo": prog["ohne_saldo"], "berechnet": prog["berechnet"]})

    # Fertige Zeitreihen für das Prognose-Diagramm (ApexCharts liest sie direkt)
    reihen = _reihen(prog)
    state.set("sensor.finanzen_prognose_reihen", len(reihen["gesamt"]),
              {"friendly_name": "Prognose-Zeitreihen", "icon": "mdi:chart-timeline-variant",
               "reihen": reihen})

    # Aktueller Monat: frei verfügbar nach variablen Ausgaben
    akt = bild["aktueller_monat"]
    rest = _eur(akt["frei_verfuegbar"] - akt["variabel_ist"])
    state.set("sensor.finanzen_frei_verfuegbar", rest,
              {**basis, "friendly_name": "Frei verfügbar (dieser Monat)", "icon": "mdi:cash-check",
               "monat": akt["titel"], "frei_laut_plan": akt["frei_verfuegbar"], "spielraum": akt["spielraum"],
               "variabel_plan": akt["variabel_plan"], "variabel_ist": akt["variabel_ist"],
               "einnahmen": akt["einnahmen"], "fixkosten": akt["fixkosten"],
               "ohne_kategorie": akt["ohne_kategorie"]})

    _monat_schreiben(bild["ausgewaehlter_monat"])

    # E&A je Jahr
    for jahr, ea in bild["ea"].items():
        zeilen = [{**z, "gruppe_label": GRUPPEN_LABEL.get(z["gruppe"], z["gruppe"])} for z in ea["zeilen"]]
        frei = ea["kennzahlen"]["frei_verfuegbar"]
        state.set(f"sensor.finanzen_ea_{jahr}", _eur(sum(frei)),
                  {**basis, "friendly_name": f"E&A {jahr} (frei verfügbar, Jahr)",
                   "icon": "mdi:table-large", "jahr": int(jahr), "zeilen": zeilen,
                   "kennzahlen": ea["kennzahlen"]})

    # Letzte Buchungen
    state.set("sensor.finanzen_buchungen", len(bild["buchungen"]),
              {"friendly_name": "Letzte Buchungen", "icon": "mdi:format-list-bulleted",
               "buchungen": bild["buchungen"]})


def _reihen(prog):
    """{'gesamt': [[ms, wert], ...], '<konto_id>': [...]} je Monatsende (lokale Zeit)."""
    import calendar
    from datetime import datetime
    reihen = {"gesamt": []}
    for kid in prog["konten"]:
        reihen[kid] = []
    for m in prog["monate"]:
        jahr, monat = int(m["monat"][:4]), int(m["monat"][5:7])
        ts = int(datetime(jahr, monat, calendar.monthrange(jahr, monat)[1]).timestamp() * 1000)
        if m["gesamt"] is not None:
            reihen["gesamt"].append([ts, m["gesamt"]])
        for kid, wert in m["konten"].items():
            if wert is not None:
                reihen[kid].append([ts, wert])
    return reihen


def _monat_schreiben(d):
    state.set("sensor.finanzen_monat", d["titel"],
              {"friendly_name": "Ausgewählter Monat", "icon": "mdi:calendar-month",
               "offset": _offset(), **{k: v for k, v in d.items() if k != "titel"}})


def _alles_aktualisieren():
    bild = _kern("gesamtbild", _offset())
    _sensoren_schreiben(bild)
    _optionen_synchronisieren(bild)
    return bild


@pyscript_compile
def _alpha(namen):
    """Alphabetisch aufsteigend, ohne Groß-/Kleinschreibung, Umlaute wie ihr Grundbuchstabe."""
    tabelle = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})
    return sorted(namen, key=lambda n: n.lower().translate(tabelle))


def _optionen_synchronisieren(bild):
    """Auswahllisten der Eingabemaske aus der Datenbank befüllen (Kategorien alphabetisch)."""
    konten = [k["name"] for k in bild["konten"] if k["typ"] != "kredit"]
    kategorien = ["(keine)"] + _alpha([k["name"] for k in bild["kategorien"]])
    for entity, optionen in ((F_KONTO, konten), (F_KATEGORIE, kategorien),
                             (P_KATEGORIE, kategorien[1:])):
        if state.exist(entity) and state.getattr(entity).get("options") != optionen:
            input_select.set_options(entity_id=entity, options=optionen)


# --------------------------------------------------------------------------- Trigger
@time_trigger("startup")
def finanzen_start():
    if not task.executor(_db_existiert, DB):
        log.warning(f"Finanzen: Datenbank {DB} fehlt – bitte finanzen.db nach /config/finanzen/ kopieren")
        return
    _alles_aktualisieren()
    log.info("Finanzen: Sensoren initialisiert")


@pyscript_compile
def _db_existiert(pfad):
    import os
    return os.path.isfile(pfad)


@time_trigger("cron(5 0 * * *)")
def finanzen_naechtlich():
    """Monatswechsel & Tagesanteile der Prognose nachziehen."""
    _alles_aktualisieren()


@state_trigger("input_number.finanzen_monat_offset")
def finanzen_monat_gewechselt(value=None):
    _monat_schreiben(_kern("monatsdetail_offset", _offset()))


# --------------------------------------------------------------------------- Dienste
@service
def finanzen_aktualisieren():
    """yaml
name: Finanzen aktualisieren
description: Berechnet Kontostände, Prognose und alle Finanz-Sensoren neu.
"""
    _alles_aktualisieren()


@service
def finanzen_buchung_anlegen(datum, konto, betrag, kategorie=None, gegenpartei=None,
                             notiz=None, art="ausgabe"):
    """yaml
name: Buchung anlegen
description: Legt einen manuellen Umsatz an.
fields:
  datum: {description: "Buchungsdatum (JJJJ-MM-TT)", required: true, example: "2026-10-25", selector: {date: {}}}
  konto: {description: "Konto (ID oder Name)", required: true, example: "Girokonto", selector: {text: {}}}
  betrag: {description: "Betrag in € (immer positiv)", required: true, example: 23.5, selector: {number: {min: 0, max: 100000, step: 0.01, mode: box}}}
  art: {description: "ausgabe oder einnahme", default: ausgabe, selector: {select: {options: [ausgabe, einnahme]}}}
  kategorie: {description: "Kategorie (ID oder Name)", example: "Lebensmittel", selector: {text: {}}}
  gegenpartei: {description: "Empfänger / Händler", selector: {text: {}}}
  notiz: {description: "Notiz", selector: {text: {}}}
"""
    _kern("buchung_anlegen", datum, konto, betrag, kategorie, gegenpartei, None, notiz, art)
    _alles_aktualisieren()


@service
def finanzen_buchung_aendern(buchung_id, datum=None, konto=None, betrag=None, kategorie=None,
                             gegenpartei=None, notiz=None):
    """yaml
name: Buchung korrigieren
description: Ändert Felder einer Buchung. Bei Bankumsätzen sind nur Kategorie, Gegenpartei und Notiz änderbar.
fields:
  buchung_id: {description: "ID der Buchung", required: true, selector: {number: {min: 1, max: 1000000, mode: box}}}
  datum: {selector: {date: {}}}
  konto: {selector: {text: {}}}
  betrag: {description: "Vorzeichenbehaftet (Ausgabe negativ)", selector: {number: {min: -100000, max: 100000, step: 0.01, mode: box}}}
  kategorie: {selector: {text: {}}}
  gegenpartei: {selector: {text: {}}}
  notiz: {selector: {text: {}}}
"""
    _kern("buchung_aendern", int(buchung_id), datum=datum, konto=konto, betrag=betrag,
          kategorie=kategorie, gegenpartei=gegenpartei, notiz=notiz)
    _alles_aktualisieren()


@service
def finanzen_buchung_loeschen(buchung_id):
    """yaml
name: Buchung löschen
description: Löscht eine manuelle Buchung (Bankumsätze nicht löschbar).
fields:
  buchung_id: {required: true, selector: {number: {min: 1, max: 1000000, mode: box}}}
"""
    _kern("buchung_loeschen", int(buchung_id))
    _alles_aktualisieren()


@service
def finanzen_planwert_setzen(jahr, monat, kategorie, betrag, bis_jahresende=False):
    """yaml
name: Planwert korrigieren
description: Setzt den Planwert einer E&A-Position für einen Monat (optional bis Jahresende).
fields:
  jahr: {required: true, example: 2027, selector: {number: {min: 2025, max: 2035, mode: box}}}
  monat: {required: true, example: 1, selector: {number: {min: 1, max: 12, mode: box}}}
  kategorie: {required: true, example: "Lebensmittel", selector: {text: {}}}
  betrag: {required: true, description: "Monatsbetrag in €", selector: {number: {min: -100000, max: 100000, step: 0.01, mode: box}}}
  bis_jahresende: {default: false, selector: {boolean: {}}}
"""
    _kern("planwert_setzen", int(jahr), int(monat), kategorie, betrag, bool(bis_jahresende))
    _alles_aktualisieren()


@service
def finanzen_ea_planwert(jahr, monat, kategorie, betrag, bis_jahresende=False, folgejahre=False):
    """yaml
name: E&A-Planwert ändern
description: Ändert den Planwert einer freien E&A-Zeile (nicht Tabellen-Zeilen, nicht vergangene Monate); optional bis Jahresende und in allen Folgejahren.
fields:
  jahr: {required: true, example: 2027, selector: {number: {min: 2025, max: 2035, mode: box}}}
  monat: {required: true, example: 1, selector: {number: {min: 1, max: 12, mode: box}}}
  kategorie: {required: true, example: "Freizeit", selector: {text: {}}}
  betrag: {required: true, description: "Monatsbetrag in €", selector: {number: {min: -100000, max: 100000, step: 0.01, mode: box}}}
  bis_jahresende: {default: false, selector: {boolean: {}}}
  folgejahre: {default: false, description: "Zusätzlich alle Monate späterer Planjahre überschreiben (nur mit bis_jahresende)", selector: {boolean: {}}}
"""
    _kern("ea_planwert_setzen", int(jahr), int(monat), kategorie, betrag, bool(bis_jahresende), bool(folgejahre))
    _alles_aktualisieren()


@service
def finanzen_ea_loeschen(jahr, monat, kategorie):
    """yaml
name: E&A-Zeile entfernen
description: Entfernt die Planwerte einer freien E&A-Zeile ab einem Monat, auch in allen späteren Planjahren (nicht Tabellen-Zeilen, nicht vergangene Monate).
fields:
  jahr: {required: true, example: 2027, selector: {number: {min: 2025, max: 2035, mode: box}}}
  monat: {required: true, example: 1, selector: {number: {min: 1, max: 12, mode: box}}}
  kategorie: {required: true, example: "Freizeit", selector: {text: {}}}
"""
    _kern("ea_zeile_loeschen", int(jahr), int(monat), kategorie)
    _alles_aktualisieren()


@service
def finanzen_saldo_setzen(konto, saldo, datum=None):
    """yaml
name: Kontostand setzen
description: Hinterlegt einen manuellen Kontostand (Startwert für die Prognose).
fields:
  konto: {required: true, example: "Girokonto", selector: {text: {}}}
  saldo: {required: true, selector: {number: {min: -1000000, max: 10000000, step: 0.01, mode: box}}}
  datum: {description: "Standard: heute", selector: {date: {}}}
"""
    _kern("saldo_setzen", konto, datum or _heute(), saldo)
    _alles_aktualisieren()


def _heute():
    from datetime import date
    return date.today().isoformat()


# --------------------------------------------------------------------------- Dienste für die Eingabemaske
@service
def finanzen_formular_buchen():
    """yaml
name: Formular buchen
description: Bucht die Werte aus der Eingabemaske im Dashboard und leert danach Betrag und Text.
"""
    kategorie = _wert(F_KATEGORIE)
    _kern("buchung_anlegen", _wert(F_DATUM), _wert(F_KONTO), _wert(F_BETRAG),
                None if kategorie == "(keine)" else kategorie,
                _wert(F_TEXT), None, None,
                "einnahme" if state.get(F_ART) == "Einnahme" else "ausgabe")
    input_number.set_value(entity_id=F_BETRAG, value=0)
    input_text.set_value(entity_id=F_TEXT, value="")
    _alles_aktualisieren()


@service
def finanzen_formular_planwert():
    """yaml
name: Formular Planwert
description: Übernimmt die Planwert-Korrektur aus der Eingabemaske.
"""
    _kern("planwert_setzen", int(float(_wert(P_JAHR))), int(float(_wert(P_MONAT))),
          _wert(P_KATEGORIE), _wert(P_BETRAG), _wert(P_BIS_JAHRESENDE) == "on")
    _alles_aktualisieren()


@service
def finanzen_formular_saldo():
    """yaml
name: Formular Kontostand
description: Übernimmt den Kontostand aus der Eingabemaske (Konto aus der Buchungsmaske, Datum heute).
"""
    _kern("saldo_setzen", _wert(F_KONTO), _heute(), _wert(S_SALDO))
    _alles_aktualisieren()
