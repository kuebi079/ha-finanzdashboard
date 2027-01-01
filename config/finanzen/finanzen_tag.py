"""Tagesvorschau: wiederkehrende Umsätze erkennen und den Kontostand Tag für Tag fortschreiben.

Ablage in HA: /config/finanzen/finanzen_tag.py
"""
import calendar
import datetime as dt
import importlib.util
import json
import os
import re
import sqlite3
import statistics

TAGE_ZURUECK = 30
TAGE_VOR = 120
WOCHENTAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
INTERVALLE = (1, 2, 3, 6, 12)
KONTO_TYPEN = ("giro", "gemeinschaft")

DDL = """CREATE TABLE IF NOT EXISTS serien (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    konto_id TEXT NOT NULL,
    schluessel TEXT NOT NULL,
    vorzeichen INTEGER NOT NULL,
    name TEXT,
    betrag REAL NOT NULL,
    intervall INTEGER NOT NULL,
    tag INTEGER NOT NULL,
    letzte TEXT NOT NULL,
    anzahl INTEGER NOT NULL,
    kategorie_id TEXT,
    gesperrt INTEGER NOT NULL DEFAULT 0,
    ende_ab TEXT
)"""


class TagFehler(ValueError):
    pass


def _tabelle(con):
    con.execute(DDL)
    spalten = [r[1] for r in con.execute("PRAGMA table_info(serien)")]
    if "ende_ab" not in spalten:
        con.execute("ALTER TABLE serien ADD COLUMN ende_ab TEXT")
        con.commit()


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _datum(text):
    return dt.date.fromisoformat(str(text)[:10])


def _plus_monate(datum, n, tag):
    idx = datum.year * 12 + (datum.month - 1) + n
    j, m = idx // 12, idx % 12 + 1
    return dt.date(j, m, min(tag, calendar.monthrange(j, m)[1]))


ULTIMO = 31   # Serien-Tag „letzter Bankarbeitstag des Monats“
VORLETZT = 32 # Serien-Tag „vorletzter Arbeitstag des Monats“ (Gehalt)
ULTIMO_BELEGE = 3


def _ultimo(jahr, monat):
    """Letzter Bankarbeitstag eines Monats."""
    bk = _bankkal()
    d = dt.date(jahr, monat, calendar.monthrange(jahr, monat)[1])
    while not bk.ist_bankarbeitstag(d):
        d -= dt.timedelta(days=1)
    return d


def _vorletzter(jahr, monat):
    """Gehaltstermin: vorletzter Arbeitstag des Monats.  Anders als im Zahlungsverkehr zählt Silvester als
    Arbeitstag mit (Gehalt Dezember 2026 kam am 30.12.)."""
    bk = _bankkal()
    d = dt.date(jahr, monat, calendar.monthrange(jahr, monat)[1])
    gefunden = 0
    while True:
        if bk.ist_bankarbeitstag(d) or (d.month == 12 and d.day == 31 and d.weekday() < 5):
            gefunden += 1
            if gefunden == 2:
                return d
        d -= dt.timedelta(days=1)


