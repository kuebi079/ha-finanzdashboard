"""Finanzen: Bankumsätze nachträglich aufteilen (z. B. 80,00 € = 20,00 € Lebensmittel + 60,00 € Bargeld beim Einkauf).

Ablage in HA: /config/finanzen/finanzen_aufteilen.py   ·   Dienste: /config/pyscript/finanzen_aufteilen.py

Der Bankumsatz bleibt unverändert (Betrag, Kategorie, Gegenpartei; Import, Abgleich und Kontostand merken nichts).
Daneben stehen Hilfszeilen (quelle 'manuell' – die Tabelle erlaubt nur bank/manuell –, erkennbar an
teil_von = ID des Bankumsatzes; gleiches Konto und Datum):
  gegen  +Betrag mit der Kategorie des Ursprungs   (hebt den Ursprung auf)
  teil   −Teilbetrag mit eigener Kategorie         (je abgetrenntem Teil)
  rest   −Rest mit der Kategorie des Ursprungs
Summe aller Hilfszeilen = 0. E&A summiert nach Kategorie und rechnet so ohne Umbau richtig. Statistik und Umsatzliste
blenden Ursprung und Gegenbuchung bzw. die Hilfszeilen aus (Spalten teil_von / teil_art).
Trigger geben eine neue Kategorie des Ursprungs an Gegenbuchung und Rest weiter und sperren Betrag, Datum, Konto
und Löschen von Hilfszeilen, egal über welchen Weg; wird der Bankumsatz gelöscht, verschwinden seine Hilfszeilen mit.
Eigene Löschungen (Neu schreiben, Aufheben) melden sich vorher in aufteilung_frei an.
"""
import datetime as dt
import json
import re
import sqlite3

BARGELD_KAT = "bargeld"                      # ANPASSEN: Kategorie-ID für Bargeld
BARGELD_GEGENPARTEI = "Bargeld beim Einkauf"
TEXT_VORMERKUNG = "Bargeldauszahlung"        # wie finanzen_gegenkonto.TEXT_VORMERKUNG
VORMERKUNG_TAGE = 7                          # nur eine Vormerkung so nah am Umsatzdatum gilt als erledigt

TRIGGER = (
    # Kategorie des Ursprungs geändert (Prüfen, Zuordnung, Kategorien zusammenführen): Gegenbuchung und Rest ziehen mit
    """CREATE TRIGGER IF NOT EXISTS aufteilung_ursprung_kategorie AFTER UPDATE OF kategorie_id ON buchungen
       WHEN OLD.teil_von IS NULL AND NEW.kategorie_id IS NOT OLD.kategorie_id
       BEGIN UPDATE buchungen SET kategorie_id = NEW.kategorie_id
             WHERE teil_von = OLD.id AND teil_art IN ('gegen','rest') AND kategorie_id IS OLD.kategorie_id; END""",
    # Kategorie bleibt änderbar (Sammel-Updates beim Zusammenführen von Kategorien dürfen nicht scheitern)
    """CREATE TRIGGER IF NOT EXISTS aufteilung_zeile_sperre2 BEFORE UPDATE ON buchungen
       WHEN OLD.teil_von IS NOT NULL AND (NEW.betrag IS NOT OLD.betrag OR NEW.datum IS NOT OLD.datum
            OR NEW.konto_id IS NOT OLD.konto_id OR NEW.teil_von IS NOT OLD.teil_von OR NEW.teil_art IS NOT OLD.teil_art)
       BEGIN SELECT RAISE(ABORT, 'Teil einer Aufteilung: bitte über „Aufteilen“ ändern'); END""",
    """CREATE TRIGGER IF NOT EXISTS aufteilung_zeile_loeschsperre BEFORE DELETE ON buchungen
       WHEN OLD.teil_von IS NOT NULL AND EXISTS (SELECT 1 FROM buchungen u WHERE u.id = OLD.teil_von)
            AND NOT EXISTS (SELECT 1 FROM aufteilung_frei f WHERE f.id = OLD.teil_von)
       BEGIN SELECT RAISE(ABORT, 'Teil einer Aufteilung: bitte über „Aufteilung aufheben“ entfernen'); END""",
    """CREATE TRIGGER IF NOT EXISTS aufteilung_ursprung_geloescht AFTER DELETE ON buchungen
       WHEN OLD.teil_von IS NULL
       BEGIN DELETE FROM buchungen WHERE teil_von = OLD.id; END""",
)


class AufteilenFehler(ValueError):
    pass


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _schema(con):
    spalten = {r[1] for r in con.execute("PRAGMA table_info(buchungen)")}
    if "teil_von" not in spalten:
        con.execute("ALTER TABLE buchungen ADD COLUMN teil_von INTEGER")
    if "teil_art" not in spalten:
        con.execute("ALTER TABLE buchungen ADD COLUMN teil_art TEXT")
    con.execute("CREATE INDEX IF NOT EXISTS buchungen_teil_von ON buchungen(teil_von)")
    con.execute("CREATE TABLE IF NOT EXISTS aufteilung_frei (id INTEGER PRIMARY KEY)")
    for alt in ("aufteilung_ursprung_sperre", "aufteilung_zeile_sperre"):     # Fassung vor dem Review
        con.execute(f"DROP TRIGGER IF EXISTS {alt}")
    for t in TRIGGER:
        con.execute(t)
    # Altlast: Hilfszeilen ohne Bankumsatz (vor dem Lösch-Trigger entstanden)
    con.execute("DELETE FROM buchungen WHERE teil_von IS NOT NULL AND teil_von NOT IN (SELECT id FROM buchungen)")
    con.commit()


