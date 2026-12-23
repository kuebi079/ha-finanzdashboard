"""Finanzen: geplante Einträge, deren Betrag E&A bzw. einer Fachtabelle folgt.

Ablage in HA: /config/finanzen/finanzen_geplant_plan.py
Die Tabelle geplant_plan ordnet einem Eintrag eine Quelle zu (Spalte kategorie_id):

  <kategorie>        Plan der Kategorie im Fälligkeitsmonat, abzüglich der anderen wiederkehrenden Einträge
                     derselben Kategorie auf demselben Konto (nur monatliche Einträge).
  rest:<kategorie>   wie oben, zusätzlich abzüglich der erkannten Serien: der Eintrag zeigt nur, was E&A
                     mehr enthält als die Vorschau sonst schon zeigt (nur monatliche Einträge).
  zeile:<nummer>     Wert einer Zeile der Fachtabellen im Fälligkeitsmonat (auch quartals- oder jahresweise).
                     „zeile:60+61+62“ = Summe mehrerer Zeilen (eine Abbuchung), „zeile:59-5.13“ = Zeile abzüglich
                     eines festen Anteils, den die Bank getrennt bucht.
  tabelle:<id>       Summe aller Zeilen einer Fachtabelle im Fälligkeitsmonat.

Planwert 0 (oder Rest 0): der Termin erscheint nicht. Fehlt der Planwert ganz, bleibt der gespeicherte Betrag.
"""
import datetime as dt
import importlib.util
import math
import os
import sqlite3

DDL = "CREATE TABLE IF NOT EXISTS geplant_plan (geplant_id INTEGER PRIMARY KEY, kategorie_id TEXT NOT NULL)"
REST = "rest:"
ZEILE = "zeile:"
TABELLE = "tabelle:"


def _aus_tabellen(q):
    return q.startswith((ZEILE, TABELLE))


def _quelle(con, geplant_id):
    con.execute(DDL)
    r = con.execute("SELECT kategorie_id FROM geplant_plan WHERE geplant_id=?", (geplant_id,)).fetchone()
    return r[0] if r else None


def _kategorie(con, geplant_id):
    """Kategorie der Verknüpfung (für den Abgleich); None ohne Verknüpfung oder bei einer Tabellenzeile."""
    q = _quelle(con, geplant_id)
    if not q or _aus_tabellen(q):
        return None
    return q[len(REST):] if q.startswith(REST) else q


def _faellig(anker, intervall, datum):
    """Hat ein Termin im Raster von 'anker' (alle 'intervall' Monate) im Monat von 'datum' einen Termin?
    Gilt auch rückwärts: ein schon weitergerückter Eintrag zählt im laufenden Monat weiter."""
    return ((datum.year - anker.year) * 12 + datum.month - anker.month) % intervall == 0


def _zeilen(angabe):
    """„60+61-5.13“ → ([60, 61], 5.13)."""
    teile, _, abzug = angabe.partition("-")
    return [int(t) for t in teile.split("+")], float(abzug) if abzug else 0.0


def _summe(con, bedingung, parameter, datum):
    """Summe der Monatswerte sichtbarer Zeilen; 0 wenn alle entfernt sind, None ohne Werte für den Monat."""
    zeilen = con.execute(f"""SELECT w.betrag, z.aktiv, z.bis_jahr FROM fach_werte w JOIN fach_zeilen z ON z.id=w.zeile_id
                             WHERE {bedingung} AND w.jahr=? AND w.monat=?""",
                         (*parameter, datum.year, datum.month)).fetchall()
    werte = [z["betrag"] for z in zeilen if z["betrag"] is not None]
    if not werte:
        return None
    return sum(z["betrag"] or 0 for z in zeilen if z["aktiv"] and (z["bis_jahr"] is None or z["bis_jahr"] >= datum.year))


def _tabellenwert(con, q, datum):
    if q.startswith(TABELLE):
        return _summe(con, "z.tabelle_id=?", (q[len(TABELLE):],), datum)
    nummern, abzug = _zeilen(q[len(ZEILE):])
    wert = _summe(con, f"z.id IN ({','.join('?' * len(nummern))})", tuple(nummern), datum)
    return None if wert is None else max(wert - abzug, 0.0)


def _andere(con, g, kat, datum):
    """Summe der übrigen wiederkehrenden Einträge derselben Kategorie und Richtung im Monat (Beträge positiv)."""
    summe = 0.0
    for e in con.execute("""SELECT * FROM geplant WHERE konto_id=? AND kategorie_id=? AND wiederholung>0 AND id<>?""",
                         (g["konto_id"], kat, g["id"])).fetchall():
        if (e["betrag"] > 0) != (g["betrag"] > 0) and e["betrag"] != 0:
            continue
        if not _faellig(dt.date.fromisoformat(e["datum"][:10]), e["wiederholung"], datum):
            continue
        q = _quelle(con, e["id"])
        if q and not _aus_tabellen(q):
            continue                       # anderer Kategorie- oder Rest-Eintrag: nicht gegenseitig abziehen
        wert = _tabellenwert(con, q, datum) if q else None
        summe += abs(e["betrag"] if wert is None else wert)
    return summe


def _abgedeckt(con, serien):
    """Serien, die schon ein Eintrag abdeckt (die Vorschau blendet sie aus) – gleiche Regel wie finanzen_termin."""
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_termin.py")
    spec = importlib.util.spec_from_file_location("finanzen_termin_plan", pfad)
    termin = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(termin)
    rest = termin._rest_eintraege(con)
    eintraege = [e for e in con.execute("SELECT * FROM geplant WHERE wiederholung>0").fetchall()
                 if not str(e["text"]).startswith(termin.KLEINGELD) and e["id"] not in rest]
    return termin._abgedeckte(serien, eintraege)


