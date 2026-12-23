"""Finanzen: einzelne Termine der Vorschau korrigieren (geplante Einträge und erkannte Serien).

Ablage in HA: /config/finanzen/finanzen_termin.py

Zwei Tabellen:
  termin_ausnahme     Ausnahme für GENAU EINEN Termin: anderer Betrag oder „weg“ (erledigt bzw. gelöscht).
  geplant_verbraucht  Bankumsätze, die schon einen Termin erledigt haben. Ohne diese Liste nimmt der nächste Abgleich
                      denselben Umsatz noch einmal (z. B. zwei Einträge mit demselben Stichwort).
Außerdem: Eine erkannte Serie wird nicht gezeigt, wenn ein wiederkehrender geplanter Eintrag sie abdeckt.
"""
import calendar
import datetime as dt
import importlib.util
import os
import sqlite3
import types

NAEHE_TAGE = 6            # eine Ausnahme gilt für den Termin, der höchstens so viele Tage daneben liegt
NAEHE_WOCHENSERIE = 2     # dasselbe für Serien im Wochen- oder Zweiwochentakt
SERIE_DECKUNG = 0.15      # Serie gilt als abgedeckt: gleiche Kategorie und Betrag höchstens 15 % auseinander
KLEINGELD = "Kleingeld Plus"


class TerminFehler(ValueError):
    pass


def _tabellen(con):
    con.execute("""CREATE TABLE IF NOT EXISTS termin_ausnahme (
        art TEXT NOT NULL, ref_id INTEGER NOT NULL, termin TEXT NOT NULL,
        betrag REAL, weg INTEGER NOT NULL DEFAULT 0, bank_id INTEGER, am TEXT NOT NULL,
        PRIMARY KEY (art, ref_id, termin))""")
    con.execute("""CREATE TABLE IF NOT EXISTS geplant_verbraucht (
        bank_id INTEGER PRIMARY KEY, datum TEXT NOT NULL, betrag REAL NOT NULL, geplant_id INTEGER, am TEXT NOT NULL)""")


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _datum(text):
    try:
        return dt.date.fromisoformat(str(text)[:10])
    except ValueError:
        raise TerminFehler(f"Ungültiges Datum: {text}")


def _plus_monate(datum, n, tag):
    idx = datum.year * 12 + (datum.month - 1) + n
    j, m = idx // 12, idx % 12 + 1
    return dt.date(j, m, min(tag, calendar.monthrange(j, m)[1]))


