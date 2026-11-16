"""Finanzen: tägliche Sicherung der Datenbank (konsistente Kopie über die SQLite-Backup-Schnittstelle).

Ablage in HA: /config/finanzen/finanzen_sicherung.py
Ziele: /config/finanzen/sicherung (mit den HA-Sicherungen) und /media/finanzen_sicherung (zweiter Ort, falls beschreibbar).
Aufbewahrung: 14 Tagesstände, dazu je ein Stand pro Monat (12 Monate).
"""
import datetime as dt
import os
import sqlite3

ZIELE = ("/config/finanzen/sicherung", "/media/finanzen_sicherung")
TAGE = 14
MONATE = 12


def _pruefen(pfad):
    con = sqlite3.connect(pfad)
    try:
        ok = con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        n = con.execute("SELECT COUNT(*) FROM buchungen").fetchone()[0]
        return ok, n
    finally:
        con.close()


def _aufraeumen(ziel, heute):
    dateien = sorted(f for f in os.listdir(ziel) if f.startswith("finanzen_") and f.endswith(".db"))
    behalten = set()
    for f in dateien:
        try:
            d = dt.date.fromisoformat(f[9:19])
        except ValueError:
            continue
        if (heute - d).days < TAGE:
            behalten.add(f)
    monate = {}
    for f in dateien:
        try:
            d = dt.date.fromisoformat(f[9:19])
        except ValueError:
            continue
        monate.setdefault((d.year, d.month), f)       # erster Stand des Monats
    for key in sorted(monate, reverse=True)[:MONATE]:
        behalten.add(monate[key])
    entfernt = 0
    for f in dateien:
        if f not in behalten:
            os.remove(os.path.join(ziel, f))
            entfernt += 1
    return entfernt


def sichern(db_pfad, heute=None, ziele=ZIELE, zusatz=""):
    """Kopie der Datenbank anlegen und prüfen. zusatz z. B. 'vor_umbau' für eine Sonder-Sicherung."""
    heute = heute or dt.date.today()
    name = f"finanzen_{heute.isoformat()}{('_' + zusatz) if zusatz else ''}.db"
    ergebnis, fehler = [], []
    for ziel in ziele:
        try:
            os.makedirs(ziel, exist_ok=True)
            pfad = os.path.join(ziel, name)
            quelle = sqlite3.connect(db_pfad, timeout=30)
            kopie = sqlite3.connect(pfad + ".tmp")
            try:
                quelle.backup(kopie)
            finally:
                kopie.close()
                quelle.close()
            ok, n = _pruefen(pfad + ".tmp")
            if not ok:
                os.remove(pfad + ".tmp")
                raise RuntimeError("Prüfung der Kopie fehlgeschlagen")
            os.replace(pfad + ".tmp", pfad)
            entfernt = 0 if zusatz else _aufraeumen(ziel, heute)
            ergebnis.append({"ziel": ziel, "datei": name, "groesse": os.path.getsize(pfad), "buchungen": n,
                             "entfernt": entfernt})
        except Exception as err:
            fehler.append(f"{ziel}: {err}")
    return {"ok": bool(ergebnis) and not fehler, "ergebnis": ergebnis, "fehler": fehler, "datum": heute.isoformat()}


def stand(ziele=ZIELE):
    """Letzte vorhandene Sicherung je Ziel."""
    out = {}
    for ziel in ziele:
        if os.path.isdir(ziel):
            d = sorted(f for f in os.listdir(ziel) if f.startswith("finanzen_") and f.endswith(".db"))
            out[ziel] = {"anzahl": len(d), "letzte": d[-1] if d else None}
    return out