def _serien(con, g, kat, datum):
    """Summe der erkannten Serien derselben Kategorie und Richtung im Monat (Wochenserien zählen nicht)."""
    summe = 0.0
    serien = con.execute("SELECT * FROM serien WHERE konto_id=? AND kategorie_id=? AND gesperrt=0",
                         (g["konto_id"], kat)).fetchall()
    abgedeckt = _abgedeckt(con, serien)
    for s in serien:
        if s["id"] in abgedeckt or (s["betrag"] > 0) != (g["betrag"] > 0) or s["intervall"] <= 0:
            continue
        if s["ende_ab"] and datum.isoformat()[:7] >= s["ende_ab"][:7]:
            continue
        if _faellig(dt.date.fromisoformat(s["letzte"][:10]), s["intervall"], datum):
            summe += abs(s["betrag"])
    return summe


def betrag_fuer(con, g, datum):
    """Betrag des Eintrags g (Zeile aus geplant) für den Termin datum; None = in diesem Monat nichts."""
    q = _quelle(con, g["id"])
    if not q:
        return g["betrag"]
    if _aus_tabellen(q):
        wert = _tabellenwert(con, q, datum)
    else:
        if g["wiederholung"] != 1:
            return g["betrag"]
        kat = _kategorie(con, g["id"])
        r = con.execute("SELECT betrag FROM plan WHERE jahr=? AND monat=? AND kategorie_id=?",
                        (datum.year, datum.month, kat)).fetchone()
        wert = None if not r or r[0] is None else r[0]
        if wert is not None and wert > 0:
            wert -= _andere(con, g, kat, datum)
            if q.startswith(REST):
                wert -= _serien(con, g, kat, datum)
    if wert is None:
        return g["betrag"] or None
    if wert < 0.005:
        return None
    # Richtung: ein auf 0 gesetzter Eintrag (Betrag 0) gilt als Ausgabe
    return round(math.copysign(wert, g["betrag"] or -1.0), 2)


def nachziehen(con):
    """Gespeicherte Beträge verknüpfter Einträge auf den Wert ihres nächsten Termins setzen."""
    con.execute(DDL)
    n = 0
    for g in con.execute("SELECT g.* FROM geplant g JOIN geplant_plan p ON p.geplant_id=g.id").fetchall():
        neu = betrag_fuer(con, g, dt.date.fromisoformat(g["datum"][:10]))
        neu = 0.0 if neu is None else neu
        if abs(neu - g["betrag"]) > 0.004:
            con.execute("UPDATE geplant SET betrag=? WHERE id=?", (neu, g["id"]))
            n += 1
    con.commit()
    return n


def _quelle_aus(con, g, angabe):
    """Eingabe („Kategorie“, „rest:Kategorie“, „zeile:12“) prüfen und in die gespeicherte Form bringen."""
    angabe = str(angabe).strip()
    if angabe.startswith(ZEILE):
        nummern, _ = _zeilen(angabe[len(ZEILE):])
        for nr in nummern:
            if not con.execute("SELECT 1 FROM fach_werte WHERE zeile_id=?", (nr,)).fetchone():
                raise ValueError(f"Unbekannte Tabellenzeile: {nr}")
        return angabe
    if angabe.startswith(TABELLE):
        if not con.execute("SELECT 1 FROM fach_zeilen WHERE tabelle_id=?", (angabe[len(TABELLE):],)).fetchone():
            raise ValueError(f"Unbekannte Fachtabelle: {angabe[len(TABELLE):]}")
        return angabe
    vor = REST if angabe.startswith(REST) else ""
    name = angabe[len(vor):]
    k = con.execute("SELECT id FROM kategorien WHERE id=? OR name=?", (name, name)).fetchone()
    if not k:
        raise ValueError(f"Unbekannte Kategorie: {name}")
    if g["wiederholung"] != 1:
        raise ValueError("Nur monatliche Einträge können dem Plan einer Kategorie folgen")
    andere = con.execute("""SELECT g.id FROM geplant_plan p JOIN geplant g ON g.id=p.geplant_id
                            WHERE p.kategorie_id IN (?, ?) AND g.konto_id=? AND g.id<>?""",
                         (k[0], REST + k[0], g["konto_id"], g["id"])).fetchone()
    if andere:
        raise ValueError(f"Die Kategorie ist schon mit Eintrag {andere[0]} verknüpft (Betrag zählte doppelt)")
    return vor + k[0]


def verknuepfen(con, id, kategorie=None):
    """Eintrag mit einer Quelle verknüpfen (siehe Modultext); leer = Verknüpfung lösen."""
    con.execute(DDL)
    g = con.execute("SELECT * FROM geplant WHERE id=?", (int(id),)).fetchone()
    if not g:
        raise ValueError(f"Eintrag {id} existiert nicht (mehr)")
    if kategorie in (None, ""):
        con.execute("DELETE FROM geplant_plan WHERE geplant_id=?", (g["id"],))
        con.commit()
        return {"id": g["id"], "kategorie": None, "betrag": g["betrag"]}
    quelle = _quelle_aus(con, g, kategorie)
    con.execute("INSERT OR REPLACE INTO geplant_plan VALUES (?,?)", (g["id"], quelle))
    nachziehen(con)
    b = con.execute("SELECT betrag FROM geplant WHERE id=?", (g["id"],)).fetchone()[0]
    return {"id": g["id"], "kategorie": quelle, "betrag": b}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
