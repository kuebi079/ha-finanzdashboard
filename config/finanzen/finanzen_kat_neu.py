"""Finanzen: sichtbare Kategorien (Unterkategorien) auf Hauptkategorien im Hintergrund abbilden.

Ablage in HA: /config/finanzen/finanzen_kat_neu.py   (Dienst: pyscript.finanzen_kat_einrichten)

Idee: buchungen.kategorie_id bleibt die HAUPTKATEGORIE. Plan, E&A, Fachtabellen, Wochen, Simulator und Statistik
rechnen damit wie bisher. Neu ist buchungen.anzeige_id = die vom Nutzer gewählte, verständliche Kategorie
(leer = es gilt die Hauptkategorie). kategorien.haupt_id sagt, zu welcher Hauptkategorie eine sichtbare Kategorie
gehört; kategorien.auswahl=1 heißt „steht in der Auswahlliste“, 0 = erst nach „Weitere anzeigen …“.

einrichten() ist idempotent. nur_pruefen=True schreibt nichts und liefert, was geändert würde.
Bestehende Buchungen einer Kategorie, die zur sichtbaren Kategorie wird, werden nur ab AB_DATUM umgestellt;
vergangene Monate bleiben unverändert.

Anpassen: UNTERKATEGORIEN (eigene Kategorien), HINTEN (Kategorien unter „Weitere“), HAENDLER_REGELN.
"""
import importlib.util
import os
import sqlite3

AB_DATUM = "2026-12-01"

# (id, Name, Hauptkategorie-id). Die Hauptkategorie muss es schon geben; die sichtbare Kategorie wird bei Bedarf
# angelegt (gleiche Gruppe wie die Hauptkategorie) oder, wenn es sie schon gibt, zur Unterkategorie gemacht.
# Beispiel:  ("shopping", "Shopping", "persoenliches_budget"),
UNTERKATEGORIEN = []
# Kein eigener Plan mehr ab (Jahr, Monat), z. B. {"videoverleih": (2026, 12)}: der Betrag gehört zur Hauptkategorie
PLAN_ENDET = {}
# Kategorien unter „Weitere“ (auswahl=0): nur Hintergrund (Plan, Fachtabellen, feste Zuordnung) oder selten gewählt
HINTEN = ()
# (Muster, Name der Kategorie) für unkategorisierte Bankumsätze. Reihenfolge = Vorrang. Beispiel: ("ebay", "Shopping")
HAENDLER_REGELN = []
# Pauschalregeln auf Zahlungsdienste, die beim Anlegen der Händlerregeln aus der Tabelle zuordnung entfernt werden
# (PayPal, Klarna & Co. sind nur der Zahlungsweg: kategorisiert wird nach dem Kauf)
ZAHLUNGSDIENSTE = ("paypal (europe)", "american express", "klarna bank")


class KatFehler(ValueError):
    pass


def _spalten(con, tabelle):
    return [r[1] for r in con.execute(f"PRAGMA table_info({tabelle})")]


