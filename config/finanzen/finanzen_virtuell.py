"""Virtuelle Konten (Bargeld, Firmenkarte), Umbuchungen, Kassensturz und manuelle Kategorie-Änderung."""
import datetime as dt
import importlib.util
import os
import sqlite3


class VirtuellFehler(ValueError):
    pass


VIRTUELLE_TYPEN = ("bargeld", "karte")

NEUE_KATEGORIEN = [   # id, Name, Gruppe, Sortierung
    ("umbuchung", "Umbuchung", "umbuchung", 900),
    ("sonstige_ausgaben", "Sonstige Ausgaben", "variabel", 910),
    ("freizeit", "Freizeit", "variabel", 920),
]
NEUE_KONTEN = [       # id, Name, Typ, Bank, Sortierung
    ("bargeld", "Bargeld", "bargeld", None, 75),
    ("firmenkarte", "Firmenkarte", "karte", "Arbeitgeber", 76),
]

# Erste Regelrunde (Muster, Kategorie, Feld) – Beispiele, nach eigenem Bedarf ersetzen.
# Die Kategorie muss (per Name oder ID) in der Tabelle kategorien existieren, sonst wird die Regel übersprungen.
STANDARD_REGELN = [
    ("Arbeitgeber GmbH", "Gehalt", "gegenpartei"),
    ("Max Mustermann", "Umbuchung", "gegenpartei"),
    ("Erika Mustermann", "Umbuchung", "gegenpartei"),
    ("Kleingeld Plus", "Umbuchung", "gegenpartei"),
    ("AMAZON DIGITAL", "Digitalabos", "gegenpartei"),
    ("KINOPOLIS", "Freizeit", "gegenpartei"),
    ("Bargeldauszahlung", "Bargeld", "gegenpartei"),
    ("EDEKA", "Lebensmittel", "gegenpartei"),
    ("REWE", "Lebensmittel", "gegenpartei"),
    ("ALDI", "Lebensmittel", "gegenpartei"),
    ("LIEFERANDO", "Restaurants, Lieferdienste", "gegenpartei"),
    ("HUK-COBURG", "Versicherungen", "gegenpartei"),
]


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _konto(con, wert):
    r = con.execute("SELECT id, name, typ FROM konten WHERE id=? OR lower(name)=lower(?)", (wert, wert)).fetchone()
    if not r:
        raise VirtuellFehler(f"Unbekanntes Konto: {wert}")
    return r


def _kategorie(con, wert):
    if wert in (None, "", "(keine)"):
        return None
    r = con.execute("SELECT id FROM kategorien WHERE id=? OR lower(name)=lower(?)", (wert, wert)).fetchone()
    if not r:
        raise VirtuellFehler(f"Unbekannte Kategorie: {wert}")
    return r[0]


def _saldo_aktualisieren(con, konto_id, heute):
    summe = con.execute("SELECT COALESCE(SUM(betrag),0) FROM buchungen WHERE konto_id=? AND datum<=?",
                        (konto_id, heute)).fetchone()[0]
    con.execute("INSERT OR REPLACE INTO salden VALUES (?,?,?, 'manuell')", (konto_id, heute, round(summe, 2)))
    return round(summe, 2)


