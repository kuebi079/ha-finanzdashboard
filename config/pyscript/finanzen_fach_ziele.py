"""Finanzen: Zuordnung Kategorie -> Fach-Tabelle für die Links in E&A (Sensor sensor.finanzen_fach_ziele).

Die Positionen der E&A-Tabelle (Kategorie-ID) verlinken damit auf die Fach-Tabelle, aus der ihr Plan kommt
(Reiter Tabellen, Jahr und Tabelle werden vorgewählt, siehe finanzen-ea-sticky.js und finanzen-fach-sync.js).
Nur lesend; verändert keine Daten.
"""
DB = "/config/finanzen/finanzen.db"
SENSOR = "sensor.finanzen_fach_ziele"


@pyscript_compile
def _lesen(db):
    import sqlite3
    con = sqlite3.connect(db, timeout=20)
    try:
        return {r[0]: r[1] for r in con.execute("SELECT kategorie_id, titel FROM fach_tabellen ORDER BY sortierung")}
    except sqlite3.Error:
        return {}
    finally:
        con.close()


def _sensor():
    ziele = task.executor(_lesen, DB)
    state.set(SENSOR, len(ziele), new_attributes={
        "friendly_name": "Fach-Tabellen: Ziele", "icon": "mdi:link-variant", "ziele": ziele})


@time_trigger("startup")
@time_trigger("cron(20 0 * * *)")
@state_trigger("sensor.finanzen_fach.berechnet")
def finanzen_fach_ziele_aktualisieren(**kwargs):
    try:
        _sensor()
    except Exception as err:
        log.warning(f"Finanzen-Fach-Ziele: Sensor nicht aktualisiert: {err!r}")