def _lade(datei, name):
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), datei)
    spec = importlib.util.spec_from_file_location(name, pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def einrichten(con, nur_pruefen=False):
    bericht = {"spalten": [], "neu": [], "umgestellt": {}, "plan_geloescht": {}, "fehlt": []}
    if "haupt_id" not in _spalten(con, "kategorien"):
        bericht["spalten"].append("kategorien.haupt_id")
    if "auswahl" not in _spalten(con, "kategorien"):
        bericht["spalten"].append("kategorien.auswahl")
    if "anzeige_id" not in _spalten(con, "buchungen"):
        bericht["spalten"].append("buchungen.anzeige_id")
    vorhanden = {r["id"]: dict(r) for r in con.execute("SELECT * FROM kategorien")}
    for kid, name, haupt in UNTERKATEGORIEN:
        if haupt not in vorhanden:
            bericht["fehlt"].append(f"{kid}: Hauptkategorie {haupt} fehlt")
            continue
        if kid not in vorhanden:
            bericht["neu"].append(kid)
            continue
        n = con.execute("SELECT COUNT(*) FROM buchungen WHERE kategorie_id=? AND datum>=?",
                        (kid, AB_DATUM)).fetchone()[0]
        if n:
            bericht["umgestellt"][kid] = n
        if kid in PLAN_ENDET:
            j, m = PLAN_ENDET[kid]
            p = con.execute("SELECT COUNT(*) FROM plan WHERE kategorie_id=? AND (jahr>? OR (jahr=? AND monat>=?))",
                            (kid, j, j, m)).fetchone()[0]
            if p:
                bericht["plan_geloescht"][kid] = p
    if nur_pruefen or bericht["fehlt"]:
        return bericht
    if "haupt_id" not in _spalten(con, "kategorien"):
        con.execute("ALTER TABLE kategorien ADD COLUMN haupt_id TEXT")
    if "auswahl" not in _spalten(con, "kategorien"):
        con.execute("ALTER TABLE kategorien ADD COLUMN auswahl INTEGER NOT NULL DEFAULT 1")
    if "anzeige_id" not in _spalten(con, "buchungen"):
        con.execute("ALTER TABLE buchungen ADD COLUMN anzeige_id TEXT")
    sort = (con.execute("SELECT COALESCE(MAX(sortierung),0) FROM kategorien").fetchone()[0] or 0)
    for kid, name, haupt in UNTERKATEGORIEN:
        if kid not in vorhanden:
            sort += 1
            con.execute("INSERT INTO kategorien (id, name, gruppe, sortierung, aktiv, haupt_id, auswahl) "
                        "VALUES (?,?,?,?,1,?,1)", (kid, name, vorhanden[haupt]["gruppe"], sort, haupt))
        else:
            con.execute("UPDATE kategorien SET haupt_id=?, aktiv=1 WHERE id=?", (haupt, kid))
            con.execute("UPDATE buchungen SET anzeige_id=?, kategorie_id=? WHERE kategorie_id=? AND datum>=?",
                        (kid, haupt, kid, AB_DATUM))
            if con.execute("SELECT 1 FROM sqlite_master WHERE name='geplant'").fetchone():
                con.execute("UPDATE geplant SET kategorie_id=? WHERE kategorie_id=?", (haupt, kid))
            if kid in PLAN_ENDET:
                j, m = PLAN_ENDET[kid]
                con.execute("DELETE FROM plan WHERE kategorie_id=? AND (jahr>? OR (jahr=? AND monat>=?))",
                            (kid, j, j, m))
    con.commit()
    return bericht


def haupt_von(con, kategorie_id):
    """(Hauptkategorie, Anzeige-Kategorie) zu einer gewählten Kategorie; Anzeige = None, wenn sie selbst Haupt ist."""
    if not kategorie_id:
        return None, None
    if "haupt_id" not in _spalten(con, "kategorien"):
        return kategorie_id, None
    r = con.execute("SELECT haupt_id FROM kategorien WHERE id=?", (kategorie_id,)).fetchone()
    if r and r[0]:
        return r[0], kategorie_id
    return kategorie_id, None


def lesen(con, ids):
    """Zum Prüfen: Haupt- und Anzeige-Kategorie einiger Buchungen (nur lesen)."""
    if "anzeige_id" not in _spalten(con, "buchungen"):
        return {"fehler": "buchungen.anzeige_id fehlt"}
    return {int(i): dict(r) for i in ids for r in con.execute(
        "SELECT kategorie_id, anzeige_id, kategorie_quelle FROM buchungen WHERE id=?", (int(i),))}


def regel_mit_betrag(con, muster, kategorie_id, betrag, anzeige_id=None, prioritaet=-100):
    """Regel, die nur bei diesem Betrag (± 0,005) greift, optional mit eigener sichtbarer Kategorie.
    Beispiel: zwei Verträge desselben Anbieters, die verschiedenen Personen gehören. Ergänzt regeln um betrag/anzeige_id."""
    cols = _spalten(con, "regeln")
    if "betrag" not in cols:
        con.execute("ALTER TABLE regeln ADD COLUMN betrag REAL")
    if "anzeige_id" not in cols:
        con.execute("ALTER TABLE regeln ADD COLUMN anzeige_id TEXT")
    if con.execute("SELECT 1 FROM regeln WHERE lower(muster)=lower(?) AND betrag=?", (muster, betrag)).fetchone():
        return False
    con.execute("INSERT INTO regeln (muster, feld, kategorie_id, prioritaet, betrag, anzeige_id) "
                "VALUES (?, 'beide', ?, ?, ?, ?)", (muster, kategorie_id, prioritaet, betrag, anzeige_id))
    con.commit()
    return True


def haendlerregeln(con, nur_pruefen=True):
    """Händlerregeln (HAENDLER_REGELN) prüfen bzw. anlegen. Prüfen: je Muster Treffer in den Bankumsätzen und wie
    viele davon noch offen sind. Anlegen: Priorität 500 (hinter bestehenden Regeln), danach regeln_anwenden."""
    namen = {r["name"].lower(): r["id"] for r in con.execute("SELECT id, name FROM kategorien")}
    bericht = {"regeln": [], "fehlt": [], "zuordnung_entfernt": 0, "angewendet": None}
    vorhanden = {(r["muster"].lower(), r["feld"]) for r in con.execute("SELECT muster, feld FROM regeln")}
    anz = "anzeige_id" if "anzeige_id" in _spalten(con, "buchungen") else "NULL"
    for muster, kat in HAENDLER_REGELN:
        kid = namen.get(kat.lower())
        if not kid:
            bericht["fehlt"].append(f"{muster}: Kategorie {kat}")
            continue
        like = f"%{muster.lower()}%"
        zeilen = con.execute(
            f"SELECT id, kategorie_id, {anz} AS anzeige FROM buchungen WHERE quelle='bank' "
            "AND (lower(gegenpartei) LIKE ? OR lower(verwendungszweck) LIKE ?)", (like, like)).fetchall()
        eintrag = {"muster": muster, "kategorie": kat, "treffer": len(zeilen),
                   "offen": sum(1 for z in zeilen if z["kategorie_id"] is None),
                   "schon_da": (muster.lower(), "beide") in vorhanden}
        bericht["regeln"].append(eintrag)
        if not nur_pruefen and not eintrag["schon_da"]:
            con.execute("INSERT INTO regeln (muster, feld, kategorie_id, prioritaet) VALUES (?,?,?,500)",
                        (muster, "beide", kid))
    if not nur_pruefen:
        try:
            for m in ZAHLUNGSDIENSTE:
                bericht["zuordnung_entfernt"] += con.execute(
                    "DELETE FROM zuordnung WHERE lower(muster)=?", (m,)).rowcount
        except sqlite3.OperationalError:    # Tabelle zuordnung gibt es nicht (Zuordnungsmodul nicht genutzt)
            pass
        con.commit()
        bericht["angewendet"] = _lade("finanzen_regeln.py", "finanzen_regeln_kat").regeln_anwenden(con)
    return bericht


def auswahl_setzen(con, nur_pruefen=True):
    """Kurze Kernauswahl: Kategorien in HINTEN bekommen auswahl=0 („Weitere“), alle anderen auswahl=1."""
    if "auswahl" not in _spalten(con, "kategorien"):
        raise KatFehler("kategorien.auswahl fehlt (erst finanzen_kat_einrichten)")
    ids = {r[0] for r in con.execute("SELECT id FROM kategorien")}
    fehlt = [h for h in HINTEN if h not in ids]
    bericht = {"weitere": len(HINTEN) - len(fehlt), "fehlt": fehlt}
    bericht["kernauswahl"] = con.execute("SELECT COUNT(*) FROM kategorien WHERE aktiv=1").fetchone()[0] - bericht["weitere"]
    if nur_pruefen:
        return bericht
    con.execute("UPDATE kategorien SET auswahl=1")
    con.executemany("UPDATE kategorien SET auswahl=0 WHERE id=?", [(h,) for h in HINTEN if h in ids])
    con.commit()
    return bericht


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