def _loeschen(con, bid):
    """Hilfszeilen eines Umsatzes löschen (an der Lösch-Sperre vorbei, ohne Commit); Anzahl."""
    con.execute("INSERT OR IGNORE INTO aufteilung_frei (id) VALUES (?)", (bid,))
    n = con.execute("DELETE FROM buchungen WHERE teil_von=?", (bid,)).rowcount
    con.execute("DELETE FROM aufteilung_frei WHERE id=?", (bid,))
    return n


def _cent(x):
    return int(round(abs(x) * 100))


def _betrag(wert):
    """Positiver Betrag mit höchstens zwei Nachkommastellen: 12 · 12,5 · 12.50 · 1.234,56 (mit Leerzeichen/€).
    Mehrdeutiges wie „1.234“ (Tausender oder drei Nachkommastellen?) wird abgelehnt, nicht geraten."""
    fehler = AufteilenFehler(f"Ungültiger Betrag: {wert} (positiv, höchstens zwei Nachkommastellen)")
    if isinstance(wert, bool):
        raise fehler
    if isinstance(wert, (int, float)):
        if wert != wert or wert in (float("inf"), float("-inf")) or wert < 0 or abs(round(wert, 2) - wert) > 1e-9:
            raise fehler
        b = round(float(wert), 2)
    else:
        s = re.sub(r"[\s€]", "", str(wert if wert is not None else ""))   # \s umfasst auch geschützte Leerzeichen
        if re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+,\d{1,2}", s):        # deutsch mit Tausenderpunkt: nur mit Komma eindeutig
            s = s.replace(".", "").replace(",", ".")
        elif re.fullmatch(r"\d+([.,]\d{1,2})?", s):
            s = s.replace(",", ".")
        else:
            raise fehler
        b = round(float(s), 2)
    if b < 0.01:
        raise AufteilenFehler("Der Teil muss größer als 0,00 € sein")
    return b


