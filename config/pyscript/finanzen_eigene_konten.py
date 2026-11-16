"""Finanzen: Namen für Gegenkonten (letzte 4 IBAN-Stellen) pflegen – Tabelle eigene_konten."""
from homeassistant.exceptions import HomeAssistantError

DB = "/config/finanzen/finanzen.db"


@pyscript_compile
def _setzen(db, ende, name):
    import sqlite3
    con = sqlite3.connect(db, timeout=20)
    try:
        if name:
            con.execute("INSERT OR REPLACE INTO eigene_konten VALUES (?,?)", (ende, name))
        else:
            con.execute("DELETE FROM eigene_konten WHERE ende=?", (ende,))
        con.commit()
        return con.execute("SELECT COUNT(*) FROM eigene_konten").fetchone()[0]
    finally:
        con.close()


@service
def finanzen_eigenes_konto_setzen(ende=None, name=None):
    """yaml
name: Gegenkonto benennen
description: Ordnet den letzten 4 Stellen einer IBAN einen Kontonamen zu (leerer Name löscht den Eintrag).
fields:
  ende: {description: "Letzte 4 Stellen der IBAN", selector: {text: {}}}
  name: {description: "Anzeigename", selector: {text: {}}}
"""
    ende = str(ende or "").strip()
    if len(ende) != 4:
        raise HomeAssistantError("Gegenkonto: Bitte genau 4 Stellen angeben")
    try:
        n = task.executor(_setzen, DB, ende, (name or "").strip())
    except Exception as err:
        raise HomeAssistantError(f"Gegenkonto: {err}")
    log.info(f"Finanzen: Gegenkonto {ende} = {name} ({n} Einträge)")
    service.call("pyscript", "finanzen_aktualisieren")
