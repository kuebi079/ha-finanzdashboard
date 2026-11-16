"""Finanzen: Planspiel auf Basis der Fach-Tabellen – Sensor sensor.finanzen_planspiel und Dienste.
Verändert keine echten Daten (nur Tabelle planspiel_eintrag). Eigene Helfer mit Präfix finanzen_ps_
(die Helfer finanzen_plan_* gehören zu „Planwert korrigieren“ und werden hier nie angefasst).
Statuszeile: sensor.finanzen_planspiel_status zeigt im Klartext, was der letzte Befehl bewirkt hat (angelegt, abgelehnt, rückgängig)."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_planspiel.py"
SENSOR = "sensor.finanzen_planspiel"
STATUS = "sensor.finanzen_planspiel_status"
H_TABELLE = "input_select.finanzen_ps_tabelle"
H_POSITION = "input_select.finanzen_ps_kategorie"
H_ART = "input_select.finanzen_ps_art"
H_GILT = "input_select.finanzen_ps_gilt"
H_MONAT = "input_select.finanzen_ps_monat"
H_NAME = "input_text.finanzen_ps_name"
H_BETRAG = "input_number.finanzen_ps_betrag"
H_NOTIZ = "input_text.finanzen_ps_notiz"
KEINE_TABELLE = "(Tabelle wählen)"
KEINE_POSITION = "(Position wählen)"
KAT = "Weitere Kategorien (ohne Tabelle)"
A_NEU = "Position hinzufügen"
A_SET = "Betrag ändern"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_planspiel", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _jetzt_text():
    import datetime
    return str(datetime.datetime.now().replace(microsecond=0))


ps = task.executor(_lade, PFAD)


def _status(text, ok=True):
    try:
        state.set(STATUS, text, new_attributes={
            "friendly_name": "Planspiel Status", "icon": "mdi:check-circle-outline" if ok else "mdi:alert-circle-outline",
            "ok": ok, "zeit": _jetzt_text()})
    except Exception as err:
        log.warning(f"Finanzen-Planspiel: Status nicht gesetzt ({err!r})")


def _p(name, *args, **kwargs):
    try:
        return task.executor(ps.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "PlanspielFehler":
            raise HomeAssistantError(f"Planspiel: {err}")
        log.error(f"Finanzen-Planspiel: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Planspiel: interner Fehler bei {name} ({err})")


def _wert(entity):
    try:
        w = state.get(entity)
    except NameError:
        return None
    return None if w in (None, "unknown", "unavailable", "") else w


def _setze(entity, opt):
    try:
        if state.exist(entity) and state.getattr(entity).get("options") != opt:
            input_select.set_options(entity_id=entity, options=opt)
    except Exception as err:
        log.warning(f"Finanzen-Planspiel: Auswahlliste {entity} nicht aktualisiert ({err!r})")


def _positionen():
    t = _wert(H_TABELLE)
    if not t or t == KEINE_TABELLE:
        _setze(H_POSITION, [KEINE_POSITION])
        return
    try:
        liste = _p("positionen_liste", t)
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Planspiel: {err}")
        liste = []
    _setze(H_POSITION, [KEINE_POSITION] + list(liste))


def _optionen():
    o = _p("optionen")
    _setze(H_TABELLE, [KEINE_TABELLE] + o["tabellen"])
    _setze(H_MONAT, o["monate"])
    _setze(H_ART, o["aktionen"])
    _setze(H_GILT, o["gilt"])
    _positionen()


def _neu_rechnen():
    e = _p("rechnen")
    state.set(SENSOR, e["anzahl"], new_attributes={
        "friendly_name": "Planspiel", "icon": "mdi:calculator-variant-outline", "seiten": e["seiten"], "berechnet": e["berechnet"]})
    _optionen()


@time_trigger("startup")
@time_trigger("cron(25 0 * * *)")
@state_trigger("sensor.finanzen_fach.berechnet", "sensor.finanzen_gesamt.berechnet")
def finanzen_planspiel_automatisch(**kwargs):
    try:
        _neu_rechnen()
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Planspiel: {err}")
    if _wert(STATUS) is None:
        _status("Bereit. Tabelle wählen, Position wählen, Aktion, Monat, Betrag, dann „In Planspiel aufnehmen“.")


@state_trigger(H_TABELLE)
def finanzen_planspiel_tabelle_gewechselt(**kwargs):
    try:
        _positionen()
        if state.exist(H_POSITION):
            input_select.select_first(entity_id=H_POSITION)
    except Exception as err:
        log.warning(f"Finanzen-Planspiel: Positionsliste nicht aktualisiert ({err!r})")


@service
def finanzen_planspiel_neu(tabelle=None, position=None, aktion=None, name=None, monat=None, gilt=None, betrag=None, notiz=None):
    """yaml
