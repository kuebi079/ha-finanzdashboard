"""Einmalige Datenbank-Migration: Umbuchungs-Gruppe, Konto-Typen Bargeld/Karte, neue Kategorien und Konten."""
import importlib.util
import os
import re
import shutil
import sqlite3


def _virtuell():
    pfad = os.path.join(os.path.dirname(__file__), "finanzen_virtuell.py")
    spec = importlib.util.spec_from_file_location("finanzen_virtuell", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


class MigrationFehler(ValueError):
    pass


def _tabelle_neu_erstellen(con, name, alt_text, neu_text):
    sql = con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()[0]
    if neu_text in sql:
        return False
    if alt_text not in sql:
        raise MigrationFehler(f"Tabelle {name}: erwarteter Text {alt_text!r} nicht gefunden")
    neu_sql = re.sub(r'CREATE TABLE\s+(IF NOT EXISTS\s+)?"?%s"?' % name, f"CREATE TABLE {name}_neu", sql, count=1)
    neu_sql = neu_sql.replace(alt_text, neu_text)
    con.execute(neu_sql)
    con.execute(f"INSERT INTO {name}_neu SELECT * FROM {name}")
    con.execute(f"DROP TABLE {name}")
    con.execute(f"ALTER TABLE {name}_neu RENAME TO {name}")
    return True


def migrieren(con):
    """Einmalig: Umbuchungs-Gruppe, Konto-Typen Bargeld/Karte, neue Kategorien und Konten (idempotent)."""
    pfad = con.execute("PRAGMA database_list").fetchone()[2]
    sicherung = pfad + ".vor_migration"
    if not os.path.exists(sicherung):
        con.commit()
        shutil.copy(pfad, sicherung)
    con.commit()
    con.execute("PRAGMA foreign_keys=OFF")
    geaendert = []
    try:
        if _tabelle_neu_erstellen(con, "kategorien", "'variabel')", "'variabel','umbuchung')"):
            geaendert.append("kategorien")
        if _tabelle_neu_erstellen(con, "konten", "'depot')", "'depot','bargeld','karte')"):
            geaendert.append("konten")
        con.commit()
    finally:
        con.execute("PRAGMA foreign_keys=ON")
    v = _virtuell()
    for kid, name, gruppe, sort in v.NEUE_KATEGORIEN:
        con.execute("INSERT OR IGNORE INTO kategorien (id, name, gruppe, sortierung) VALUES (?,?,?,?)",
                    (kid, name, gruppe, sort))
    for kid, name, typ, bank, sort in v.NEUE_KONTEN:
        con.execute("INSERT OR IGNORE INTO konten (id, name, typ, bank, sync, sortierung) VALUES (?,?,?,?,0,?)",
                    (kid, name, typ, bank, sort))
    con.commit()
    fremd = con.execute("PRAGMA foreign_key_check").fetchall()
    if fremd:
        raise MigrationFehler(f"Migration: {len(fremd)} Fremdschlüssel-Verletzungen – Sicherung: {sicherung}")
    ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    return {"geaendert": geaendert, "integritaet": ok, "sicherung": sicherung}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
