"""Finanzen: kleine Wartungsfunktionen (Reihenfolge der Kategorien in der E&A-Tabelle).

Ablage in HA: /config/finanzen/finanzen_wartung.py
"""
import sqlite3


def kategorie_nach(con, kategorie, nach):
    """Setzt die Kategorie 'kategorie' in der Reihenfolge direkt hinter 'nach' (IDs).
    Die vorhandenen Sortierwerte bleiben dieselben, sie werden nur neu verteilt."""
    zeilen = con.execute("SELECT id, sortierung FROM kategorien ORDER BY sortierung, id").fetchall()
    ids = [z["id"] for z in zeilen]
    werte = [z["sortierung"] for z in zeilen]
    if kategorie not in ids or nach not in ids:
        raise ValueError(f"Kategorie unbekannt: {kategorie} / {nach}")
    ids.remove(kategorie)
    ids.insert(ids.index(nach) + 1, kategorie)
    for kid, wert in zip(ids, werte):
        con.execute("UPDATE kategorien SET sortierung=? WHERE id=?", (wert, kid))
    con.commit()
    return {"reihenfolge": ids[max(0, ids.index(kategorie) - 2): ids.index(kategorie) + 3]}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
