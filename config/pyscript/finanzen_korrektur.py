"""Finanzen: ganze Jahreswerte von Fach-Tabellen auf einmal setzen (Korrektur, z. B. nach versehentlichem Kopieren)."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"


@pyscript_compile
def _setzen(db, tabelle, jahr, daten):
    import sqlite3
    con = sqlite3.connect(db, timeout=20)
    try:
        t = con.execute("SELECT id FROM fach_tabellen WHERE id=? OR titel=?", (tabelle, tabelle)).fetchone()
        if not t:
            raise ValueError(f"Unbekannte Tabelle: {tabelle}")
        n = 0
        for name, werte in daten.items():
            z = con.execute("SELECT id FROM fach_zeilen WHERE tabelle_id=? AND name=?", (t[0], name)).fetchone()
            if not z:
                raise ValueError(f"Unbekannte Position: {name}")
            if len(werte) != 12:
                raise ValueError(f"{name}: 12 Monatswerte erwartet")
            for m, b in enumerate(werte, 1):
                con.execute("INSERT OR REPLACE INTO fach_werte VALUES (?,?,?,?)", (z[0], int(jahr), m, round(float(b), 2)))
                n += 1
        con.commit()
        return n
    finally:
        con.close()


@service
def finanzen_fach_jahr_setzen(tabelle=None, jahr=None, daten=None):
    """yaml
name: "Fach-Tabelle: Jahreswerte setzen"
description: Setzt für eine Tabelle und ein Jahr die 12 Monatswerte mehrerer Positionen auf einmal und rechnet den Plan neu.
fields:
  tabelle: {description: "ID oder Titel der Tabelle", selector: {text: {}}}
  jahr: {description: "Jahr", selector: {number: {min: 2024, max: 2100}}}
  daten: {description: "Positionsname mit zwölf Monatswerten", selector: {object: {}}}
"""
    try:
        n = task.executor(_setzen, DB, tabelle, jahr, dict(daten))
    except Exception as err:
        raise HomeAssistantError(f"Fach-Tabellen: {err}")
    log.info(f"Finanzen-Korrektur: {n} Werte gesetzt ({tabelle} {jahr})")
    service.call("pyscript", "finanzen_fach_einrichten")
