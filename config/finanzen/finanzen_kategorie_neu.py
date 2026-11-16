"""Finanzen: neue Plan-Kategorie an einer bestimmten Stelle der E&A einfügen (mit Planbetrag).

Ablage in HA: /config/finanzen/finanzen_kategorie_neu.py
"""
import importlib.util
import os
import re
import sqlite3


class KategorieFehler(ValueError):
    pass


def _kern():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_kern.py")
    spec = importlib.util.spec_from_file_location("finanzen_kern_neu", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def zwischen_anlegen(con, name, gruppe, nach, betrag, ab_jahr, ab_monat, bis_jahr):
    """Legt die Kategorie direkt hinter 'nach' an und plant 'betrag' ab ab_jahr/ab_monat bis Ende bis_jahr."""
    k = _kern()
    name = (name or "").strip()
    if len(name) < 2:
        raise KategorieFehler("Name fehlt")
    if con.execute("SELECT 1 FROM kategorien WHERE lower(name)=lower(?)", (name,)).fetchone():
        raise KategorieFehler(f"Die Kategorie „{name}“ gibt es schon")
    if gruppe not in k.GRUPPEN_NAMEN:
        raise KategorieFehler(f"Unbekannte Gruppe: {gruppe}")
    vor = con.execute("SELECT sortierung FROM kategorien WHERE id=?", (nach,)).fetchone()
    if not vor:
        raise KategorieFehler(f"Kategorie {nach} nicht gefunden")
    basis = re.sub(r"[^a-z0-9]+", "_", name.lower().replace("ä", "ae").replace("ö", "oe")
                   .replace("ü", "ue").replace("ß", "ss")).strip("_")[:50] or "kategorie"
    kid, n = basis, 2
    while con.execute("SELECT 1 FROM kategorien WHERE id=?", (kid,)).fetchone():
        kid, n = f"{basis}_{n}", n + 1
    pos = vor[0] + 1
    con.execute("UPDATE kategorien SET sortierung=sortierung+1 WHERE sortierung>=?", (pos,))
    con.execute("INSERT INTO kategorien (id, name, gruppe, sortierung, aktiv) VALUES (?,?,?,?,1)",
                (kid, name, gruppe, pos))
    k._protokoll(con, "kategorie_anlegen", "kategorien", kid, None, {"name": name, "gruppe": gruppe, "nach": nach})
    con.commit()
    for jahr in range(int(ab_jahr), int(bis_jahr) + 1):
        k.planwert_setzen(con, jahr, int(ab_monat) if jahr == int(ab_jahr) else 1, kid, betrag, True)
    return {"id": kid, "sortierung": pos}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