def kassensturz(con, konto, betrag, datum=None):
    """Gezählten Bestand eintragen; die Differenz wird als 'Sonstige Ausgaben' gebucht."""
    k = _konto(con, konto)
    if k["typ"] not in VIRTUELLE_TYPEN:
        raise VirtuellFehler(f"{k['name']} ist kein Bargeld-/Karten-Konto – dafür gibt es „Kontostand setzen“")
    try:
        gezaehlt = round(float(str(betrag).replace(",", ".")), 2)
    except ValueError:
        raise VirtuellFehler("Der Betrag ist keine Zahl")
    datum = datum or dt.date.today().isoformat()
    vorhanden = con.execute("SELECT COUNT(*) FROM buchungen WHERE konto_id=?", (k["id"],)).fetchone()[0]
    summe = con.execute("SELECT COALESCE(SUM(betrag),0) FROM buchungen WHERE konto_id=? AND datum<=?",
                        (k["id"], datum)).fetchone()[0]
    diff = round(gezaehlt - summe, 2)
    ergebnis = {"konto": k["name"], "differenz": diff, "bestand": gezaehlt}
    if vorhanden == 0:
        if diff:
            con.execute("""INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck,
                           kategorie_id, kategorie_quelle, quelle, erstellt_am)
                           VALUES (?,?,?,?,?, 'umbuchung', 'manuell', 'manuell', ?)""",
                        (datum, k["id"], diff, "Anfangsbestand", "Anfangsbestand Kassensturz", _jetzt()))
        ergebnis["art"] = "anfangsbestand"
    elif diff:
        con.execute("""INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck,
                       kategorie_id, kategorie_quelle, quelle, erstellt_am)
                       VALUES (?,?,?,?,?, 'sonstige_ausgaben', 'manuell', 'manuell', ?)""",
                    (datum, k["id"], diff, "Kassensturz", "Differenz zum gezählten Bestand", _jetzt()))
        ergebnis["art"] = "differenz"
    else:
        ergebnis["art"] = "stimmt"
    _saldo_aktualisieren(con, k["id"], dt.date.today().isoformat())
    con.commit()
    return ergebnis


def kategorie_setzen(con, buchung_id, kategorie, regel_merken=False):
    alt = con.execute("SELECT * FROM buchungen WHERE id=?", (int(buchung_id),)).fetchone()
    if not alt:
        raise VirtuellFehler(f"Buchung {int(buchung_id)} existiert nicht")
    kat = _kategorie(con, kategorie)
    con.execute("UPDATE buchungen SET kategorie_id=?, kategorie_quelle=?, geaendert_am=? WHERE id=?",
                (kat, "manuell" if kat else None, _jetzt(), int(buchung_id)))
    angelegt = None
    if regel_merken and kat and alt["gegenpartei"] and len(alt["gegenpartei"]) >= 3:
        vorhanden = con.execute("SELECT 1 FROM regeln WHERE lower(muster)=lower(?) AND feld='gegenpartei'",
                                (alt["gegenpartei"],)).fetchone()
        if not vorhanden:
            con.execute("INSERT INTO regeln (muster, feld, kategorie_id) VALUES (?, 'gegenpartei', ?)",
                        (alt["gegenpartei"], kat))
            angelegt = alt["gegenpartei"]
            _regeln_anwenden(con)
    con.commit()
    return {"id": int(buchung_id), "kategorie": kat, "regel": angelegt}


def _regeln_anwenden(con):
    pfad = os.path.join(os.path.dirname(__file__), "finanzen_regeln.py")
    spec = importlib.util.spec_from_file_location("finanzen_regeln", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul.regeln_anwenden(con)


def standard_regeln(con):
    neu = 0
    for muster, kategorie, feld in STANDARD_REGELN:
        try:
            kat = _kategorie(con, kategorie)
        except VirtuellFehler:
            continue   # Kategorie gibt es in dieser Installation nicht: Beispielregel überspringen
        if con.execute("SELECT 1 FROM regeln WHERE lower(muster)=lower(?) AND feld=?", (muster, feld)).fetchone():
            continue
        con.execute("INSERT INTO regeln (muster, feld, kategorie_id) VALUES (?,?,?)", (muster, feld, kat))
        neu += 1
    con.commit()
    ergebnis = _regeln_anwenden(con)
    ergebnis["neue_regeln"] = neu
    return ergebnis


def offen(con, anzahl=30):
    n = con.execute("SELECT COUNT(*) FROM buchungen WHERE quelle='bank' AND kategorie_id IS NULL").fetchone()[0]
    liste = [dict(r) for r in con.execute(
        """SELECT b.id, b.datum, k.name AS konto, b.betrag, b.gegenpartei, b.verwendungszweck
           FROM buchungen b JOIN konten k ON k.id=b.konto_id
           WHERE b.quelle='bank' AND b.kategorie_id IS NULL
           ORDER BY b.datum DESC, b.id DESC LIMIT ?""", (anzahl,))]
    return {"n": n, "liste": liste}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