def _norm(text):
    """Vergleichsform: nur Buchstaben und Ziffern (macht 'CO. KG' und 'CO.KG' gleich)."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


_BANKKAL = []


def _bankkal():
    """Bankkalender (Wochenende und Bankfeiertage rücken auf den nächsten Bankarbeitstag)."""
    if not _BANKKAL:   # einmal laden, nicht bei jedem Aufruf
        pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_bankkalender.py")
        spec = importlib.util.spec_from_file_location("finanzen_bankkalender_tag", pfad)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _BANKKAL.append(mod)
    return _BANKKAL[0]


def _geplant_modul():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_geplant.py")
    spec = importlib.util.spec_from_file_location("finanzen_geplant_tag", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _termin_modul():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_termin.py")
    spec = importlib.util.spec_from_file_location("finanzen_termin_tag", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _geplant_teile_modul():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_geplant_teile.py")
    spec = importlib.util.spec_from_file_location("finanzen_geplant_teile_tag", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _schluessel(gegenpartei, zweck):
    name = (gegenpartei or "").strip().lower()
    if not name:
        name = (zweck or "").strip().lower()[:30]
    return name


# --------------------------------------------------------------------------- Erkennung
def _cluster(eintraege):
    """Gleicher Name + Vorzeichen, nach Betragshöhe getrennt (z. B. zwei Verträge beim selben Anbieter)."""
    eintraege = sorted(eintraege, key=lambda e: abs(e["betrag"]))
    gruppen, aktuell, basis = [], [], None
    for e in eintraege:
        wert = abs(e["betrag"])
        if basis is None or wert <= basis * 1.15 + 0.5:
            aktuell.append(e)
            basis = basis if basis is not None else wert
        else:
            gruppen.append(aktuell)
            aktuell, basis = [e], wert
    if aktuell:
        gruppen.append(aktuell)
    return gruppen


def _serie_aus(eintraege):
    eintraege = sorted(eintraege, key=lambda e: e["datum"])
    daten = [_datum(e["datum"]) for e in eintraege]
    if len(daten) < 2:
        return None
    letzte_daten = daten[-7:]
    diffs = [(b - a).days for a, b in zip(letzte_daten, letzte_daten[1:])]
    median = statistics.median(diffs)
    for tage_takt in (7, 14):
        if len(daten) >= 4 and len(diffs) >= 3 and all(abs(d - tage_takt) <= 1 for d in diffs):
            return {
                "betrag": round(statistics.median([e["betrag"] for e in eintraege[-3:]]), 2),
                "intervall": -tage_takt, "tag": daten[-1].day, "letzte": daten[-1].isoformat(),
                "anzahl": len(daten),
                "name": eintraege[-1]["gegenpartei"] or eintraege[-1]["verwendungszweck"] or "?",
                "kategorie_id": eintraege[-1]["kategorie_id"]}
    m = round(median / 30.44)
    if m not in INTERVALLE:
        return None
    if m <= 3 and len(daten) < 3:
        return None
    toleranz = 6 + 2 * (m - 1)
    if any(abs(d - m * 30.44) > toleranz for d in diffs):
        return None
    betraege = [e["betrag"] for e in eintraege[-3:]]
    ultimo = len(daten) >= ULTIMO_BELEGE and all(d == _ultimo(d.year, d.month) for d in daten[-ULTIMO_BELEGE:])
    return {
        "betrag": round(statistics.median(betraege), 2),
        "intervall": m,
        "tag": ULTIMO if ultimo else int(statistics.median([d.day for d in letzte_daten])),
        "letzte": daten[-1].isoformat(),
        "anzahl": len(daten),
        "name": eintraege[-1]["gegenpartei"] or eintraege[-1]["verwendungszweck"] or "?",
        "kategorie_id": eintraege[-1]["kategorie_id"],
    }


def serien_erkennen(con):
    """Wiederkehrende Bankumsätze finden und in der Tabelle serien pflegen (gesperrte bleiben gesperrt)."""
    _tabelle(con)
    platzhalter = ",".join("?" for _ in KONTO_TYPEN)
    konten = [r["id"] for r in con.execute(f"SELECT id FROM konten WHERE typ IN ({platzhalter})", KONTO_TYPEN)]
    neu, aktualisiert = 0, 0
    gehalt = {r[0] for r in con.execute("SELECT id FROM kategorien WHERE name=?", (GEHALT_KATEGORIE,))}
    for konto in konten:
        zeilen = con.execute(
            """SELECT datum, betrag, gegenpartei, verwendungszweck, kategorie_id FROM buchungen
               WHERE konto_id=? AND quelle='bank' ORDER BY datum""", (konto,)).fetchall()
        gruppen = {}
        for z in zeilen:
            if not z["betrag"]:
                continue
            schluessel = _schluessel(z["gegenpartei"], z["verwendungszweck"])
            if not schluessel:
                continue
            gruppen.setdefault((_norm(schluessel) or schluessel, 1 if z["betrag"] > 0 else -1), []).append(dict(z))
        for (schluessel, vorzeichen), eintraege in gruppen.items():
            for teil in _cluster(eintraege):
                s = _serie_aus(teil)
                if not s:
                    continue
                if vorzeichen > 0 and s["intervall"] == 1 and s["tag"] >= GEHALT_AB_TAG and s["kategorie_id"] in gehalt:
                    s["tag"] = VORLETZT   # Gehalt: am vorletzten Arbeitstag des Monats erwartet (lieber früh als spät)
                vorhanden = None
                for r in con.execute("SELECT * FROM serien WHERE konto_id=? AND vorzeichen=?", (konto, vorzeichen)):
                    if (_norm(r["schluessel"]) or r["schluessel"]) != schluessel:
                        continue
                    if abs(r["betrag"] - s["betrag"]) <= abs(r["betrag"]) * 0.1 + 0.5:
                        vorhanden = r
                        break
                if vorhanden:
                    con.execute("""UPDATE serien SET name=?, betrag=?, intervall=?, tag=?, letzte=?, anzahl=?,
                                   kategorie_id=? WHERE id=?""",
                                (s["name"], s["betrag"], s["intervall"], s["tag"], s["letzte"], s["anzahl"],
                                 s["kategorie_id"], vorhanden["id"]))
                    aktualisiert += 1
                else:
                    con.execute("""INSERT INTO serien (konto_id, schluessel, vorzeichen, name, betrag, intervall,
                                   tag, letzte, anzahl, kategorie_id) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                                (konto, schluessel, vorzeichen, s["name"], s["betrag"], s["intervall"], s["tag"],
                                 s["letzte"], s["anzahl"], s["kategorie_id"]))
                    neu += 1
    con.commit()
    return {"neu": neu, "aktualisiert": aktualisiert}


