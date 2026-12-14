"""Finanzen: Zuordnung der durchlaufenden Umbuchungen (Giro -> GK, Hauskonto, Rückstellungen, Sparen) zu Plankategorien.

Ablage: /config/finanzen/finanzen_zuordnung.py   (geladen von pyscript/finanzen_zuordnung.py)
Regeln stehen in der Tabelle `zuordnung` (Konto, Namensmuster der Gegenpartei, Betrag oder Betragsliste, Vorzeichen,
Kategorie, Ziel). Es werden nur Bankumsätze ohne manuell gesetzte Kategorie angefasst.
"""
import datetime as dt
import sqlite3

GIRO = "giro"
# ANPASSEN: Namensmuster (Kleinbuchstaben) der Gegenpartei bei Überweisungen von den eigenen Konten / Personen
EIGENE = "max mustermann"          # dein Name, wie er in den Umsätzen steht
PARTNER = "erika mustermann"       # z. B. Partnerin (Gemeinschaftskonto-Überweisungen)

NEUE_KATEGORIEN = []
# Zusammenführen: (alte Kategorie, aufnehmende Kategorie) – die alte wird ausgeblendet (aktiv=0)
ZUSAMMENFUEHREN = []
AUSGLEICH = ("ausgleich", "Ausgleich", 991)  # verhält sich wie Umbuchung (gleiche Gruppe)

# (Muster in der Gegenpartei, Vorzeichen -1/+1, [Beträge] oder None, Kategorie, Ziel, Hinweis)
# Beispiele: Überweisungen vom Girokonto, die als Umlage / Rückstellung / Sparen gelten.
REGELN = [
    (PARTNER, -1, [1000], "Miete (GK)", "Gemeinschaftskonto", "Miete"),
    (EIGENE, -1, [150], "Rückstellungen sonstige Ausgaben", "Meine Rückstellungen", "Beispiel: Monatsrate"),
    (EIGENE, -1, [200], "Sparen + Anlegen", "Notgroschen", "Beispiel: Sparrate"),
    # Zahlungsdienste (PayPal, Klarna, Kreditkarten) bekommen keine Pauschalregel: Sie sind nur der Weg,
    # kategorisiert wird nach dem Kauf (siehe finanzen_kat_neu.HAENDLER_REGELN).
]
# Ausgleiche von Auslagen (reine Durchläufer): (Namensmuster, Vorzeichen oder None)
DURCHLAEUFER = [(PARTNER, None)]
DURCHLAEUFER_MAX = 200.0


class ZuordnungFehler(ValueError):
    pass