def _bankarbeitstag(d):
    """Wie in der Vorschau; ohne Modul finanzen_bankkalender bleibt das Datum."""
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_bankkalender.py")
    if not os.path.exists(pfad):
        return d
    spec = importlib.util.spec_from_file_location("finanzen_bankkalender_termin", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.naechster_bankarbeitstag(d)


def ausnahme(con, art, ref_id, termin):
    """Ausnahme zum Termin (nächstgelegene innerhalb NAEHE_TAGE) oder None."""
    _tabellen(con)
    naehe = NAEHE_TAGE
    if art == "serie":
        r = con.execute("SELECT * FROM serien WHERE id=?", (ref_id,)).fetchone()
        if r and "intervall" in r.keys() and r["intervall"] < 0:
            naehe = NAEHE_WOCHENSERIE   # Wochentakt: der Nachbartermin ist schon ein paar Tage weiter
    treffer = [(abs((_datum(r["termin"]) - termin).days), r) for r in con.execute(
        "SELECT * FROM termin_ausnahme WHERE art=? AND ref_id=?", (art, ref_id))]
    treffer = [t for t in treffer if t[0] <= naehe]
    return min(treffer, key=lambda t: t[0])[1] if treffer else None


# --------------------------------------------------------------------------- Haken für finanzen_geplant
def plan_huelle(plan):
    """Hülle um finanzen_geplant_plan: betrag_fuer berücksichtigt Ausnahmen (None = Termin entfällt)."""
    def betrag_fuer(con, g, d):
        a = ausnahme(con, "geplant", g["id"], d)
        if a and a["weg"]:
            return None
        if a and a["betrag"] is not None:
            return a["betrag"]
        return plan.betrag_fuer(con, g, d)

    return types.SimpleNamespace(nachziehen=plan.nachziehen, _kategorie=plan._kategorie, betrag_fuer=betrag_fuer)


def mit_ausnahmen(con, zeilen):
    """Zeilen der Tabelle geplant mit dem Betrag, der für ihren aktuellen Termin gilt."""
    ergebnis = []
    for g in zeilen:
        a = ausnahme(con, "geplant", g["id"], _datum(g["datum"]))
        ergebnis.append(dict(g, betrag=a["betrag"]) if a and a["betrag"] is not None else dict(g))
    return ergebnis


def vorruecken(con):
    """Erledigte/gelöschte Termine überspringen: wiederkehrende rücken weiter, einmalige verschwinden."""
    _tabellen(con)
    for g in con.execute("SELECT id, datum, wiederholung FROM geplant").fetchall():
        d = start = _datum(g["datum"])
        w = g["wiederholung"]
        while True:
            a = ausnahme(con, "geplant", g["id"], d)
            if not a or not a["weg"]:
                break
            if not w:
                con.execute("DELETE FROM geplant WHERE id=?", (g["id"],))
                break
            d = _plus_monate(d, w, start.day)
        if w and d != start:
            con.execute("UPDATE geplant SET datum=? WHERE id=?", (d.isoformat(), g["id"]))
    con.commit()


def verbraucht(con):
    """Nummern der Bankumsätze, die schon einen Termin erledigt haben."""
    _tabellen(con)
    return {r[0] for r in con.execute(
        """SELECT v.bank_id FROM geplant_verbraucht v JOIN buchungen b
           ON b.id=v.bank_id AND b.datum=v.datum AND ABS(b.betrag - v.betrag) < 0.005""")}


def merken(con, bank_id, geplant_id=None):
    _tabellen(con)
    con.execute("""INSERT OR REPLACE INTO geplant_verbraucht (bank_id, datum, betrag, geplant_id, am)
                   SELECT id, datum, betrag, ?, ? FROM buchungen WHERE id=?""", (geplant_id, _jetzt(), bank_id))


def wieder_oeffnen(con, id, ab):
    """Datum von Hand geändert: „erledigt/gelöscht“ ab diesem Termin gilt nicht mehr (sonst rückt er sofort wieder vor)."""
    _tabellen(con)
    grenze = (_datum(ab) - dt.timedelta(days=NAEHE_TAGE)).isoformat()
    con.execute("DELETE FROM termin_ausnahme WHERE art='geplant' AND ref_id=? AND weg=1 AND termin>=?", (int(id), grenze))


# --------------------------------------------------------------------------- Haken für finanzen_tag
def _abgedeckte(serien, eintraege):
    """Nummern der Serien, die ein wiederkehrender Eintrag abdeckt. Jeder Eintrag deckt höchstens EINE Serie
    (die mit dem nächstliegenden Betrag), sonst verschwände ein zweiter Vertrag derselben Kategorie mit."""
    paare = sorted(
        (abs(g["betrag"] - s["betrag"]), s["id"], g["id"]) for s in serien for g in eintraege
        if g["konto_id"] == s["konto_id"] and s["kategorie_id"] and g["kategorie_id"] == s["kategorie_id"]
        and (g["betrag"] > 0) == (s["betrag"] > 0) and abs(g["betrag"] - s["betrag"]) <= abs(s["betrag"]) * SERIE_DECKUNG)
    passend = {}
    for _abstand, serie_id, eintrag_id in paare:
        passend.setdefault(serie_id, []).append(eintrag_id)
    vergeben = {}                         # Eintrag -> Serie; eine frühere Wahl darf ausweichen

    def zuordnen(serie_id, besucht):
        for eintrag_id in passend[serie_id]:
            if eintrag_id not in besucht:
                besucht.add(eintrag_id)
                if eintrag_id not in vergeben or zuordnen(vergeben[eintrag_id], besucht):
                    vergeben[eintrag_id] = serie_id
                    return True
        return False

    for serie_id in passend:
        zuordnen(serie_id, set())
    return set(vergeben.values())


def _rest_eintraege(con):
    """Einträge, die nur den Rest zum Plan zeigen (geplant_plan „rest:…“): sie decken keine Serie ab."""
    if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='geplant_plan'").fetchone():
        return set()
    return {r[0] for r in con.execute("SELECT geplant_id FROM geplant_plan WHERE kategorie_id LIKE 'rest:%'")}


def serien_anpassen(con, tage):
    """tage = {Datum: [Posten]} eines Kontos aus finanzen_tag.vorschau; verändert die Listen direkt."""
    _tabellen(con)
    serien = {r["id"]: r for r in con.execute("SELECT * FROM serien")}
    eintraege = [g for g in con.execute("SELECT * FROM geplant WHERE wiederholung > 0").fetchall()
                 if not str(g["text"]).startswith(KLEINGELD) and g["id"] not in _rest_eintraege(con)]
    vorhanden = {p.get("i") for posten in tage.values() for p in posten if p.get("a") in ("serie", "erwartet")}
    abgedeckt = _abgedeckte([s for i, s in serien.items() if i in vorhanden], eintraege)
    for d, posten in tage.items():
        neu = []
        for p in posten:
            if p.get("a") in ("serie", "erwartet") and p.get("i") in serien:
                if p["i"] in abgedeckt:
                    continue
                a = ausnahme(con, "serie", p["i"], d)
                if a and a["weg"]:
                    continue
                if a and a["betrag"] is not None:
                    p = dict(p, b=a["betrag"])
            neu.append(p)
        posten[:] = neu


# --------------------------------------------------------------------------- Aktionen
def _eintrag(con, art, ref_id):
    tabelle = {"geplant": "geplant", "serie": "serien"}.get(art)
    if not tabelle:
        raise TerminFehler(f"Unbekannte Art: {art}")
    r = con.execute(f"SELECT * FROM {tabelle} WHERE id=?", (int(ref_id),)).fetchone()
    if not r:
        raise TerminFehler("Der Eintrag existiert nicht mehr – bitte die Liste neu laden")
    return r


def _termin(con, art, g, angezeigt, heute):
    """Das in der Vorschau angezeigte Datum in den gespeicherten Termin übersetzen."""
    ziel = _datum(angezeigt)
    if art == "serie":
        return ziel
    d = start = _datum(g["datum"])
    for k in range(0, 25):
        d = _plus_monate(start, k * g["wiederholung"], start.day) if g["wiederholung"] else start
        if ziel in (d, max(_bankarbeitstag(d), heute)):
            return d
        if not g["wiederholung"]:
            break
    raise TerminFehler("Diesen Termin gibt es nicht mehr – bitte die Liste neu laden")


def buchungen_zur_wahl(con, art, id, heute=None):
    """Bankumsätze der letzten 30 Tage (gleiches Konto, gleiche Richtung), die noch keinen Termin erledigt haben."""
    _tabellen(con)
    heute = heute or dt.date.today()
    g = _eintrag(con, art, id)
    benutzt = verbraucht(con)
    zeilen = con.execute(
        """SELECT id, datum, betrag, gegenpartei, verwendungszweck FROM buchungen
           WHERE quelle='bank' AND konto_id=? AND datum>=? ORDER BY ABS(betrag - ?), datum DESC""",
        (g["konto_id"], (heute - dt.timedelta(days=30)).isoformat(), g["betrag"])).fetchall()
    return {"buchungen": [
        {"id": b["id"], "datum": b["datum"], "betrag": b["betrag"],
         "text": " · ".join(t for t in (b["gegenpartei"], (b["verwendungszweck"] or "")[:40]) if t)}
        for b in zeilen if b["id"] not in benutzt and b["betrag"] * g["betrag"] > 0][:12]}


def aktion(con, aktion, art, id, termin, betrag=None, bank_id=None, heute=None):
    """aktion: erledigt (optional mit bank_id), betrag (nur dieser Termin; leer = zurücksetzen), auslassen."""
    _tabellen(con)
    heute = heute or dt.date.today()
    g = _eintrag(con, art, id)
    d = _termin(con, art, g, termin, heute)
    alt = ausnahme(con, art, int(id), d)
    schluessel = alt["termin"] if alt else d.isoformat()
    wert, weg, bank = (alt["betrag"] if alt else None), 0, None
    if aktion == "betrag":
        if betrag in (None, ""):
            wert = None
        else:
            try:
                wert = abs(float(str(betrag).replace(",", ".")))
            except ValueError:
                raise TerminFehler(f"Ungültiger Betrag: {betrag}")
            if not 0 < wert < 1000000:
                raise TerminFehler("Bitte einen Betrag größer als 0 eingeben")
            wert = round(-wert if g["betrag"] < 0 else wert, 2)
    elif aktion in ("erledigt", "auslassen"):
        weg = 1
        if aktion == "erledigt" and bank_id not in (None, "", 0, "0"):
            b = con.execute("SELECT id, konto_id FROM buchungen WHERE id=? AND quelle='bank'", (int(bank_id),)).fetchone()
            if not b or b["konto_id"] != g["konto_id"]:
                raise TerminFehler("Diese Buchung passt nicht zum Konto")
            bank = b["id"]
            merken(con, bank, int(id) if art == "geplant" else None)
    else:
        raise TerminFehler(f"Unbekannte Aktion: {aktion}")
    con.execute("""INSERT OR REPLACE INTO termin_ausnahme (art, ref_id, termin, betrag, weg, bank_id, am)
                   VALUES (?,?,?,?,?,?,?)""", (art, int(id), schluessel, wert, weg, bank, _jetzt()))
    if art == "geplant":
        vorruecken(con)
    con.commit()
    return {"id": int(id), "art": art, "termin": d.isoformat(), "aktion": aktion, "betrag": wert}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
