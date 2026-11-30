"""Finanzen: Kartenabrechnung automatisch auf den Kartenstand gutschreiben (nach jedem Bankabruf).

Ablage: /config/pyscript/finanzen_gegenkonto.py   ·   Logik: /config/finanzen/finanzen_gegenkonto.py
Bargeld einbuchen läuft über die Erfassen-Maske (pyscript/finanzen_geplant.py) bzw. die App (finanzen_app_erfassen).
"""
DB = "/config/finanzen/finanzen.db"
PFAD = "/config/finanzen/finanzen_gegenkonto.py"


@pyscript_compile
def _lade(pfad):
    import importlib.util
    spec = importlib.util.spec_from_file_location("finanzen_gegenkonto", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


gk = task.executor(_lade, PFAD)


def _lauf(anlass):
    try:
        r = task.executor(gk.ausfuehren, DB, "karte_abrechnen")
    except Exception as err:
        log.error(f"Finanzen-Gegenkonto: Kartenabrechnung ({anlass}) fehlgeschlagen: {err!r}")
        return {"ok": False, "fehler": str(err)}
    if r:
        log.info(f"Finanzen-Gegenkonto: Kartenabrechnung ({anlass}): {r}")
    if [x for x in r if x.get("ergebnis") == "gutgeschrieben"]:
        service.call("pyscript", "finanzen_aktualisieren")
    return {"ok": True, "verarbeitet": r}


@time_trigger("startup")
@state_trigger("sensor.finanzen_bank_status.letzter_abruf")
def finanzen_karte_abrechnen_auto(**kwargs):
    _lauf("Bankabruf")


@service(supports_response="optional")
def finanzen_karte_abrechnen():
    """yaml
name: Kartenabrechnung gutschreiben
description: Sucht neue Kreditkarten-Abrechnungen auf dem Girokonto und erhöht den Kartenstand um den abgebuchten Betrag (jede Abbuchung nur einmal; ein ab dem Abbuchungstag selbst gesetzter Stand bleibt). Läuft automatisch nach jedem Bankabruf.
"""
    return _lauf("Dienst")
