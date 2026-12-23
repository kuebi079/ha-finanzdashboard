"""Finanzen: geplante und vorgemerkte Umsätze für die Tagesvorschau.

Ablage in HA: /config/finanzen/finanzen_geplant.py
Ein Eintrag bleibt in der Vorschau, bis der echte Bankumsatz (gleiches Konto, gleicher Betrag) auftaucht;
dann verschwindet er automatisch.  Einträge mit Datum bis heute gelten als "vorgemerkt" (mindern den Stand
schon heute), spätere als "geplant".  Sie zählen NICHT in E&A, dort zählt erst der echte Umsatz.
Wiederkehrende Einträge (monatlich, alle 3 Monate, halbjährlich, jährlich) bleiben stehen und rücken nach dem
echten Umsatz zum nächsten Termin weiter.

Abgänge von Extra-Konten (siehe GEGENKONTO, optional): Ein Abgang, der auf einem Extra-Konto (ohne Bankanbindung) vorgemerkt ist,
wird nur dort gespeichert. Die Tagesvorschau zeigt ihn zusätzlich als Zugang auf dem Konto, auf das das Geld fließt, und der
Abgleich sucht den echten Umsatz auf diesem Konto.
"""
import calendar
import datetime as dt
import importlib.util
import os
import re
import sqlite3

DDL = """CREATE TABLE IF NOT EXISTS geplant (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    konto_id TEXT NOT NULL,
    datum TEXT NOT NULL,
    betrag REAL NOT NULL,
    text TEXT NOT NULL,
    kategorie_id TEXT,
    erstellt_am TEXT NOT NULL,
    wiederholung INTEGER NOT NULL DEFAULT 0,
    empfaenger TEXT
)"""
WIEDERHOLUNG = {"einmalig": 0, "monatlich": 1, "alle 3 Monate": 3, "halbjährlich": 6, "jährlich": 12}
WIEDERHOLUNG_TEXT = {0: "einmalig", 1: "monatlich", 3: "alle 3 Monate", 6: "halbjährlich", 12: "jährlich"}
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]

# OPTIONAL, ANPASSEN: Extra-Konto (ohne Bankanbindung) -> Konto, auf dem der Abgang als Zugang erscheint und abgeglichen wird.
# Gilt nur für Abgänge (negativer Betrag) auf dem Extra-Konto. Leer lassen = Verhalten wie bisher. Beispiel:
#   GEGENKONTO = {"rueckstellungen": "giro", "hauskonto": "gemeinschaft"}
GEGENKONTO = {}

# Kleingeld Plus (ING): Jede Kartenzahlung (Visa oder Girocard) vom Girokonto wird auf volle KLEINGELD_SCHRITT Euro
# aufgerundet; die Differenz geht am Buchungstag der Kartenzahlung als eigene Überweisung „Kleingeld Plus - Sparen“
# aufs Sparkonto. Glatte Beträge (z. B. 5,00 / 20,00) ergeben nichts. Liegt das Girokonto unter KLEINGELD_MINDESTSTAND,
# pausiert Kleingeld Plus. Die Vormerkung gleicht nur gegen eine Kleingeld-Buchung ab und verfällt ohne Buchung.
KLEINGELD_TEXT = "Kleingeld Plus - Sparen"
KLEINGELD_STICHWORT = "kleingeldplus"         # Vergleichsform (_norm) der Gegenpartei der echten Buchung
KLEINGELD_SCHRITT = 5
KLEINGELD_MINDESTSTAND = 20.0
KLEINGELD_KONTOTYPEN = ("giro",)
KLEINGELD_VERFALL = 7                         # Tage nach dem Termin ohne Kleingeld-Buchung: Vormerkung entfällt
ZAHLARTEN_KARTE = ("visa", "girocard")

# Text-Abgleich für einmalige Einträge (4. Durchgang): Der Text der Vormerkung steckt in der Gegenpartei der Bankbuchung
# (z. B. „VISA PHILIPS HUE WEBSTORE“ für „Philips Hue Webstore“), der Betrag weicht höchstens um TEXT_TOLERANZ_EUR
# oder TEXT_TOLERANZ_PROZENT ab (Cent-Differenzen, Währungsumrechnung). Das Fenster reicht bis TEXT_RUECKWAERTS Tage
# vor dem Anlegen der Vormerkung zurück (Buchung kann vor der Vormerkung eintreffen).
TEXT_MIN_ZEICHEN = 5
TEXT_TOLERANZ_EUR = 0.50
TEXT_TOLERANZ_PROZENT = 0.02
TEXT_RUECKWAERTS = 3


