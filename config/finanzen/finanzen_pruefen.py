"""Finanzen: Umsätze prüfen und kategorisieren (Sensor sensor.finanzen_pruefen, Dienst finanzen_pruefen_zuordnen).

Ablage in HA: /config/finanzen/finanzen_pruefen.py
Seiten: "Zu prüfen" (Bankumsätze ohne Kategorie), "Geprüft" (von Hand zugeordnet), "Automatisch" (per Regel/Zuordnung).
Die Kategorie wird über finanzen_kern.buchung_aendern gesetzt (gleiche Wirkung wie "Buchung korrigieren").
"""
import datetime as dt
import importlib.util
import os
import re
import sqlite3


class PruefFehler(ValueError):
    pass


def _kern():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_kern.py")
    spec = importlib.util.spec_from_file_location("finanzen_kern_pruefen", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _zweck(text):
    t = text or ""
    m = re.search(r"remittanceinformation:(.*)$", t, re.S)
    if m:
        t = m.group(1)
    return re.sub(r"\s+", " ", t).strip()[:90]


def _datum(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


# ANPASSEN: eigene Namen auf dem Konto (gleiches Muster wie EIGENER_NAME in finanzen_bank.py)
EIGENER_NAME = re.compile(r"mustermann|\bmuster\b", re.I)


def konten_namen(con):
    """Endung der Gegen-IBAN -> Name des eigenen Kontos (leer, wenn die Einrichtung noch fehlt)."""
    try:
        return {r[0]: r[1] for r in con.execute("SELECT ende, name FROM eigene_konten")}
    except sqlite3.Error:
        return {}


def hat_gegenkonto(con):
    return any(r[1] == "gegen_ende" for r in con.execute("PRAGMA table_info(buchungen)"))


def anzeige_name(gegenpartei, ende, namen):
    """Eigenes Konto statt eigenem Namen; unbekannte Endung wird mit angezeigt, damit man sie benennen kann."""
    name = gegenpartei or ""
    if ende and ende in namen:
        return "→ " + namen[ende]
    if ende and EIGENER_NAME.search(name):
        return f"{name} (…{ende})"
    return name


def _zeilen(con, where, limit):
    out = []
    namen = konten_namen(con)
    ende = "b.gegen_ende" if hat_gegenkonto(con) else "NULL"
    anz = "b.anzeige_id" if any(c[1] == "anzeige_id" for c in con.execute("PRAGMA table_info(buchungen)")) else "NULL"
    for r in con.execute(
            f"""SELECT b.id, b.datum, k.name AS konto, b.betrag, b.gegenpartei, b.verwendungszweck, b.kategorie_id,
                       {anz} AS anzeige, {ende} AS ende
                FROM buchungen b JOIN konten k ON k.id=b.konto_id WHERE {where}
                ORDER BY b.datum DESC, b.id DESC LIMIT ?""", (limit,)):
        out.append({"datum": _datum(r["datum"]), "konto": r["konto"], "name": anzeige_name(r["gegenpartei"], r["ende"], namen),
                    "zweck": _zweck(r["verwendungszweck"]), "betrag": r["betrag"], "kat": r["anzeige"] or r["kategorie_id"] or "",
                    "_key": {"buchung_id": r["id"]}, "_c": "diff"})
    return out


def _anzahl(con, where):
    return con.execute(f"SELECT COUNT(*) FROM buchungen b WHERE {where}").fetchone()[0]


def uebersicht(con):
    # w=1: unter „Weitere“ (kategorien.auswahl=0); die Karte zeigt sie erst nach „Weitere anzeigen …“
    mit_auswahl = any(c[1] == "auswahl" for c in con.execute("PRAGMA table_info(kategorien)"))
    opt = sorted(({"v": r["id"], "t": r["name"], **({"w": 1} if mit_auswahl and r["auswahl"] == 0 else {})}
                  for r in con.execute(f"SELECT id, name{', auswahl' if mit_auswahl else ''} FROM kategorien WHERE aktiv=1")),
        key=lambda o: o["t"].lower().translate(str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})))
    spalten = [
        {"k": "datum", "t": "Datum", "w": "name", "fmt": "text"},
        {"k": "konto", "t": "Konto", "w": "10%", "fmt": "text", "txt": True},
        {"k": "name", "t": "Gegenpartei", "w": "20%", "fmt": "text", "txt": True},
        {"k": "zweck", "t": "Verwendungszweck", "w": "27%", "fmt": "text", "txt": True},
        {"k": "betrag", "t": "Betrag", "w": "9%", "fmt": "eur"},
        {"k": "kat", "t": "Kategorie", "w": "20%", "select": True, "dienst": "pyscript.finanzen_pruefen_zuordnen"}]
    seiten = []
    for tab, where, limit, hinweis in (
            ("Zu prüfen", "b.quelle='bank' AND b.kategorie_id IS NULL", 600,
             "Kategorie wählen: Der Umsatz verschwindet aus dieser Liste. Mit dem Haken oben bekommen alle offenen Umsätze "
             "derselben Gegenpartei (gleiche Richtung) dieselbe Kategorie."),
            ("Geprüft", "b.quelle='bank' AND b.kategorie_id IS NOT NULL AND b.kategorie_quelle='manuell'", 200,
             "Von dir zugeordnet (die letzten 200). Kategorie ändern oder auf „– wählen –“ stellen, dann steht der Umsatz wieder unter „Zu prüfen“."),
            ("Automatisch", "b.quelle='bank' AND b.kategorie_id IS NOT NULL AND COALESCE(b.kategorie_quelle,'')<>'manuell'", 200,
             "Per Regel oder Zuordnung gesetzt (die letzten 200). Zum Gegenprüfen; eine Änderung zählt danach als „geprüft“. "
             "„→ Konto“ heißt: Überweisung zwischen eigenen Konten.")):
        n = _anzahl(con, where)
        seiten.append({"tab": f"{tab} ({n})", "titel": f"{tab}: {n} Umsätze", "hinweis": hinweis, "spalten": spalten,
                       "optionen": opt, "zeilen": _zeilen(con, where, limit), "dienst": "pyscript.finanzen_pruefen_zuordnen"})
    return {"seiten": seiten, "offen": _anzahl(con, "b.quelle='bank' AND b.kategorie_id IS NULL"),
            "berechnet": dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")}


def zuordnen(con, buchung_id, kategorie, gleiche=False):
    """Kategorie setzen (leer = zurück auf "zu prüfen"); optional für alle offenen Umsätze derselben Gegenpartei."""
    k = _kern()
    b = con.execute("SELECT gegenpartei, betrag FROM buchungen WHERE id=?", (int(buchung_id),)).fetchone()
    if not b:
        raise PruefFehler(f"Buchung {buchung_id} existiert nicht")
    ids = [int(buchung_id)]
    if gleiche in (True, "true", "True", 1) and kategorie and b["gegenpartei"]:
        ids += [r[0] for r in con.execute(
            """SELECT id FROM buchungen WHERE quelle='bank' AND kategorie_id IS NULL AND gegenpartei=?
               AND (betrag<0)=(?<0) AND id<>?""", (b["gegenpartei"], b["betrag"], int(buchung_id)))]
    for i in ids:
        k.buchung_aendern(con, i, kategorie=kategorie or "")
    return {"n": len(ids)}


def kategorie_gruppe_setzen(con, kategorie, gruppe):
    """Kategorie in eine andere Budget-Gruppe verschieben (mit Eintrag im Protokoll)."""
    k = _kern()
    kat = k._kategorie_id_aus_name(con, kategorie)
    if not kat:
        raise PruefFehler("Kategorie fehlt")
    if gruppe not in k.GRUPPEN_NAMEN:
        raise PruefFehler(f"Unbekannte Gruppe: {gruppe} (erlaubt: {', '.join(k.GRUPPEN_NAMEN)})")
    alt = con.execute("SELECT gruppe FROM kategorien WHERE id=?", (kat,)).fetchone()
    con.execute("UPDATE kategorien SET gruppe=? WHERE id=?", (gruppe, kat))
    k._protokoll(con, "kategorie_gruppe", "kategorien", kat, alt["gruppe"], gruppe)
    con.commit()
    return {"kategorie_id": kat, "alt": alt["gruppe"], "neu": gruppe}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
