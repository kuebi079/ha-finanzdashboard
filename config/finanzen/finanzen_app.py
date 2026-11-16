"""Finanzen-App-Schnittstelle: idempotente Eingabe (Client-ID) fuer Handy und spaetere App.

Reines Python (keine Home-Assistant-Abhaengigkeit), Aufruf ueber pyscript/finanzen_app.py per task.executor.
Ablage in HA: /config/finanzen/finanzen_app.py

Neu angelegt wird nur die Tabelle app_eingaben (Eingabe-ID -> Buchung). Bestehende Tabellen und
Kernfunktionen bleiben unveraendert; Buchungen laufen ueber finanzen_kern.buchung_anlegen.
"""
import datetime as dt
import importlib.util
import os
import re

EINGABE_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
MAX_BETRAG = 100000.0
TAGE_VOR = 400      # aelteres Datum gilt als Tippfehler
TAGE_VOR_AUS = 31   # weiter in der Zukunft: Tippfehler (Zukunft gehoert in die Planung)


def _kern():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_kern.py")
    spec = importlib.util.spec_from_file_location("finanzen_kern_app", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _tabelle(con):
    con.execute("""CREATE TABLE IF NOT EXISTS app_eingaben (
        eingabe_id TEXT PRIMARY KEY, art TEXT NOT NULL, zeit TEXT NOT NULL, buchung_id INTEGER)""")


def buchen(con, eingabe_id, datum, konto, betrag, art="ausgabe", kategorie=None, text=None, notiz=None):
    """Legt einen manuellen Umsatz an. Dieselbe eingabe_id wirkt nur einmal (Wiederholung vom Handy ist harmlos).

    Rueckgabe: {"doppelt": bool, "buchung_id": int}"""
    k = _kern()
    eingabe_id = str(eingabe_id or "").strip()
    if not EINGABE_ID.match(eingabe_id):
        raise k.FinanzFehler("Eingabe-ID fehlt oder ist ungueltig (8 bis 64 Zeichen: Buchstaben, Ziffern, - und _)")
    art = str(art or "ausgabe").strip().lower()
    if art not in ("ausgabe", "einnahme"):
        raise k.FinanzFehler("art muss 'ausgabe' oder 'einnahme' sein")
    b = abs(k._betrag(betrag))
    if b <= 0 or b > MAX_BETRAG:
        raise k.FinanzFehler(f"Betrag muss zwischen 0,01 und {MAX_BETRAG:.0f} liegen")
    d = dt.date.fromisoformat(k._datum(datum))
    heute = dt.date.today()
    if d > heute + dt.timedelta(days=TAGE_VOR_AUS):
        raise k.FinanzFehler("Datum liegt mehr als 31 Tage in der Zukunft (Zukuenftiges bitte vormerken)")
    if d < heute - dt.timedelta(days=TAGE_VOR):
        raise k.FinanzFehler("Datum liegt mehr als 400 Tage zurueck")

    _tabelle(con)
    vorhanden = con.execute("SELECT buchung_id FROM app_eingaben WHERE eingabe_id=?", (eingabe_id,)).fetchone()
    if vorhanden:
        return {"doppelt": True, "buchung_id": vorhanden[0]}
    con.execute("INSERT INTO app_eingaben (eingabe_id, art, zeit) VALUES (?,?,?)",
                (eingabe_id, "buchung", k._jetzt()))
    con.commit()
    try:
        buchung_id = k.buchung_anlegen(con, d.isoformat(), konto, b, kategorie, text, None, notiz, art)
    except Exception:
        con.execute("DELETE FROM app_eingaben WHERE eingabe_id=?", (eingabe_id,))
        con.commit()
        raise
    con.execute("UPDATE app_eingaben SET buchung_id=? WHERE eingabe_id=?", (buchung_id, eingabe_id))
    con.commit()
    return {"doppelt": False, "buchung_id": buchung_id}


def katalog(con):
    """Konten und Kategorien fuer Auswahllisten (ohne IBAN und sonstige interne Felder)."""
    k = _kern()
    return {
        "konten": [{"id": x["id"], "name": x["name"], "typ": x["typ"], "sync": bool(x.get("sync"))}
                   for x in k.konten(con) if x["typ"] != "kredit"],
        "kategorien": [{"id": x["id"], "name": x["name"], "gruppe": x["gruppe"]} for x in k.kategorien(con)],
    }


def ausfuehren(db_pfad, name, *args, **kwargs):
    """Wie finanzen_kern.ausfuehren: DB oeffnen, Funktion aufrufen, schliessen."""
    erlaubt = {"buchen": buchen, "katalog": katalog}
    if name not in erlaubt:
        raise ValueError(f"Unbekannte Funktion: {name}")
    con = _kern().verbinden(db_pfad)
    try:
        return erlaubt[name](con, *args, **kwargs)
    finally:
        con.close()