name: Planspiel-Änderung anlegen
description: Legt eine Änderung im Planspiel an (ohne Angaben aus der Maske). Ändert keine echten Daten.
fields:
  tabelle: {description: "Titel der Tabelle oder Weitere Kategorien (ohne Tabelle)", selector: {text: {}}}
  position: {description: "Position der Tabelle bzw. Kategorie", selector: {text: {}}}
  aktion: {description: "Betrag ändern, erhöhen/senken, Position hinzufügen/entfernen, Ø setzen", selector: {text: {}}}
  name: {description: "Name der neuen Position (nur bei Position hinzufügen)", selector: {text: {}}}
  monat: {description: "Monat, z. B. Dezember 2026", selector: {text: {}}}
  gilt: {description: "nur dieser Monat, bis Jahresende oder dauerhaft", selector: {text: {}}}
  betrag: {description: "Betrag", selector: {text: {}}}
  notiz: {description: "Notiz", selector: {text: {}}}
"""
    tabelle = tabelle or _wert(H_TABELLE)
    position = position or _wert(H_POSITION)
    aktion = aktion or _wert(H_ART)
    name = name if name is not None else _wert(H_NAME)
    monat = monat or _wert(H_MONAT)
    gilt = gilt or _wert(H_GILT)
    betrag = betrag if betrag is not None else _wert(H_BETRAG)
    notiz = notiz if notiz is not None else _wert(H_NOTIZ)
    hinweis = ""
    # „Position hinzufügen“ ohne neuen Namen, aber mit gewählter vorhandener Position: gemeint ist „Betrag ändern“
    if (aktion == A_NEU and not str(name or "").strip() and position and position != KEINE_POSITION
            and tabelle and tabelle not in (KEINE_TABELLE, KAT)):
        aktion = A_SET
        hinweis = " (vorhandene Position gewählt, daher als „Betrag ändern“)"
    try:
        r = _p("anlegen", tabelle, position, aktion, name, monat, gilt, betrag, notiz)
    except HomeAssistantError as err:
        _status(f"✖ Nicht angelegt: {str(err).replace('Planspiel: ', '')}", ok=False)
        return
    pos = (name if aktion == A_NEU else position) or "–"
    _status(f"✔ Eintrag {r['id']} angelegt: {tabelle} · {pos} · {aktion} · {monat} · {gilt} · {betrag} €{hinweis}")
    log.info(f"Finanzen-Planspiel: Änderung {r['id']} angelegt")
    try:
        input_number.set_value(entity_id=H_BETRAG, value=0)
        input_text.set_value(entity_id=H_NOTIZ, value="")
        input_text.set_value(entity_id=H_NAME, value="")
    except Exception:
        pass
    _neu_rechnen()


@service
def finanzen_planspiel_aktion(art=None, schluessel=None, aktion=None):
    """yaml
name: Planspiel-Eintrag bearbeiten
description: Macht eine einzelne Änderung im Planspiel rückgängig.
fields:
  art: {description: "eintrag", selector: {text: {}}}
  schluessel: {description: "ID der Änderung", selector: {text: {}}}
  aktion: {description: "loeschen", selector: {text: {}}}
"""
    if not aktion:
        return
    try:
        _p("aktion", art, schluessel, aktion)
    except HomeAssistantError as err:
        _status(f"✖ Nicht ausgeführt: {str(err).replace('Planspiel: ', '')}", ok=False)
        return
    _status(f"↩ Eintrag {schluessel} rückgängig gemacht (zugehörige spätere Änderungen an einer neuen Position entfallen mit).")
    _neu_rechnen()


@service
def finanzen_planspiel_rueckgaengig():
    """yaml
name: Letzte Planspiel-Änderung rückgängig
description: Entfernt die zuletzt angelegte Änderung im Planspiel.
"""
    try:
        r = _p("letzte_rueckgaengig")
    except HomeAssistantError as err:
        _status(f"✖ Nicht ausgeführt: {str(err).replace('Planspiel: ', '')}", ok=False)
        return
    _status(f"↩ Letzte Änderung (Eintrag {r['id']}) rückgängig gemacht.")
    _neu_rechnen()


@service
def finanzen_planspiel_zuruecksetzen():
    """yaml
name: Planspiel zurücksetzen
description: Entfernt alle Änderungen im Planspiel. Der echte Plan bleibt unberührt.
"""
    r = _p("zuruecksetzen")
    _status(f"↩ Planspiel zurückgesetzt: {r['geloescht']} Änderung(en) entfernt. Echte Daten unverändert.")
    _neu_rechnen()


@service
def finanzen_planspiel_selbsttest():
    """yaml
name: Planspiel Selbsttest
description: Vergleicht die Planspiel-Rechnung ohne Änderungen mit der echten Tabellenberechnung (Ergebnis im Log).
"""
    r = _p("selbsttest")
    log.warning(f"Finanzen-Planspiel Selbsttest: geprueft={r['geprueft']} abweichungen={r['abweichungen']}")