def serie_umschalten(con, serie_id, ab=None):
    """Sperrt oder entsperrt eine Serie.  Mit 'ab' (Datum, zählt als Monatserster) läuft sie bis dahin
    weiter und wird ab diesem Monat nicht mehr erwartet.  Entsperren löscht Sperre und Enddatum."""
    _tabelle(con)
    r = con.execute("SELECT id, gesperrt, ende_ab, name FROM serien WHERE id=?", (int(serie_id),)).fetchone()
    if not r:
        raise TagFehler(f"Serie {int(serie_id)} existiert nicht")
    if r["gesperrt"] or r["ende_ab"]:
        con.execute("UPDATE serien SET gesperrt=0, ende_ab=NULL WHERE id=?", (r["id"],))
        con.commit()
        return {"id": r["id"], "name": r["name"], "gesperrt": False, "ende_ab": None}
    erster = None
    if ab and str(ab) not in ("", "unknown", "unavailable", "None"):
        d = _datum(ab)
        erster = d.replace(day=1)
        if erster <= dt.date.today().replace(day=1):
            erster = None   # Monat ist schon erreicht -> sofort sperren
    if erster:
        con.execute("UPDATE serien SET ende_ab=? WHERE id=?", (erster.isoformat(), r["id"]))
    else:
        con.execute("UPDATE serien SET gesperrt=1 WHERE id=?", (r["id"],))
    con.commit()
    return {"id": r["id"], "name": r["name"], "gesperrt": erster is None,
            "ende_ab": erster.isoformat() if erster else None}


def _ohne_teile(con, alias=""):
    """SQL-Bedingung, die Hilfszeilen aufgeteilter Umsätze (finanzen_aufteilen, Spalte teil_von) ausschließt."""
    if any(r[1] == "teil_von" for r in con.execute("PRAGMA table_info(buchungen)")):
        return f" AND {alias}teil_von IS NULL"
    return ""


def manuelle_abgleichen(con):
    """Selbst nachgetragene Zukunftsbuchungen entfernen, sobald der echte Bankumsatz da ist."""
    entfernt = 0
    heute = dt.date.today()
    for m in con.execute(
            f"""SELECT b.* FROM buchungen b JOIN konten k ON k.id=b.konto_id
               WHERE b.quelle='manuell' AND k.typ IN ('giro','gemeinschaft') AND b.datum<=?{_ohne_teile(con, 'b.')}""",
            (heute.isoformat(),)).fetchall():
        if not m["erstellt_am"] or m["datum"] <= str(m["erstellt_am"])[:10]:
            continue   # nur Buchungen, die als Zukunftsbuchung angelegt wurden
        von = (_datum(m["datum"]) - dt.timedelta(days=5)).isoformat()
        bis = (_datum(m["datum"]) + dt.timedelta(days=5)).isoformat()
        treffer = con.execute(
            """SELECT id FROM buchungen WHERE quelle='bank' AND konto_id=? AND datum BETWEEN ? AND ?
               AND ABS(betrag-?)<0.005""", (m["konto_id"], von, bis, m["betrag"])).fetchone()
        if treffer:
            con.execute("DELETE FROM buchungen WHERE id=?", (m["id"],))
            con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?,?,?,?,?,NULL)",
                        (_jetzt(), "zukunftsbuchung_abgeglichen", "buchungen", str(m["id"]),
                         json.dumps(dict(m), ensure_ascii=False, default=str)))
            entfernt += 1
    con.commit()
    return {"entfernt": entfernt}


