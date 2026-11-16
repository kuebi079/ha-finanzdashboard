"""Finanzen: Kategorie für geplante/vorgemerkte Umsätze automatisch zuordnen.

Ablage in HA: /config/finanzen/finanzen_geplant_kat.py
Reihenfolge: 1. eigene Regeln (Tabelle regeln, Teilstring im Text), 2. Stichwortliste unten, 3. sonst leer
(= "zu prüfen" in der Tagesvorschau).  Unklares wird bewusst NICHT geraten.
"""
import sqlite3

# (Stichwort in Kleinbuchstaben, Kategoriename) – die erste passende Zeile gewinnt
STICHWORTE = [
    ("aldi", "Lebensmittel"), ("edeka", "Lebensmittel"), ("rewe", "Lebensmittel"),
    ("bäcker", "Lebensmittel"), ("baecker", "Lebensmittel"),
    ("netflix", "Digitalabos"), ("youtube", "Digitalabos"), ("spotify", "Digitalabos"),
    ("haftpflicht", "Versicherungen"), ("hausrat", "Versicherungen"),
    ("etf-sparplan", "Sparen + Anlegen"), ("notgroschen", "Sparen + Anlegen"),
    ("gehalt", "Gehalt"),
    ("amex", "Ausgleich"),
]


# Texte, bei denen eine Regel/ein Stichwort sonst falsch greift -> bewusst offen lassen
UNKLAR = ("baumarkt",)


def _id_zu_name(con, name):
    r = con.execute("SELECT id FROM kategorien WHERE lower(name)=lower(?)", (name,)).fetchone()
    return r["id"] if r else None


def kategorie_fuer(con, text):
    t = (text or "").lower()
    if any(w in t for w in UNKLAR):
        return None
    try:
        for r in con.execute("SELECT muster, kategorie_id FROM regeln ORDER BY prioritaet, id").fetchall():
            if r["muster"] and r["muster"].lower() in t:
                return r["kategorie_id"]
    except sqlite3.Error:
        pass
    for wort, name in STICHWORTE:
        if wort in t:
            return _id_zu_name(con, name)
    return None


def kategorisieren(con, nur_id=None):
    """Setzt die Kategorie (neu); liefert die Texte, die offen (= zu prüfen) bleiben."""
    sql = "SELECT id, text FROM geplant" + (" WHERE id=?" if nur_id else "")
    offen = []
    for g in con.execute(sql, (int(nur_id),) if nur_id else ()).fetchall():
        k = kategorie_fuer(con, g["text"])
        con.execute("UPDATE geplant SET kategorie_id=? WHERE id=?", (k, g["id"]))
        if k is None:
            offen.append(g["text"])
    con.commit()
    return {"offen": offen}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
