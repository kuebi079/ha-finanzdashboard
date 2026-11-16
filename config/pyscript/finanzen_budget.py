"""Finanzen: Jahresbudget zum 15. Oktober und Notizen fürs Budget (Sensor sensor.finanzen_notizen)."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_budget.py"
SENSOR = "sensor.finanzen_notizen"
NOTIZ = "input_text.finanzen_notiz"
NOTIFY = "mobile_app_dein_handy"   # ANPASSEN: Name deines notify-Dienstes (notify.<name>)


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_budget", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


bu = task.executor(_lade, PFAD)


def _b(name, *args, **kwargs):
    try:
        return task.executor(bu.ausfuehren, DB, name, *args, **kwargs)
    except Exception as err:
        if type(err).__name__ == "BudgetFehler":
            raise HomeAssistantError(f"Budget: {err}")
        log.error(f"Finanzen-Budget: {name} fehlgeschlagen: {err!r}")
        raise HomeAssistantError(f"Budget: interner Fehler bei {name} ({err})")


def _sensor():
    n = _b("notizen")
    state.set(SENSOR, n["offen"], new_attributes={
        "friendly_name": "Notizen fürs Budget", "icon": "mdi:note-edit-outline", "seiten": n["seiten"],
        "liste": n["liste"], "berechnet": n["berechnet"]})
    return n


def _budget_anlegen(ziel=None, heute_pruefen=False):
    if heute_pruefen:
        f = _b("pruefen_faellig")
        if not f["faellig"]:
            return None
        ziel = f["ziel"]
    r = _b("neues_budget", ziel)
    service.call("pyscript", "finanzen_fach_einrichten")
    n = _sensor()
    notizen = "\n".join(f"- {t}" for t in n["liste"]) or "- (noch keine Notizen)"
    text = (f"Das Budget {r['ziel']} ist auf Basis von {r['basis']} angelegt ({r['plan_werte']} Planwerte, "
            f"{r['positionen']} Positionen in den Tabellen). Jetzt gemeinsam die Änderungen durchgehen.\n"
            f"Notizen fürs neue Budget:\n{notizen}")
    service.call("persistent_notification", "create", title=f"Neues Budget {r['ziel']}", message=text,
                 notification_id="finanzen_budget_neu")
    try:
        service.call("notify", NOTIFY, title=f"Neues Budget {r['ziel']} angelegt", message=text)
    except Exception as err:
        log.warning(f"Finanzen-Budget: Push an {NOTIFY} nicht möglich ({err})")
    log.info(f"Finanzen-Budget: {r}")
    return r


@time_trigger("startup")
def finanzen_budget_start(**kwargs):
    try:
        _sensor()
        _budget_anlegen(heute_pruefen=True)   # holt einen verpassten 15. Oktober nach
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Budget: {err}")


@time_trigger("cron(0 8 15 10 *)")
def finanzen_budget_jaehrlich(**kwargs):
    try:
        _budget_anlegen(heute_pruefen=True)
    except HomeAssistantError as err:
        log.warning(f"Finanzen-Budget: {err}")


@service
def finanzen_budget_neu(jahr=None):
    """yaml
name: Neues Jahresbudget anlegen
description: Legt das Budget für das angegebene Jahr (Standard nächstes Jahr) auf Basis des Vorjahres an; vorhandene Werte bleiben.
fields:
  jahr: {description: "Zieljahr", selector: {number: {min: 2026, max: 2100, mode: box}}}
"""
    _budget_anlegen(ziel=jahr)


@service
def finanzen_notiz_neu(text=None):
    """yaml
name: Notiz fürs Budget speichern
description: Speichert eine Notiz fürs nächste Budget (Text aus der Eingabemaske, wenn keiner angegeben ist).
fields:
  text: {description: "Notiz", selector: {text: {}}}
"""
    text = text or state.get(NOTIZ)
    _b("notiz_neu", text)
    input_text.set_value(entity_id=NOTIZ, value="")
    _sensor()


@service
def finanzen_notiz_erledigt(id=None, erledigt=True):
    """yaml
name: Budget-Notiz abhaken
description: Markiert eine Notiz als erledigt (oder öffnet sie wieder).
fields:
  id: {description: "Nummer der Notiz", selector: {number: {min: 1, max: 99999, mode: box}}}
  erledigt: {description: "erledigt", selector: {boolean: {}}}
"""
    _b("notiz_erledigt", id, erledigt not in (False, "false", "False", 0))
    _sensor()