class GeplantFehler(ValueError):
    pass


def _tabelle(con):
    con.execute(DDL)
    spalten = [r[1] for r in con.execute("PRAGMA table_info(geplant)")]
    if "wiederholung" not in spalten:
        con.execute("ALTER TABLE geplant ADD COLUMN wiederholung INTEGER NOT NULL DEFAULT 0")
    if "empfaenger" not in spalten:
        con.execute("ALTER TABLE geplant ADD COLUMN empfaenger TEXT")
    if "kleingeld_zu" not in spalten:          # Kleingeld-Plus-Vormerkung: Nummer der Kartenzahlung, zu der sie gehört
        con.execute("ALTER TABLE geplant ADD COLUMN kleingeld_zu INTEGER")


def _plan():
    """Modul finanzen_geplant_plan (Beträge verknüpfter Einträge folgen E&A bzw. den Fachtabellen)."""
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_geplant_plan.py")
    spec = importlib.util.spec_from_file_location("finanzen_geplant_plan_gp", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _teile_aller(con):
    """(Modul, {Nummer: Teile}) der aufgeteilten Vormerkungen (Modul finanzen_geplant_teile, optional)."""
    try:
        pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_geplant_teile.py")
        spec = importlib.util.spec_from_file_location("finanzen_geplant_teile_gp", pfad)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod, mod.alle(con)
    except Exception:
        return None, {}


def _termin():
    """Modul finanzen_termin (Ausnahmen je Termin, verbrauchte Bankumsätze)."""
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_termin.py")
    spec = importlib.util.spec_from_file_location("finanzen_termin_gp", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def _plus_monate(datum, n, tag=None):
    tag = tag or datum.day
    idx = datum.year * 12 + (datum.month - 1) + n
    j, m = idx // 12, idx % 12 + 1
    return dt.date(j, m, min(tag, calendar.monthrange(j, m)[1]))


_BANKKAL = []


def _bankkal():
    """Bankkalender (Wochenende und Bankfeiertage rücken auf den nächsten Bankarbeitstag)."""
    if not _BANKKAL:   # einmal laden, nicht bei jedem Aufruf
        pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_bankkalender.py")
        spec = importlib.util.spec_from_file_location("finanzen_bankkalender_geplant", pfad)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _BANKKAL.append(mod)
    return _BANKKAL[0]


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _datum(text):
    try:
        return dt.date.fromisoformat(str(text)[:10])
    except ValueError:
        raise GeplantFehler(f"Ungültiges Datum: {text}")


def _konto(con, wert):
    r = con.execute("SELECT id FROM konten WHERE id=? OR name=?", (wert, wert)).fetchone()
    if not r:
        raise GeplantFehler(f"Unbekanntes Konto: {wert}")
    return r["id"]


def anlegen(con, datum, konto, betrag, text, art="ausgabe", kategorie=None, wiederholung="einmalig"):
    _tabelle(con)
    d = _datum(datum)
    try:
        b = abs(float(str(betrag).replace(",", ".")))
    except ValueError:
        raise GeplantFehler(f"Ungültiger Betrag: {betrag}")
    if b == 0:
        raise GeplantFehler("Betrag darf nicht 0 sein")
    text = " ".join((text or "").split())
    if not text:
        raise GeplantFehler("Bitte einen Text (Händler / Notiz) eintragen")
    b = round(-b if art != "einnahme" else b, 2)
    kat = None
    if kategorie not in (None, "", "(keine)", "—"):
        r = con.execute("SELECT id FROM kategorien WHERE id=? OR name=?", (kategorie, kategorie)).fetchone()
        kat = r["id"] if r else None
    w = WIEDERHOLUNG.get(wiederholung, wiederholung if isinstance(wiederholung, int) else 0)
    if w not in WIEDERHOLUNG_TEXT:
        w = 0
    cur = con.execute("INSERT INTO geplant (konto_id, datum, betrag, text, kategorie_id, erstellt_am, wiederholung) VALUES (?,?,?,?,?,?,?)",
                      (_konto(con, konto), d.isoformat(), b, text, kat, _jetzt(), w))
    con.commit()
    return {"id": cur.lastrowid, "betrag": b}


def vormerkbar(con, konto):
    """True, wenn Einträge für dieses Konto in die Tagesvorschau gehören (Girokonto, Gemeinschaftskonto, Extra-Konten
    mit Gegenkonto); False für Bargeld und Karten ohne Bankanbindung, die direkt als Buchung geführt werden."""
    kid = _konto(con, konto)
    typ = con.execute("SELECT typ FROM konten WHERE id=?", (kid,)).fetchone()["typ"]
    return typ in ("giro", "gemeinschaft") or kid in GEGENKONTO


def loeschen(con, id):
    _tabelle(con)
    con.execute("DELETE FROM geplant WHERE id=?", (int(id),))
    con.execute("DELETE FROM geplant WHERE kleingeld_zu=?", (int(id),))   # zugehörige Kleingeld-Vormerkung mit
    con.commit()
    return {"id": int(id)}


def datum_aendern(con, id, datum):
    """Datum eines geplanten/vorgemerkten Eintrags ändern (bei wiederkehrenden: Starttermin, alle Folgetermine ziehen mit)."""
    _tabelle(con)
    d = _datum(datum)
    if not con.execute("SELECT 1 FROM geplant WHERE id=?", (int(id),)).fetchone():
        raise GeplantFehler(f"Eintrag {id} existiert nicht (mehr)")
    con.execute("UPDATE geplant SET datum=? WHERE id=?", (d.isoformat(), int(id)))
    con.execute("UPDATE geplant SET datum=? WHERE kleingeld_zu=?", (d.isoformat(), int(id)))   # Kleingeld zieht mit
    _termin().wieder_oeffnen(con, id, d)
    con.commit()
    return {"id": int(id), "datum": d.isoformat()}


def _ist_kleingeld(text):
    return KLEINGELD_STICHWORT in _norm(text)


def ist_karte(zahlart):
    """True für Visa und Girocard (Groß-/Kleinschreibung egal), sonst False (keine Karte, leer, unbekannt)."""
    return _norm(zahlart) in ZAHLARTEN_KARTE


def kleingeld_betrag(betrag):
    """Differenz zu den nächsten vollen KLEINGELD_SCHRITT Euro; glatte Beträge ergeben 0."""
    cent = int(round(abs(float(betrag)) * 100))
    return ((-cent) % (KLEINGELD_SCHRITT * 100)) / 100


def kleingeld_moeglich(con, konto):
    """True, wenn auf diesem Konto Kartenzahlungen Kleingeld Plus auslösen (Girokonto)."""
    kid = _konto(con, konto)
    r = con.execute("SELECT typ FROM konten WHERE id=?", (kid,)).fetchone()
    return bool(r) and r["typ"] in KLEINGELD_KONTOTYPEN


def kleingeld_saldo(tage, datum, betrag, heute=None):
    """Voraussichtlicher Kontostand am Tag der Kartenzahlung nach dieser Zahlung. tage = Tagesvorschau des Kontos
    (Liste mit d = Datum, s = Tagesendstand) von VOR dem Anlegen der Zahlung. Vergangene Tage zählen als heute
    (vorgemerkte Einträge wirken heute), Tage hinter der Vorschau als ihr letzter Tag. None ohne Daten."""
    heute = heute or dt.date.today()
    ziel = max(_datum(datum), heute).isoformat()
    stand = None
    for t in tage or []:
        try:
            if t.get("d") and str(t["d"]) <= ziel and t.get("s") is not None:
                stand = float(t["s"])
        except (AttributeError, TypeError, ValueError):
            continue
    if stand is None:
        return None
    return round(stand - abs(float(betrag)), 2)


def kleingeld_anlegen(con, haupt_id, vorschau=None, heute=None):
    """Zur vorgemerkten Kartenzahlung haupt_id die Kleingeld-Plus-Vormerkung anlegen (gleiches Konto, gleicher Tag,
    gleiche Wiederholung). vorschau = Tagesvorschau aller Konten ({konto_id: {tage: [...]}}) für die Prüfung des
    Mindeststands; fehlt sie, wird ohne Prüfung angelegt. Rückgabe {kleingeld: {id, betrag, datum}|None, grund, saldo}."""
    _tabelle(con)
    g = con.execute("SELECT * FROM geplant WHERE id=?", (int(haupt_id),)).fetchone()
    if not g:
        raise GeplantFehler(f"Eintrag {haupt_id} existiert nicht (mehr)")
    if g["betrag"] >= 0:
        return {"kleingeld": None, "grund": "keine_ausgabe", "saldo": None}
    if not kleingeld_moeglich(con, g["konto_id"]):
        return {"kleingeld": None, "grund": "konto", "saldo": None}
    rest = kleingeld_betrag(g["betrag"])
    if rest < 0.005:
        return {"kleingeld": None, "grund": "glatt", "saldo": None}
    tage = None
    if isinstance(vorschau, dict):
        k = vorschau.get(g["konto_id"])
        tage = k.get("tage") if isinstance(k, dict) else None
    saldo = kleingeld_saldo(tage, g["datum"], g["betrag"], heute) if tage else None
    if saldo is not None and saldo < KLEINGELD_MINDESTSTAND:
        return {"kleingeld": None, "grund": "mindeststand", "saldo": saldo}
    cur = con.execute(
        """INSERT INTO geplant (konto_id, datum, betrag, text, kategorie_id, erstellt_am, wiederholung, kleingeld_zu)
           VALUES (?,?,?,?,?,?,?,?)""",
        (g["konto_id"], g["datum"], -rest, KLEINGELD_TEXT, None, _jetzt(), g["wiederholung"], g["id"]))
    con.commit()
    return {"kleingeld": {"id": cur.lastrowid, "betrag": -rest, "datum": g["datum"]}, "grund": None, "saldo": saldo}


def empfaenger_setzen(con, id, empfaenger):
    """Empfänger-Stichwort eines Eintrags setzen (leer = nur nach Betrag zuordnen). Der Planbetrag bleibt unverändert."""
    _tabelle(con)
    e = " ".join((empfaenger or "").split())
    if e and len(_norm(e)) < 3:
        raise GeplantFehler("Das Stichwort ist zu kurz (mindestens 3 Buchstaben oder Ziffern)")
    if not con.execute("SELECT 1 FROM geplant WHERE id=?", (int(id),)).fetchone():
        raise GeplantFehler(f"Eintrag {id} existiert nicht (mehr)")
    con.execute("UPDATE geplant SET empfaenger=? WHERE id=?", (e or None, int(id)))
    con.commit()
    return {"id": int(id), "empfaenger": e}


def abgleichen(con, heute=None):
    """Einträge entfernen, zu denen der echte Bankumsatz da ist (gleiches Konto, jeder Umsatz nur einmal).
    Wiederkehrende Einträge bleiben und rücken zum nächsten Termin weiter.

    Abgänge auf einem Extra-Konto (GEGENKONTO) werden gegen den Zugang auf dem Gegenkonto abgeglichen
    (gleicher Betrag mit umgekehrtem Vorzeichen).

    Vier Durchgänge, damit sich die Einträge nicht gegenseitig Umsätze wegnehmen:
      1. exakter Betrag (alle Einträge),
      2. Empfänger: Einträge mit Stichwort (z. B. „octopus“) nehmen den Umsatz, dessen Gegenpartei/Verwendungszweck das Stichwort
         enthält, egal wie hoch der Betrag ist (schwankende Beträge); der Planbetrag bleibt in der Planung,
      3. 3 % Toleranz für Wiederkehrende ohne Stichwort (Preisänderungen); hat der Eintrag eine Kategorie, darf die Buchung
         keine andere Kategorie tragen (unzugeordnet ist erlaubt),
      4. Einmalige ohne exakten Treffer: Text der Vormerkung steckt in der Gegenpartei (Präfixe wie „VISA“ stören nicht) und der
         Betrag liegt innerhalb von TEXT_TOLERANZ_EUR / TEXT_TOLERANZ_PROZENT (Cent-Abweichung).
    Unter mehreren Treffern gewinnt der betragsnächste, bei Gleichstand der zeitlich nächste zum Termin."""
    _tabelle(con)
    heute = heute or dt.date.today()
    termin = _termin()
    termin.vorruecken(con)                              # erledigte/ausgelassene Termine überspringen
    benutzt, entfernt, erledigt = termin.verbraucht(con), [], set()   # jeder Umsatz nur einmal, auch über Läufe hinweg
    plan = _plan()
    plan.nachziehen(con)                                # Abgleich gegen den Wert des fälligen Monats
    plaene = termin.mit_ausnahmen(con, con.execute("SELECT * FROM geplant ORDER BY datum, id").fetchall())

    def suche(g, modus):
        w = g["wiederholung"]
        d = _datum(g["datum"])
        # Abgang auf einem Extra-Konto: der echte Umsatz ist der Zugang auf dem Gegenkonto
        umgeleitet = g["betrag"] < 0 and g["konto_id"] in GEGENKONTO
        konto = GEGENKONTO[g["konto_id"]] if umgeleitet else g["konto_id"]
        soll = -g["betrag"] if umgeleitet else g["betrag"]
        if w:
            ab = d - dt.timedelta(days=6)
        else:
            ab = max(d - dt.timedelta(days=3), _datum(g["erstellt_am"]) - dt.timedelta(days=1))
        bis = max(_bankkal().naechster_bankarbeitstag(d), heute) + dt.timedelta(days=3)   # Bank bucht erst am Bankarbeitstag
        toleranz = abs(soll) * 0.03 + 0.01 if modus == "toleranz" else 0.005
        if modus == "text":
            if w or _ist_kleingeld(g["text"]):
                return None
            tn = _norm(g["text"])
            if len(tn) < TEXT_MIN_ZEICHEN:
                return None
            ab = max(d - dt.timedelta(days=3), _datum(g["erstellt_am"]) - dt.timedelta(days=TEXT_RUECKWAERTS))
            erlaubt = max(TEXT_TOLERANZ_EUR, abs(soll) * TEXT_TOLERANZ_PROZENT)
            kandidaten = []
            for b in con.execute(
                    """SELECT id, datum, betrag, gegenpartei FROM buchungen
                       WHERE quelle='bank' AND konto_id=? AND datum BETWEEN ? AND ?""",
                    (konto, ab.isoformat(), bis.isoformat())).fetchall():
                bn = _norm(b["gegenpartei"])
                if b["id"] in benutzt or b["betrag"] * soll <= 0 or abs(b["betrag"] - soll) > erlaubt + 0.005:
                    continue
                if tn in bn or (len(bn) >= TEXT_MIN_ZEICHEN and bn in tn):
                    kandidaten.append(b)
            kandidaten = [b for b in kandidaten if not _ist_kleingeld(b["gegenpartei"])]
            if not kandidaten:
                return None
            return min(kandidaten, key=lambda b: (round(abs(b["betrag"] - soll), 2),
                                                  abs((_datum(b["datum"]) - d).days), b["datum"], b["id"]))
        if modus == "empfaenger":
            stichwort = _norm(g["empfaenger"])
            if len(stichwort) < 3:
                return None
            kandidaten = [b for b in con.execute(
                """SELECT id, datum, betrag, gegenpartei, verwendungszweck FROM buchungen
                   WHERE quelle='bank' AND konto_id=? AND datum BETWEEN ? AND ?""",
                (konto, ab.isoformat(), bis.isoformat())).fetchall()
                if b["id"] not in benutzt and b["betrag"] * soll > 0
                and stichwort in _norm(f"{b['gegenpartei'] or ''} {b['verwendungszweck'] or ''}")]
        else:
            kandidaten = [b for b in con.execute(
                """SELECT id, datum, betrag, gegenpartei, kategorie_id FROM buchungen WHERE quelle='bank' AND konto_id=? AND datum BETWEEN ? AND ?
                   AND ABS(betrag-?)<=?""",
                (konto, ab.isoformat(), bis.isoformat(), soll, toleranz)).fetchall() if b["id"] not in benutzt]
            kat = plan._kategorie(con, g["id"]) if modus == "toleranz" else None
            if kat:                                    # verknüpft: ungefährer Treffer nur mit passender Kategorie
                kandidaten = [b for b in kandidaten if b["kategorie_id"] == kat]
            elif modus == "toleranz" and g["kategorie_id"]:
                # Nur gleiche oder noch fehlende Kategorie: sonst nimmt z. B. ein Sparplan (250 €) eine Kreditrate (248,90 €)
                kandidaten = [b for b in kandidaten if not b["kategorie_id"] or b["kategorie_id"] == g["kategorie_id"]]
        # Kleingeld Plus: die Vormerkung nur gegen eine Kleingeld-Buchung, alle anderen Einträge nie gegen eine
        kg = _ist_kleingeld(g["text"])
        kandidaten = [b for b in kandidaten if _ist_kleingeld(b["gegenpartei"]) == kg]
        if not kandidaten:
            return None
        return min(kandidaten, key=lambda b: (round(abs(b["betrag"] - soll), 2),
                                              abs((_datum(b["datum"]) - d).days), b["datum"], b["id"]))

    def uebernehmen(g, treffer):
        benutzt.add(treffer["id"])
        termin.merken(con, treffer["id"], g["id"])
        erledigt.add(g["id"])
        w = g["wiederholung"]
        d = _datum(g["datum"])
        if w:
            neu = _plus_monate(d, w, d.day)            # der Termin ist erledigt: mindestens ein Schritt weiter
            while neu <= _datum(treffer["datum"]) + dt.timedelta(days=3):
                neu = _plus_monate(neu, w, d.day)
            con.execute("UPDATE geplant SET datum=? WHERE id=?", (neu.isoformat(), g["id"]))
        else:
            con.execute("DELETE FROM geplant WHERE id=?", (g["id"],))
            entfernt.append(g["text"])

    for g in plaene:                                   # 1. exakter Betrag
        t = suche(g, "genau")
        if t:
            uebernehmen(g, t)
    for g in plaene:                                   # 2. Empfänger-Stichwort
        if g["id"] in erledigt or not g["empfaenger"]:
            continue
        t = suche(g, "empfaenger")
        if t:
            uebernehmen(g, t)
    for g in plaene:                                   # 3. Toleranz für Wiederkehrende ohne Stichwort
        if g["id"] in erledigt or not g["wiederholung"] or g["empfaenger"]:
            continue
        t = suche(g, "toleranz")
        if t:
            uebernehmen(g, t)
    for g in plaene:                                   # 4. Einmalige: Text in der Gegenpartei + kleine Betragsabweichung
        if g["id"] in erledigt or g["wiederholung"] or g["empfaenger"]:
            continue
        t = suche(g, "text")
        if t:
            uebernehmen(g, t)
    for g in plaene:
        d = _datum(g["datum"])
        schwelle = 20 if g["empfaenger"] else 10       # Einträge mit Stichwort warten länger (Abbuchung kommt später im Monat)
        if g["id"] not in erledigt and g["wiederholung"] and (heute - d).days > schwelle:
            neu = d      # kein Umsatz gefunden: Termin stillschweigend weiterrücken, damit die Vorschau nicht stehen bleibt
            while (heute - neu).days > schwelle:
                neu = _plus_monate(neu, g["wiederholung"], d.day)
            con.execute("UPDATE geplant SET datum=? WHERE id=?", (neu.isoformat(), g["id"]))
    for g in plaene:                                   # Kleingeld Plus ohne Buchung (z. B. pausiert unter 20 €): verfällt
        if g["id"] not in erledigt and not g["wiederholung"] and _ist_kleingeld(g["text"]) \
                and (heute - _datum(g["datum"])).days > KLEINGELD_VERFALL:
            con.execute("DELETE FROM geplant WHERE id=?", (g["id"],))
            entfernt.append(g["text"])
    plan.nachziehen(con)                                # weitergerückte Termine bekommen den Wert ihres Monats
    con.commit()
    return {"entfernt": entfernt}


def posten(con, konto_id, heute, ende=None):
    """Einträge eines Kontos: (wirksames Datum, Eintrag, vorgemerkt?); Wiederkehrende bis 'ende' vervielfacht."""
    _tabelle(con)
    ende = ende or heute + dt.timedelta(days=120)
    bk = _bankkal()
    ergebnis = []
    plan = _termin().plan_huelle(_plan())      # Plan bzw. Tabelle plus Ausnahmen je Termin
    for g in con.execute("SELECT * FROM geplant WHERE konto_id=? ORDER BY datum, id", (konto_id,)).fetchall():
        d = _datum(g["datum"])
        ergebnis.append((max(bk.naechster_bankarbeitstag(d), heute), g, d <= heute, d))   # Wochenende/Feiertag: nächster Bankarbeitstag
        w = g["wiederholung"]
        if w:
            k = 1
            while True:
                n = _plus_monate(d, k * w, d.day)
                if n > ende:
                    break
                ergebnis.append((bk.naechster_bankarbeitstag(n), g, False, n))
                k += 1
    ergebnis = [(d, dict(g, betrag=plan.betrag_fuer(con, g, soll)), v) for d, g, v, soll in ergebnis]
    return [e for e in ergebnis if e[1]["betrag"] is not None]   # None = erledigter, gelöschter oder leerer Termin


def _de(d):
    return f"{WOCHENTAGE[d.weekday()]} {d.day:02d}.{d.month:02d}."


def uebersicht(con, heute=None):
    """Seiten für die Tabellenkarte (eine Seite). Spaltenreihenfolge: Datum (mit Knöpfen), Betrag, dann der Rest."""
    _tabelle(con)
    heute = heute or dt.date.today()
    _plan().nachziehen(con)
    namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM konten")}
    zeilen = []
    bk = _bankkal()
    gt, geteilt = _teile_aller(con)
    for g in _termin().mit_ausnahmen(con, con.execute("SELECT * FROM geplant ORDER BY datum, id").fetchall()):
        d = _datum(g["datum"])
        status = "vorgemerkt" if d <= heute else "geplant"
        bank = bk.naechster_bankarbeitstag(d)
        zeilen.append({"datum": _de(d) if bank == d else f"{_de(d)} → {_de(bank)}", "datum_iso": d.isoformat(), "text": g["text"], "konto": namen.get(g["konto_id"], g["konto_id"]),
                       "status": status if not g["wiederholung"] else WIEDERHOLUNG_TEXT.get(g["wiederholung"], status),
                       "betrag": g["betrag"], "kopie": True, "_key": {"id": g["id"]}, "empfaenger": g["empfaenger"] or "",
                       "kat": g["kategorie_id"] or "", "aufteilbar": bool(gt and gt.aufteilbar(con, g)),
                       "teile": geteilt.get(g["id"]) or None,
                       "geteilt": (" · ".join(f"{t['betrag']:,.2f} € {t['name']}".replace(",", "X").replace(".", ",").replace("X", ".")
                                              for t in geteilt[g["id"]])) if geteilt.get(g["id"]) else "",
                       "_c": "diff"})
    summe = round(sum(z["betrag"] for z in zeilen), 2)
    summe_text = f"{summe:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")
    seite = {
        "tab": f"Geplant ({len(zeilen)})", "titel": "Geplant & vorgemerkt",
        "hinweis": ("Einmalige Einträge verschwinden, sobald der echte Umsatz mit gleichem Betrag auf dem Konto "
                    "erscheint; wiederkehrende rücken dann zum nächsten Termin weiter. ✕ (zweimal tippen) löscht einen Eintrag, "
                    "📅 ändert das Datum, € ändert den Betrag nur dieses Mal (Enter), ✓ markiert den Termin als erledigt, ✎ setzt ein Empfänger-Stichwort (z. B. octopus): dann gilt ein Umsatz dieses Empfängers als erledigt, auch bei anderem Betrag. "
                    "Ein Abgang auf einem Extra-Konto erscheint (wenn GEGENKONTO gepflegt ist) automatisch als Zugang auf dem Gegenkonto; "
                    "erledigt ist er, wenn dieser Zugang gebucht ist. "
                    f"Summe der angezeigten Einträge: {summe_text}") if zeilen
        else "Noch nichts eingetragen. Im Reiter Erfassen Konto, Art, Datum, Betrag und Text wählen und „Erfassen“ tippen.",
        # die ✕-Spalte steht getrennt: die Tabellenkarte zeigt eine Spalte mit „aktion“ nicht an
        "spalten": [{"k": "datum", "t": "Datum", "fmt": "text"},
                    {"aktion": {"label": "✕", "dienst": "pyscript.finanzen_geplant_loeschen"}},
                    {"k": "betrag", "t": "Betrag", "fmt": "eur", "w": "16%", "color": "diff"},
                    {"k": "text", "t": "Text", "txt": True, "fmt": "text", "w": "22%"},
                    {"k": "geteilt", "t": "Aufgeteilt", "txt": True, "fmt": "text", "w": "16%"},
                    {"k": "konto", "t": "Konto", "txt": True, "fmt": "text", "w": "12%"},
                    {"k": "empfaenger", "t": "Empfänger", "txt": True, "fmt": "text", "w": "14%"},
                    {"k": "status", "t": "Art", "txt": True, "fmt": "text", "w": "14%"}],
        "dienst": "pyscript.finanzen_geplant_loeschen", "zeilen": zeilen}
    return {"seiten": [seite], "anzahl": len(zeilen), "berechnet": _jetzt()}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
