"""Finanzen: Jahresbudget (neues Budget zum 15. Oktober auf Basis des Vorjahres) und Notizen fürs Budget.

Ablage in HA: /config/finanzen/finanzen_budget.py
Neues Budget = Plan des Vorjahres (E&A) und alle Fach-Tabellen werden ins neue Jahr kopiert, soweit dort noch
nichts steht (nichts wird überschrieben).  Tabellen mit Fortschreibungs-Regel (z. B. kommunale Gebühren) übernehmen
den letzten Betrag des Vorjahres.  Die Änderungen für das neue Budget folgen danach gemeinsam.
"""
import datetime as dt
import importlib.util
import os
import sqlite3


class BudgetFehler(ValueError):
    pass


def _modul(name):
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), name + ".py")
    spec = importlib.util.spec_from_file_location(name + "_budget", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


DDL = """
CREATE TABLE IF NOT EXISTS budget_notizen (
    id INTEGER PRIMARY KEY AUTOINCREMENT, zeit TEXT NOT NULL, text TEXT NOT NULL,
    erledigt INTEGER NOT NULL DEFAULT 0, erledigt_am TEXT);
"""


def _schema(con):
    con.executescript(DDL)
    con.commit()


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _datum(iso):
    d = dt.date.fromisoformat(iso[:10])
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


# --------------------------------------------------------------------------- Neues Budget
def pruefen_faellig(con, heute=None):
    """Ab dem 15. Oktober: gibt es für das Folgejahr noch keinen Plan, ist ein neues Budget fällig."""
    heute = heute or dt.date.today()
    if (heute.month, heute.day) < (10, 15):
        return {"faellig": False, "ziel": heute.year + 1}
    ziel = heute.year + 1
    n = con.execute("SELECT COUNT(*) FROM plan WHERE jahr=?", (ziel,)).fetchone()[0]
    return {"faellig": n == 0, "ziel": ziel}


def neues_budget(con, ziel=None, heute=None):
    """Budget des Jahres 'ziel' (Standard: nächstes Jahr) aus dem Vorjahr anlegen; vorhandene Werte bleiben."""
    _schema(con)
    heute = heute or dt.date.today()
    ziel = int(ziel) if ziel not in (None, "") else heute.year + 1
    basis = ziel - 1
    if not con.execute("SELECT 1 FROM plan WHERE jahr=?", (basis,)).fetchone():
        raise BudgetFehler(f"Für {basis} gibt es keinen Plan, auf dem das Budget {ziel} aufbauen könnte")
    fa = _modul("finanzen_fach")
    fa._schema(con)
    jetzt = _jetzt()
    cur = con.execute(
        """INSERT OR IGNORE INTO plan (jahr, monat, kategorie_id, betrag, quelle, geaendert_am)
           SELECT ?, monat, kategorie_id, betrag, 'fortschreibung', ? FROM plan WHERE jahr=?""",
        (ziel, jetzt, basis))
    plan_neu = cur.rowcount
    pos, tabellen = 0, []
    for tid, titel in con.execute("SELECT id, titel FROM fach_tabellen ORDER BY sortierung").fetchall():
        modus = "letzter" if tid in fa.FORTSCHREIBEN else "monate"
        n = 0
        for (zid,) in con.execute("SELECT id FROM fach_zeilen WHERE tabelle_id=? AND aktiv=1", (tid,)).fetchall():
            hat = con.execute("SELECT 1 FROM fach_werte WHERE zeile_id=? AND jahr=?", (zid, ziel)).fetchone()
            quelle = con.execute("SELECT 1 FROM fach_werte WHERE zeile_id=? AND jahr=?", (zid, basis)).fetchone()
            if not hat and quelle:
                n += fa._kopiere_zeile(con, zid, basis, ziel, modus)
        if n:
            tabellen.append(titel)
            pos += n
    kern = _modul("finanzen_kern")
    kern._protokoll(con, "budget_neu", "plan", str(ziel), None, {"plan": plan_neu, "positionen": pos})
    con.commit()
    return {"ziel": ziel, "basis": basis, "plan_werte": plan_neu, "positionen": pos, "tabellen": tabellen}


# --------------------------------------------------------------------------- Notizen
def notiz_neu(con, text):
    _schema(con)
    text = " ".join((text or "").split())
    if len(text) < 3:
        raise BudgetFehler("Bitte eine Notiz eintragen")
    con.execute("INSERT INTO budget_notizen (zeit, text) VALUES (?,?)", (_jetzt(), text))
    con.commit()
    return {"text": text}


def notiz_erledigt(con, id, erledigt=True):
    _schema(con)
    con.execute("UPDATE budget_notizen SET erledigt=?, erledigt_am=? WHERE id=?",
                (1 if erledigt else 0, _jetzt() if erledigt else None, int(id)))
    con.commit()
    return {"id": int(id)}


def notizen(con):
    """Seiten für die Tabellenkarte: offene und erledigte Notizen."""
    _schema(con)
    seiten = []
    for tab, wert, hinweis in (
            ("Offen", 0, "Änderungen fürs neue Budget (jedes Jahr zum 15. Oktober). Mit „✓“ abhaken, wenn sie umgesetzt sind."),
            ("Erledigt", 1, "Bereits umgesetzte Notizen. Mit „↺“ wieder öffnen.")):
        zeilen = []
        for r in con.execute("SELECT id, zeit, text, erledigt_am FROM budget_notizen WHERE erledigt=? ORDER BY id DESC LIMIT 100", (wert,)):
            zeilen.append({"datum": _datum(r["zeit"]), "text": r["text"], "kopie": True,
                           "_key": {"id": r["id"], "erledigt": not wert}})
        seiten.append({"tab": f"{tab} ({len(zeilen)})", "titel": "Notizen fürs neue Budget" if wert == 0 else "Erledigte Notizen",
                       "hinweis": hinweis if zeilen else "Keine Einträge.",
                       "spalten": [{"k": "datum", "t": "Datum", "w": "name", "fmt": "text",
                                    "aktion": {"label": "✓" if wert == 0 else "↺", "dienst": "pyscript.finanzen_notiz_erledigt"}},
                                   {"k": "text", "t": "Notiz", "w": "100%", "fmt": "text"}],
                       "dienst": "pyscript.finanzen_notiz_erledigt", "zeilen": zeilen})
    offen = con.execute("SELECT COUNT(*) FROM budget_notizen WHERE erledigt=0").fetchone()[0]
    liste = [r[0] for r in con.execute("SELECT text FROM budget_notizen WHERE erledigt=0 ORDER BY id")]
    return {"seiten": seiten, "offen": offen, "liste": liste, "berechnet": _jetzt()}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