def _schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS zuordnung (
        id INTEGER PRIMARY KEY AUTOINCREMENT, konto_id TEXT NOT NULL, muster TEXT NOT NULL, vorzeichen INTEGER NOT NULL,
        betraege TEXT, kategorie_id TEXT NOT NULL, ziel TEXT, hinweis TEXT)""")
    con.commit()


def _kat(con, name):
    r = con.execute("SELECT id FROM kategorien WHERE lower(name)=lower(?) OR id=?", (name, name)).fetchone()
    if not r:
        raise ZuordnungFehler(f"Kategorie nicht gefunden: {name}")
    return r[0]


def einrichten(con):
    """Neue Kategorien und Standardregeln anlegen (idempotent)."""
    _schema(con)
    for kid, name, gruppe, sort in NEUE_KATEGORIEN:
        con.execute("INSERT OR IGNORE INTO kategorien (id, name, gruppe, sortierung) VALUES (?,?,?,?)",
                    (kid, name, gruppe, sort))
    if not con.execute("SELECT 1 FROM kategorien WHERE id=?", (AUSGLEICH[0],)).fetchone():
        umb = con.execute("SELECT gruppe, ziel_konto, quell_reiter FROM kategorien WHERE lower(name)='umbuchung'").fetchone()
        con.execute("INSERT INTO kategorien (id, name, gruppe, ziel_konto, quell_reiter, sortierung) VALUES (?,?,?,?,?,?)",
                    (AUSGLEICH[0], AUSGLEICH[1], umb[0] if umb else None, umb[1] if umb else None,
                     umb[2] if umb else None, AUSGLEICH[2]))
    con.execute("DELETE FROM zuordnung WHERE hinweis LIKE '%#std'")
    for muster, vz, betraege, kat, ziel, hinweis in REGELN:
        con.execute(
            "INSERT INTO zuordnung (konto_id, muster, vorzeichen, betraege, kategorie_id, ziel, hinweis) "
            "VALUES (?,?,?,?,?,?,?)",
            (GIRO, muster, vz, ",".join(str(b) for b in betraege) if betraege else None, _kat(con, kat), ziel,
             (hinweis + " #std").strip()))
    zusammengefuehrt = _zusammenfuehren(con)
    con.commit()
    return {"regeln": len(REGELN), "zusammengefuehrt": zusammengefuehrt}


def _zusammenfuehren(con):
    """Alte Kategorien in die aufnehmende übernehmen (Buchungen, Regeln, Serien, Plan) und ausblenden."""
    tabellen = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name<>'kategorien'")]
    mit_spalte = [t for t in tabellen
                  if any(c[1] == "kategorie_id" for c in con.execute(f"PRAGMA table_info('{t}')"))]
    bewegt = 0
    for alt, neu_name in ZUSAMMENFUEHREN:
        if not con.execute("SELECT 1 FROM kategorien WHERE id=?", (alt,)).fetchone():
            continue
        neu = _kat(con, neu_name)
        for t in mit_spalte:
            cur = con.execute(f"UPDATE OR IGNORE {t} SET kategorie_id=? WHERE kategorie_id=?", (neu, alt))
            bewegt += cur.rowcount
            con.execute(f"DELETE FROM {t} WHERE kategorie_id=?", (alt,)) if t in ("plan", "detail") else None
        con.execute("UPDATE kategorien SET aktiv=0 WHERE id=?", (alt,))
    return bewegt


def anwenden(con):
    """Kategorien der Giro-Umbuchungen nach den Regeln setzen. Gibt Anzahl geänderter Buchungen zurück."""
    _schema(con)
    jetzt = dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")
    umb = _kat(con, "Umbuchung")
    regeln = con.execute("SELECT * FROM zuordnung WHERE konto_id=?", (GIRO,)).fetchall()
    geaendert = {}
    zeilen = con.execute(
        "SELECT id, datum, betrag, gegenpartei, verwendungszweck, kategorie_id, kategorie_quelle FROM buchungen "
        "WHERE konto_id=? AND quelle='bank' AND COALESCE(kategorie_quelle,'') <> 'manuell' ORDER BY datum, id",
        (GIRO,)).fetchall()
    mit_anzeige = any(c[1] == "anzeige_id" for c in con.execute("PRAGMA table_info(buchungen)"))
    for b in zeilen:
        partei = (b["gegenpartei"] or "").lower()
        ziel_kat = None
        for r in regeln:
            if r["muster"] not in partei:
                continue
            if (b["betrag"] < 0) != (r["vorzeichen"] < 0):
                continue
            liste = [float(x) for x in r["betraege"].split(",")] if r["betraege"] else None
            if liste is not None and not any(abs(abs(b["betrag"]) - x) < 0.006 for x in liste):
                continue
            ziel_kat = r["kategorie_id"]
            break
        if ziel_kat is None:
            for muster, vz in DURCHLAEUFER:
                if muster in partei and (vz is None or (b["betrag"] > 0) == (vz > 0)) \
                        and abs(b["betrag"]) <= DURCHLAEUFER_MAX:
                    ziel_kat = umb
                    break
        if ziel_kat is None or ziel_kat == b["kategorie_id"]:
            continue
        con.execute("UPDATE buchungen SET kategorie_id=?, kategorie_quelle='zuordnung', geaendert_am=? WHERE id=?",
                    (ziel_kat, jetzt, b["id"]))
        if mit_anzeige:                  # die Zuordnung gilt für die Hauptkategorie: eine frühere Anzeige fällt weg
            con.execute("UPDATE buchungen SET anzeige_id=NULL WHERE id=?", (b["id"],))
        geaendert[ziel_kat] = geaendert.get(ziel_kat, 0) + 1
    con.commit()
    return {"geaendert": sum(geaendert.values()), "nach_kategorie": geaendert}


GRUPPEN_AUSWAHL = {
    "Variable Ausgaben": "variabel", "Fixkosten": "fixkosten", "Sparen & Anlegen": "sparen",
    "Rückstellung": "rueckstellung", "Umlage Gemeinschaftskonto": "gk_umlage", "Kredit": "kredit",
    "Erstattung": "erstattung", "Einnahme": "einnahme", "Umbuchung (nicht im Budget)": "umbuchung",
}


def kategorie_anlegen(con, name, gruppe):
    """Eigene Kategorie anlegen. Rückgabe: id und Name (Name = Eintrag in den Auswahllisten)."""
    import re
    name = (name or "").strip()
    if len(name) < 2:
        raise ZuordnungFehler("Bitte einen Namen für die neue Kategorie eintragen")
    g = GRUPPEN_AUSWAHL.get(gruppe, gruppe)
    if g not in GRUPPEN_AUSWAHL.values():
        raise ZuordnungFehler(f"Unbekannte Gruppe: {gruppe}")
    if con.execute("SELECT 1 FROM kategorien WHERE lower(name)=lower(?)", (name,)).fetchone():
        raise ZuordnungFehler(f"Die Kategorie „{name}“ gibt es schon")
    basis = re.sub(r"[^a-z0-9]+", "_", name.lower().replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
                   .replace("ß", "ss")).strip("_")[:50] or "kategorie"
    kid, n = basis, 2
    while con.execute("SELECT 1 FROM kategorien WHERE id=?", (kid,)).fetchone():
        kid, n = f"{basis}_{n}", n + 1
    sort = (con.execute("SELECT COALESCE(MAX(sortierung),0) FROM kategorien").fetchone()[0] or 0) + 1
    con.execute("INSERT INTO kategorien (id, name, gruppe, sortierung, aktiv) VALUES (?,?,?,?,1)", (kid, name, g, sort))
    con.commit()
    return {"id": kid, "name": name, "gruppe": g}


def regel_hinzufuegen(con, muster, vorzeichen, betrag, kategorie, ziel=""):
    """Eigene Zuordnung ergänzen (Muster in der Gegenpartei, Betrag optional)."""
    _schema(con)
    muster = (muster or "").strip().lower()
    if len(muster) < 3:
        raise ZuordnungFehler("Das Muster muss mindestens 3 Zeichen haben")
    con.execute(
        "INSERT INTO zuordnung (konto_id, muster, vorzeichen, betraege, kategorie_id, ziel, hinweis) "
        "VALUES (?,?,?,?,?,?,'eigene Regel')",
        (GIRO, muster, -1 if int(vorzeichen) < 0 else 1, str(betrag) if betrag else None, _kat(con, kategorie), ziel))
    con.commit()
    return anwenden(con)


def uebersicht(con):
    _schema(con)
    return [dict(r) for r in con.execute(
        """SELECT z.id, z.muster, z.vorzeichen, z.betraege, k.name AS kategorie, z.ziel
           FROM zuordnung z JOIN kategorien k ON k.id=z.kategorie_id ORDER BY z.id""")]


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