# --------------------------------------------------------------------------- Freitagssparen
FREITAG_KONTO = "giro"
# ANPASSEN: eigene Namen auf dem Konto (wie in finanzen_bank.py)
EIGENER_NAME = re.compile(r"mustermann|\bmuster\b", re.I)


def _eigener_name(name):
    return bool(name) and EIGENER_NAME.search(name) is not None

FREITAG_KATEGORIE = "Sparen + Anlegen"


def _freitag_betrag(d):
    """Erster Freitag des Jahres = 1 Euro, jede Woche 1 Euro mehr, höchstens 52 Euro."""
    erster = dt.date(d.year, 1, 1)
    erster += dt.timedelta(days=(4 - erster.weekday()) % 7)
    return min(52, (d - erster).days // 7 + 1)


def _freitage(von, bis):
    d = von + dt.timedelta(days=(4 - von.weekday()) % 7)
    while d <= bis:
        yield d, _freitag_betrag(d)
        d += dt.timedelta(days=7)


def freitagssparen_zuordnen(con):
    """Bisherige Freitagsüberweisungen (Betrag = Freitagsnummer) der Kategorie Sparen + Anlegen zuordnen."""
    kat = con.execute("SELECT id FROM kategorien WHERE name=?", (FREITAG_KATEGORIE,)).fetchone()
    if not kat:
        return {"zugeordnet": 0}
    n = 0
    for b in con.execute(
            """SELECT id, datum, betrag, gegenpartei, kategorie_id, kategorie_quelle FROM buchungen
               WHERE konto_id=? AND quelle='bank' AND betrag<0""", (FREITAG_KONTO,)).fetchall():
        d = _datum(b["datum"])
        if d.weekday() != 4 or not _eigener_name(b["gegenpartei"]):
            continue
        if abs(abs(b["betrag"]) - _freitag_betrag(d)) > 0.001 or b["kategorie_id"] == kat["id"]:
            continue
        if b["kategorie_id"] in (None, "umbuchung") and b["kategorie_quelle"] != "manuell":
            con.execute("UPDATE buchungen SET kategorie_id=?, kategorie_quelle='regel', geaendert_am=? WHERE id=?",
                        (kat["id"], _jetzt(), b["id"]))
            n += 1
    con.commit()
    return {"zugeordnet": n}


# --------------------------------------------------------------------------- Gehalt
GEHALT_KATEGORIE = "Gehalt"   # Name der Gehalts-Kategorie; Serien dieser Kategorie nehmen den E&A-Betrag des Folgemonats (siehe unten)
GEHALT_AB_TAG = 20            # Zahlungen ab diesem Tag des Monats gehören in E&A zum Folgemonat (Gehalt kommt am Monatsende); 32 = aus
_PLAN_CACHE = {}


def _serienbetrag(con, s, d, kategorien):
    """Erwarteter Betrag einer Serie am Tag d. Gehalt vom Monatsende zählt in E&A zum Folgemonat: dann gilt dessen Planbetrag
    statt des Serienbetrags (Dezember-Gehalt = E&A Januar). Ohne Planbetrag bleibt der Serienbetrag."""
    betrag = round(s["betrag"], 2)
    if s["betrag"] <= 0 or kategorien.get(s["kategorie_id"]) != GEHALT_KATEGORIE or d.day < GEHALT_AB_TAG:
        return betrag
    j, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    try:
        if (j, m) not in _PLAN_CACHE:
            pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_kern.py")
            spec = importlib.util.spec_from_file_location("finanzen_kern_tag", pfad)
            kern = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(kern)
            _PLAN_CACHE[(j, m)] = kern.plan_monat(con, j, m)[0]
        plan = _PLAN_CACHE[(j, m)].get(s["kategorie_id"])
    except Exception:
        return betrag
    return round(plan, 2) if plan and plan > 0 else betrag


# --------------------------------------------------------------------------- Vorschau
def _anker_saldo(con, konto_id):
    r = con.execute(
        """SELECT saldo FROM salden WHERE konto_id=? AND quelle IN ('bank','manuell')
           ORDER BY datum DESC, CASE quelle WHEN 'bank' THEN 0 ELSE 1 END LIMIT 1""", (konto_id,)).fetchone()
    return r["saldo"] if r else None


def _label(d):
    return f"{WOCHENTAGE[d.weekday()]} {d.day:02d}.{d.month:02d}."


def _naechste_vorkommen(serie, heute, ende):
    """Erwartete Termine einer Serie zwischen heute und ende."""
    letzte = _datum(serie["letzte"])
    m, tag = serie["intervall"], serie["tag"]
    ergebnis, k = [], 1
    takt = -m if m < 0 else 30.44 * m
    erste = letzte + dt.timedelta(days=-m) if m < 0 else _plus_monate(letzte, m, tag)
    if (heute - erste).days > max(10, 0.5 * takt):
        return []   # Serie ist offenbar ausgelaufen
    bk = _bankkal()
    while True:
        d = letzte + dt.timedelta(days=k * -m) if m < 0 else _plus_monate(letzte, k * m, tag)
        if d > ende:
            break
        if m > 0 and tag == ULTIMO:
            d = _ultimo(d.year, d.month)     # Ultimo-Abbuchung rückt zurück, nicht vor
        elif m > 0 and tag == VORLETZT:
            d = _vorletzter(d.year, d.month)
        else:
            d = bk.naechster_bankarbeitstag(d)   # Wochenende/Bankfeiertag: Bank bucht am nächsten Bankarbeitstag
        if d > ende:
            break
        if d >= heute:
            ergebnis.append((d, False))
        elif (heute - d).days <= 3:
            ergebnis.append((heute, True))   # leicht überfällig: heute erwartet
        k += 1
    return ergebnis


def _extra_gegenbuchungen(con, geplant, voll, heute, ende):
    """Optional (nur wenn finanzen_geplant.GEGENKONTO gepflegt ist): Abgänge, die auf einem Extra-Konto ohne Bankanbindung
    vorgemerkt sind, erscheinen als Zugang auf dem Konto, auf das das Geld fließt. Gespeichert ist der Eintrag nur einmal,
    auf dem Extra-Konto; er verschwindet, sobald der echte Zugang gebucht ist (finanzen_geplant.abgleichen).
    Verändert voll (Ergebnis von vorschau) direkt."""
    iso = heute.isoformat()
    namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM konten")}
    kategorien = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM kategorien")}
    delta = {}
    for extra_id, ziel in getattr(geplant, "GEGENKONTO", {}).items():
        if ziel not in voll:
            continue
        tage = {t["d"]: t for t in voll[ziel]["tage"]}
        for d, g, _vorg in geplant.posten(con, extra_id, heute, ende):
            tag = tage.get(d.isoformat())
            if tag is None or g["betrag"] >= 0:
                continue
            tag["p"].append({"t": f"Zugang von {namen.get(extra_id, extra_id)}: {g['text']}", "b": round(-g["betrag"], 2),
                             "k": kategorien.get(g["kategorie_id"], ""), "a": "gegenbuchung"})
            delta.setdefault(ziel, {})[tag["d"]] = delta.setdefault(ziel, {}).get(tag["d"], 0.0) - g["betrag"]
    for kid, dd in delta.items():
        lauf = 0.0
        for t in voll[kid]["tage"]:
            if t["d"] >= iso:       # heute eingeschlossen: vorgemerkte Einträge wirken schon heute
                lauf += dd.get(t["d"], 0.0)
                t["s"] = round(t["s"] + lauf, 2)
                t["p"].sort(key=lambda x: -x["b"])


def vorschau(con, heute=None):
    """Tag-für-Tag-Vorschau je Girokonto/Gemeinschaftskonto (30 Tage zurück bis 120 Tage voraus)."""
    _tabelle(con)
    _PLAN_CACHE.clear()
    heute = heute or dt.date.today()
    start = heute - dt.timedelta(days=TAGE_ZURUECK)
    ende = heute + dt.timedelta(days=TAGE_VOR)
    kategorien = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM kategorien")}
    platzhalter = ",".join("?" for _ in KONTO_TYPEN)
    konten = con.execute(f"SELECT id, name FROM konten WHERE aktiv=1 AND typ IN ({platzhalter}) ORDER BY sortierung",
                         KONTO_TYPEN).fetchall()
    geplant = _geplant_modul()
    ergebnis, namen = {}, {}
    for k in konten:
        saldo = _anker_saldo(con, k["id"])
        if saldo is None:
            continue
        tage = {start + dt.timedelta(days=i): [] for i in range((ende - start).days + 1)}
        # Vergangenheit und heute: echte Umsätze
        for b in con.execute(
                f"""SELECT datum, betrag, gegenpartei, verwendungszweck, kategorie_id, quelle FROM buchungen
                   WHERE konto_id=? AND datum BETWEEN ? AND ? AND (quelle='bank' OR datum<=?){_ohne_teile(con)}""",
                (k["id"], start.isoformat(), heute.isoformat(), heute.isoformat())):
            tage[_datum(b["datum"])].append({
                "t": b["gegenpartei"] or b["verwendungszweck"] or "?", "b": round(b["betrag"], 2),
                "k": kategorien.get(b["kategorie_id"], ""), "a": "bank" if b["quelle"] == "bank" else "manuell"})
        # Zukunft: selbst nachgetragene Buchungen
        fest = []
        for b in con.execute(
                """SELECT datum, betrag, gegenpartei, verwendungszweck, kategorie_id FROM buchungen
                   WHERE konto_id=? AND quelle='manuell' AND datum>? AND datum<=?""",
                (k["id"], heute.isoformat(), ende.isoformat())):
            d = _datum(b["datum"])
            fest.append((d, dict(b)))
            tage[d].append({"t": b["gegenpartei"] or b["verwendungszweck"] or "?", "b": round(b["betrag"], 2),
                            "k": kategorien.get(b["kategorie_id"], ""), "a": "manuell"})
        # Geplante und vorgemerkte Umsätze (eigene Einträge, bis der Bankumsatz erscheint)
        vorgemerkt = 0.0
        for d, g, vorg in geplant.posten(con, k["id"], heute, ende):
            if d > ende:
                continue
            tage[d].append({"t": g["text"], "b": round(g["betrag"], 2),
                            "k": kategorien.get(g["kategorie_id"], ""), "a": "vorgemerkt" if vorg else "geplant"})
            if d <= heute:
                vorgemerkt += g["betrag"]
            else:
                fest.append((d, {"betrag": g["betrag"], "gegenpartei": g["text"], "verwendungszweck": None, "nur_name": True}))
        # Zukunft: erkannte Serien
        for s in con.execute("SELECT * FROM serien WHERE konto_id=? AND gesperrt=0", (k["id"],)):
            for d, ueberfaellig in _naechste_vorkommen(s, heute, ende):
                if s["ende_ab"] and d.isoformat() >= s["ende_ab"]:
                    continue   # Serie endet ab diesem Monat
                if ueberfaellig:
                    # schon gebucht (gleicher Name oder gleicher Betrag in den letzten Tagen)? Dann nicht nochmal erwarten
                    bereits = False
                    for tt in range(0, 6):
                        for p in tage.get(heute - dt.timedelta(days=tt), []):
                            if p["a"] == "bank" and (p["b"] > 0) == (s["betrag"] > 0) and (
                                    abs(p["b"] - s["betrag"]) <= abs(s["betrag"]) * 0.02 + 0.01
                                    or (_norm(p["t"]) == _norm(s["schluessel"]) and abs(p["b"] - s["betrag"]) <= abs(s["betrag"]) * 0.15)):
                                bereits = True
                    if bereits:
                        continue
                doppelt = False
                for fd, fb in fest:
                    gleicher_name = (_norm(_schluessel(fb["gegenpartei"], fb["verwendungszweck"])) == _norm(s["schluessel"]))
                    aehnlich = abs(fb["betrag"] - s["betrag"]) <= abs(s["betrag"]) * (0.005 if fb.get("nur_name") else 0.15)
                    if abs((fd - d).days) <= 5 and (fb["betrag"] > 0) == (s["betrag"] > 0) and (gleicher_name or aehnlich):
                        doppelt = True
                        break
                if doppelt:
                    continue
                tage[d].append({"t": s["name"], "b": _serienbetrag(con, s, d, kategorien),
                                "k": kategorien.get(s["kategorie_id"], ""),
                                "a": "erwartet" if ueberfaellig else "serie", "i": s["id"]})
        # Zukunft: Freitagssparen (nur Girokonto)
        if k["id"] == FREITAG_KONTO:
            bk = _bankkal()
            for d, betrag in _freitage(heute, ende):
                d = bk.naechster_bankarbeitstag(d)   # Karfreitag, 25.12., 1.1.: Überweisung läuft am nächsten Bankarbeitstag
                if d > ende:
                    continue
                if d == heute and any(p["a"] == "bank" and abs(p["b"] + betrag) < 0.001 for p in tage[d]):
                    continue
                tage[d].append({"t": "Freitagssparen", "b": -float(betrag), "k": FREITAG_KATEGORIE, "a": "serie"})
        # Serien: von geplanten Einträgen abgedeckte ausblenden, Ausnahmen je Termin anwenden
        _termin_modul().serien_anpassen(con, tage)
        # Salden: rückwärts aus dem Bankstand, vorwärts aus den erwarteten Posten
        liste = []
        lauf = saldo
        rueck = {}
        for i in range(0, TAGE_ZURUECK + 1):
            d = heute - dt.timedelta(days=i)
            rueck[d] = lauf
            echte = sum(p["b"] for p in tage[d] if p["a"] == "bank")
            lauf = round(lauf - echte, 2)
        lauf = round(saldo + vorgemerkt, 2)
        for i in range((ende - start).days + 1):
            d = start + dt.timedelta(days=i)
            if d <= heute:
                s_tag = rueck[d] if d < heute else round(rueck[d] + vorgemerkt, 2)
            else:
                lauf = round(lauf + sum(p["b"] for p in tage[d]), 2)
                s_tag = lauf
            posten = sorted(tage[d], key=lambda p: -p["b"])
            liste.append({"d": d.isoformat(), "l": _label(d), "s": round(s_tag, 2), "p": posten})
        if not any(t["p"] for t in liste):
            continue   # Konto ohne Umsätze und Serien (z. B. Hauskonto) nicht aufführen
        namen[k["name"]] = k["id"]
        ergebnis[k["id"]] = {"name": k["name"], "start": TAGE_ZURUECK, "tage": liste}
    try:   # Abgänge auf Extra-Konten als Zugang auf dem Gegenkonto (nur mit gepflegter finanzen_geplant.GEGENKONTO)
        _extra_gegenbuchungen(con, geplant, ergebnis, heute, ende)
    except Exception:
        pass
    serien = []
    for s in con.execute("""SELECT s.*, k.name AS konto FROM serien s JOIN konten k ON k.id=s.konto_id
                            ORDER BY s.gesperrt, s.konto_id, s.betrag"""):
        n = _naechste_vorkommen(s, heute, heute + dt.timedelta(days=400))
        serien.append({"id": s["id"], "konto": s["konto"], "name": s["name"], "betrag": s["betrag"],
                       "alle": (f"{-s['intervall']} Tage" if s["intervall"] < 0 else f"{s['intervall']} Mon."), "naechste": n[0][0].isoformat() if n else "–",
                       "status": "gesperrt" if s["gesperrt"] else (
                           f"aktiv, endet ab {_datum(s['ende_ab']).strftime('%m/%Y')}" if s["ende_ab"] and n else (
                               "aktiv" if n else "beendet?"))})
    return {"namen": namen, "konten": ergebnis, "serien": serien, "berechnet": _jetzt()}


def alles(con):
    """Abgleich, Erkennung und Vorschau in einem Durchlauf."""
    a = manuelle_abgleichen(con)
    a["geplant_entfernt"] = _geplant_modul().abgleichen(con)["entfernt"]
    try:   # Aufteilung einer Vormerkung: den Bankumsatz genauso aufteilen, sobald er da ist (Modul optional)
        a["geplant_teile"] = _geplant_teile_modul().abarbeiten(con)
    except Exception:
        a["geplant_teile"] = []
    freitagssparen_zuordnen(con)
    e = serien_erkennen(con)
    v = vorschau(con)
    v["abgleich"] = a
    v["erkennung"] = e
    return v


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