def _eur(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _id(buchung_id):
    """Buchungs-ID als ganze Zahl („12“, 12, 12.0, „12.0“); alles andere ist ein Fehler, nicht abgerundet."""
    fehler = AufteilenFehler(f"Ungültige Buchung: {buchung_id}")
    if isinstance(buchung_id, bool):
        raise fehler
    if isinstance(buchung_id, int):
        return buchung_id
    if isinstance(buchung_id, float):
        if buchung_id != buchung_id or not buchung_id.is_integer():
            raise fehler
        return int(buchung_id)
    s = str(buchung_id if buchung_id is not None else "").strip()
    if not re.fullmatch(r"\d+(\.0+)?", s):
        raise fehler
    return int(s.split(".")[0])


def _ursprung(con, buchung_id):
    bid = _id(buchung_id)
    u = con.execute("""SELECT b.*, c.gruppe FROM buchungen b LEFT JOIN kategorien c ON c.id=b.kategorie_id
                       WHERE b.id=?""", (bid,)).fetchone()
    if not u:
        raise AufteilenFehler(f"Buchung {bid} existiert nicht")
    if u["teil_von"] is not None or u["quelle"] != "bank":
        raise AufteilenFehler("Aufteilen geht nur bei Bankumsätzen")
    return u


def teile(con, buchung_id):
    """Teile eines aufgeteilten Umsatzes (abgetrennte in Reihenfolge, Rest zuletzt); Beträge positiv. [] = nicht aufgeteilt."""
    if not con.in_transaction:           # _schema committet: nie mitten in abtrennen/aufheben
        _schema(con)
    rows = con.execute("""SELECT b.betrag, b.kategorie_id, b.teil_art, c.name FROM buchungen b
                          LEFT JOIN kategorien c ON c.id=b.kategorie_id
                          WHERE b.teil_von=? AND b.teil_art IN ('teil','rest')
                          ORDER BY CASE b.teil_art WHEN 'teil' THEN 0 ELSE 1 END, b.id""", (_id(buchung_id),)).fetchall()
    return [{"kategorie": r["kategorie_id"], "name": r["name"] or r["kategorie_id"], "betrag": round(abs(r["betrag"]), 2),
             "rest": r["teil_art"] == "rest"} for r in rows]


def _schreiben(con, u, abgetrennt):
    """Hilfszeilen neu schreiben: Gegenbuchung, abgetrennte Teile, Rest (ohne Commit)."""
    vz = -1 if u["betrag"] < 0 else 1
    rest = (_cent(u["betrag"]) - sum(_cent(b) for _, b in abgetrennt)) / 100
    _loeschen(con, u["id"])
    jetzt = _jetzt()
    zweck = u["verwendungszweck"]          # wie der Bankumsatz: die Suche im Verwendungszweck trifft weiter

    def zeile(art, betrag, kat, gegenpartei):
        con.execute("""INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck, kategorie_id,
                           kategorie_quelle, quelle, erstellt_am, teil_von, teil_art)
                       VALUES (?,?,?,?,?,?, 'manuell', 'manuell', ?, ?, ?)""",
                    (u["datum"], u["konto_id"], round(betrag, 2), gegenpartei, zweck, kat, jetzt, u["id"], art))

    zeile("gegen", -u["betrag"], u["kategorie_id"], u["gegenpartei"])
    for kat, b in abgetrennt:
        zeile("teil", vz * b, kat, BARGELD_GEGENPARTEI if kat == BARGELD_KAT else u["gegenpartei"])
    zeile("rest", vz * rest, u["kategorie_id"], u["gegenpartei"])


def abtrennen(con, buchung_id, betrag, kategorie, heute=None):
    """Einen Teil mit eigener Kategorie abtrennen; der Rest bleibt in der Kategorie des Ursprungs."""
    _schema(con)
    con.execute("BEGIN IMMEDIATE")      # Lesen und Schreiben in einem Zug: zwei Geräte zugleich verlieren keinen Teil
    try:
        u = _ursprung(con, buchung_id)
        if not u["kategorie_id"]:
            raise AufteilenFehler("Bitte dem Umsatz zuerst eine Kategorie zuordnen")
        if u["gruppe"] == "umbuchung":
            raise AufteilenFehler("Umbuchungen lassen sich nicht aufteilen")
        kat = (con.execute("SELECT id, name, gruppe FROM kategorien WHERE id=?", (kategorie,)).fetchone()
               or con.execute("SELECT id, name, gruppe FROM kategorien WHERE name=? ORDER BY id LIMIT 1", (kategorie,)).fetchone())
        if not kat:
            raise AufteilenFehler(f"Unbekannte Kategorie: {kategorie}")
        if kat["gruppe"] == "umbuchung":
            raise AufteilenFehler("Ein Teil kann keine Umbuchung sein")
        if u["betrag"] < 0 and kat["gruppe"] == "einnahme":
            raise AufteilenFehler(f"„{kat['name']}“ ist eine Einnahme-Kategorie; eine Ausgabe lässt sich so nicht aufteilen")
        if kat["id"] == u["kategorie_id"]:
            raise AufteilenFehler(f"„{kat['name']}“ ist schon die Kategorie des Rests")
        b = _betrag(betrag)
        abgetrennt = [(t["kategorie"], t["betrag"]) for t in teile(con, u["id"]) if not t["rest"]]
        rest_c = _cent(u["betrag"]) - sum(_cent(x) for _, x in abgetrennt)
        if _cent(b) >= rest_c:
            raise AufteilenFehler(f"Der Teil muss kleiner als der Rest sein ({_eur(rest_c / 100)})")
        abgetrennt.append((kat["id"], b))
        vormerkung = False
        _schreiben(con, u, abgetrennt)
        if kat["id"] == BARGELD_KAT and u["betrag"] < 0:
            v = con.execute("""SELECT id FROM geplant WHERE konto_id=? AND text=? AND wiederholung=0 AND ABS(betrag + ?) < 0.005
                                 AND ABS(julianday(datum) - julianday(?)) <= ?
                               ORDER BY ABS(julianday(datum) - julianday(?)), id LIMIT 1""",
                            (u["konto_id"], TEXT_VORMERKUNG, b, u["datum"], VORMERKUNG_TAGE, u["datum"])).fetchone()
            if v:
                con.execute("DELETE FROM geplant WHERE id=?", (v[0],))
                vormerkung = True
        con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?, 'aufteilen', 'buchungen', ?, NULL, ?)",
                    (_jetzt(), str(u["id"]), json.dumps({"kategorie": kat["id"], "betrag": b, "vormerkung_entfernt": vormerkung},
                                                         ensure_ascii=False)))
        con.commit()
    except Exception:
        con.rollback()
        raise
    return {"id": u["id"], "teile": teile(con, u["id"]), "vormerkung_entfernt": vormerkung}


def aufheben(con, buchung_id):
    """Alle Hilfszeilen entfernen: der Umsatz zählt wieder ganz in seiner Kategorie."""
    _schema(con)
    con.execute("BEGIN IMMEDIATE")
    try:
        u = _ursprung(con, buchung_id)
        n = _loeschen(con, u["id"])
        if not n:
            raise AufteilenFehler("Der Umsatz ist nicht aufgeteilt")
        con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?, 'aufteilung_aufheben', 'buchungen', ?, NULL, ?)",
                    (_jetzt(), str(u["id"]), json.dumps({"entfernt": n})))
        con.commit()
    except Exception:
        con.rollback()
        raise
    return {"id": u["id"], "entfernt": n}


def ausfuehren(db_pfad, name, *args, **kwargs):
    if name not in ("teile", "abtrennen", "aufheben", "_schema"):
        raise ValueError(f"Unbekannte Funktion: {name}")
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
