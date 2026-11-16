"""Finanzen: tägliche Sicherung der Datenbank (Sensor sensor.finanzen_sicherung, Dienst finanzen_sicherung)."""
import datetime as dt

DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_sicherung.py"
SENSOR = "sensor.finanzen_sicherung"
NOTIFY = "mobile_app_dein_handy"   # ANPASSEN: Name deines notify-Dienstes (notify.<name>)


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_sicherung", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


@pyscript_compile
def _sauber(text):
    return "".join(c for c in (text or "") if c.isalnum() or c == "_")


@pyscript_compile
def _aktuell(stand, ziele, heute):
    """True, wenn an allen Zielen schon eine Sicherung von heute liegt."""
    if len(stand) != len(ziele):
        return False
    return all((v["letzte"] or "")[9:19] == heute for v in stand.values())


@pyscript_compile
def _texte(fehler):
    return "; ".join(fehler)[:300]


si = task.executor(_lade, PFAD)


def _melden(r):
    jetzt = dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")
    stand = task.executor(si.stand)
    state.set(SENSOR, r["datum"] if r["ok"] else "Fehler", new_attributes={
        "friendly_name": "Finanzen-Sicherung", "icon": "mdi:database-check" if r["ok"] else "mdi:database-alert",
        "ok": r["ok"], "ergebnis": r["ergebnis"], "fehler": r["fehler"], "stand": stand, "zeit": jetzt})


def _sichern(zusatz=""):
    r = task.executor(si.sichern, DB, None, si.ZIELE, zusatz)
    _melden(r)
    if r["fehler"]:
        log.error(f"Finanzen-Sicherung: {r['fehler']}")
        try:
            service.call("notify", NOTIFY, title="Finanzen-Sicherung fehlgeschlagen", message=_texte(r["fehler"]))
        except Exception as err:
            log.warning(f"Finanzen-Sicherung: Meldung nicht möglich ({err})")
    else:
        log.info(f"Finanzen-Sicherung: {r['ergebnis']}")
    return r


@time_trigger("startup")
def finanzen_sicherung_start(**kwargs):
    """Fehlt für heute noch eine Sicherung, wird sie nach dem Start nachgeholt."""
    stand = task.executor(si.stand)
    heute = dt.date.today().isoformat()
    if not _aktuell(stand, si.ZIELE, heute):
        _sichern()
    else:
        state.set(SENSOR, heute, new_attributes={"friendly_name": "Finanzen-Sicherung", "icon": "mdi:database-check",
                                                 "ok": True, "stand": stand})


@time_trigger("cron(30 3 * * *)")
def finanzen_sicherung_taeglich(**kwargs):
    _sichern()


@service
def finanzen_sicherung(zusatz=""):
    """yaml
name: Finanzen-Datenbank sichern
description: Legt sofort eine geprüfte Kopie der Finanzdatenbank an (optional mit Zusatz im Dateinamen, z. B. vor_umbau).
fields:
  zusatz: {description: "Zusatz im Dateinamen (nur Buchstaben und Unterstriche)", selector: {text: {}}}
"""
    _sichern(_sauber(zusatz))
