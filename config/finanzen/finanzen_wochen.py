"""Wochenbudget und Ist-Abgleich der variablen Ausgaben.

Ablage in HA: /config/finanzen/finanzen_wochen.py
Wochenplan = Monatsplan / 4,33 (fester Faktor). Eine Woche gehört zu dem Monat, in dem ihr Montag liegt.
Nicht verbrauchtes (oder überzogenes) Budget abgeschlossener Wochen wird gleichmäßig auf die restlichen
Wochen desselben Monats verteilt. Ist je Kategorie = eigener Eintrag, sonst die Summe der Buchungen (Mo-So).
Die Monatsübersicht rechnet dagegen tagesgenau im Kalendermonat (wie E&A), Wochen über die Monatsgrenze anteilig.
"""
import datetime as dt
import importlib.util
import os
import sqlite3

FAKTOR = 4.33
WOCHEN_ZURUECK = 6
WOCHEN_VOR = 3

_kern = None


class WochenFehler(ValueError):
    pass


def _kern_modul():
    global _kern
    if _kern is None:
        pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_kern.py")
        spec = importlib.util.spec_from_file_location("finanzen_kern_w", pfad)
        _kern = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_kern)
    return _kern


def _schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS woche_ist (
        kategorie_id TEXT NOT NULL, wochen_start TEXT NOT NULL, betrag REAL NOT NULL, geaendert_am TEXT,
        PRIMARY KEY (kategorie_id, wochen_start))""")
    con.commit()


def _montag(d):
    return d - dt.timedelta(days=d.weekday())


def _kw(montag):
    return montag.isocalendar()[1]


def _variable_kategorien(con):
    return [dict(r) for r in con.execute(
        "SELECT id, name FROM kategorien WHERE gruppe='variabel' AND aktiv=1 ORDER BY sortierung")]


def _buchungen_woche(con, montag):
    von = montag.isoformat()
    bis = (montag + dt.timedelta(days=6)).isoformat()
    return {r["kategorie_id"]: round(-(r["s"] or 0.0), 2) for r in con.execute(
        """SELECT b.kategorie_id, SUM(b.betrag) s FROM buchungen b JOIN konten k ON k.id=b.konto_id
           JOIN kategorien c ON c.id=b.kategorie_id
           WHERE b.datum BETWEEN ? AND ? AND c.gruppe='variabel' AND k.typ NOT IN ('bargeld','karte')
           GROUP BY b.kategorie_id""", (von, bis))}


def _overrides(con, montag):
    return {r["kategorie_id"]: r["betrag"] for r in con.execute(
        "SELECT kategorie_id, betrag FROM woche_ist WHERE wochen_start=?", (montag.isoformat(),))}


def _basis(con, montag, cache):
    key = (montag.year, montag.month)
    if key not in cache:
        plan, _ = _kern_modul().plan_monat(con, montag.year, montag.month)
        cache[key] = plan
    return cache[key]


def _monats_montage(montag):
    """Alle Montage des Monats, zu dem diese Woche gehört."""
    erster = montag.replace(day=1)
    d = erster + dt.timedelta(days=(7 - erster.weekday()) % 7)
    liste = []
    while d.month == montag.month:
        liste.append(d)
        d += dt.timedelta(days=7)
    return liste


def _datenstart(con):
    r = con.execute("SELECT MIN(datum) FROM buchungen b JOIN konten k ON k.id=b.konto_id "
                    "WHERE k.typ NOT IN ('bargeld','karte')").fetchone()
    return dt.date.fromisoformat(r[0]) if r and r[0] else dt.date.max


def _woche(con, montag, heute, kats, cache, start):
    """Daten einer Woche inkl. Übertrag aus abgeschlossenen Wochen desselben Monats.

    Wochen vor dem ersten Umsatz in der Datenbank zählen nicht (kein Ist bekannt)."""
    montage = _monats_montage(montag)
    rest_wochen = len([m for m in montage if m >= montag])
    plan = _basis(con, montag, cache)
    zeilen, summe = [], {"basis": 0.0, "budget": 0.0, "ist": 0.0}
    vorher = [m for m in montage if m < montag and m + dt.timedelta(days=6) < heute
              and m + dt.timedelta(days=6) >= start]
    ist_vor = {m: ({**_buchungen_woche(con, m), **_overrides(con, m)}) for m in vorher}
    bu = _buchungen_woche(con, montag)
    ov = _overrides(con, montag)
    begonnen = montag <= heute and montag + dt.timedelta(days=6) >= start
    for k in kats:
        basis = (plan.get(k["id"]) or 0.0) / FAKTOR
        uebertrag = sum(((_basis(con, m, cache).get(k["id"]) or 0.0) / FAKTOR) - ist_vor[m].get(k["id"], 0.0)
                        for m in vorher)
        budget = basis + (uebertrag / rest_wochen if rest_wochen else 0.0)
        quelle, ist = "—", None
        if begonnen:
            if k["id"] in ov:
                quelle, ist = "manuell", ov[k["id"]]
            else:
                quelle, ist = "buchung", bu.get(k["id"], 0.0)
        if not basis and not ist and k["id"] not in ov:
            continue
        zeilen.append({
            "name": k["name"], "basis": round(basis, 2), "budget": round(budget, 2),
            "ist": None if ist is None else round(ist, 2), "quelle": quelle,
            "diff": None if ist is None else round(budget - ist, 2),
            "_key": {"kategorie": k["id"], "woche": montag.isoformat()}, "_q": {"ist": quelle}})
        summe["basis"] += basis
        summe["budget"] += budget
        summe["ist"] += ist or 0.0
    summe = {k: round(v, 2) for k, v in summe.items()}
    summe["diff"] = round(summe["budget"] - summe["ist"], 2) if begonnen else None
    sonntag = montag + dt.timedelta(days=6)
    return {
        "start": montag.isoformat(),
        "titel": f"KW {_kw(montag)} · {montag.day:02d}.{montag.month:02d}.–{sonntag.day:02d}.{sonntag.month:02d}.{sonntag.year}",
        "aktuell": montag == _montag(heute),
        "zeilen": zeilen, "summe": summe}


def _buchungen_zeitraum(con, von, bis):
    """Ist je variabler Kategorie zwischen von und bis (inklusive), gerechnet wie E&A."""
    return {r["kategorie_id"]: round(-(r["s"] or 0.0), 2) for r in con.execute(
        """SELECT b.kategorie_id, SUM(b.betrag) s FROM buchungen b JOIN konten k ON k.id=b.konto_id
           JOIN kategorien c ON c.id=b.kategorie_id
           WHERE b.datum BETWEEN ? AND ? AND c.gruppe='variabel' AND k.typ NOT IN ('bargeld','karte')
           GROUP BY b.kategorie_id""", (von.isoformat(), bis.isoformat()))}


def monat_uebersicht(con, heute, kats, cache):
    """Monatsbudget gegen Ist des Kalendermonats (tagesgenau wie E&A).

    Wochen über die Monatsgrenze zählen nur mit ihren Tagen im Monat. Ein eigener Wochen-Eintrag
    ersetzt die Buchungen seiner Woche; seine Abweichung zu den Buchungen geht anteilig nach Tagen ein."""
    erster = heute.replace(day=1)
    letzter = (erster + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    plan, _ = _kern_modul().plan_monat(con, heute.year, heute.month)
    ist = dict(_buchungen_zeitraum(con, erster, letzter))
    m = _montag(erster)
    while m <= min(letzter, heute):
        ov = _overrides(con, m)
        if ov:
            bu = _buchungen_woche(con, m)
            tage = (min(m + dt.timedelta(days=6), letzter) - max(m, erster)).days + 1
            for kid, wert in ov.items():
                ist[kid] = ist.get(kid, 0.0) + (wert - bu.get(kid, 0.0)) * tage / 7
        m += dt.timedelta(days=7)
    zeilen = []
    for k in kats:
        p, i = plan.get(k["id"]) or 0.0, ist.get(k["id"], 0.0)
        if not p:   # ohne Planwert (z. B. Geschenke) nicht in der Monatsübersicht
            continue
        zeilen.append({"name": k["name"], "plan": round(p, 2), "ist": round(i, 2), "rest": round(p - i, 2)})
    return {"titel": f"{_kern_modul()._MONATSNAMEN[heute.month - 1]} {heute.year}",
            "zeilen": zeilen,
            "summe": {"plan": round(sum(z["plan"] for z in zeilen), 2),
                      "ist": round(sum(z["ist"] for z in zeilen), 2),
                      "rest": round(sum(z["rest"] for z in zeilen), 2)}}


EXTRA_ID = "persoenliches_budget"   # nur Anzeige, gehört nicht zum Wochenbudget


def _summe_kat(con, kid, von, bis):
    r = con.execute("SELECT SUM(betrag) FROM buchungen WHERE kategorie_id=? AND datum BETWEEN ? AND ?",
                    (kid, von.isoformat(), bis.isoformat())).fetchone()
    return round(-(r[0] or 0.0), 2)


def persoenliches_budget(con, heute):
    """Zeile persönliches Budget (Luxus, nicht Alltag): Plan/Ist der Woche und des Monats, nur zur Anzeige."""
    name = con.execute("SELECT name FROM kategorien WHERE id=?", (EXTRA_ID,)).fetchone()
    if not name:
        return None
    erster = heute.replace(day=1)
    letzter = (erster + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)
    plan_m = (_kern_modul().plan_monat(con, heute.year, heute.month)[0].get(EXTRA_ID)) or 0.0
    montag = _montag(heute)
    ist_w = _summe_kat(con, EXTRA_ID, montag, montag + dt.timedelta(days=6))
    ist_m = _summe_kat(con, EXTRA_ID, erster, letzter)
    plan_w = plan_m / FAKTOR
    return {"name": f"{name[0]} (nicht im Wochenbudget)",
            "woche": {"plan": round(plan_w, 2), "ist": ist_w, "rest": round(plan_w - ist_w, 2)},
            "monat": {"plan": round(plan_m, 2), "ist": ist_m, "rest": round(plan_m - ist_m, 2)}}


def uebersicht(con, heute=None):
    _schema(con)
    heute = heute or dt.date.today()
    kats = _variable_kategorien(con)
    cache = {}
    datenstart = _datenstart(con)
    start = _montag(heute) - dt.timedelta(weeks=WOCHEN_ZURUECK)
    seiten = [_woche(con, start + dt.timedelta(weeks=i), heute, kats, cache, datenstart)
              for i in range(WOCHEN_ZURUECK + WOCHEN_VOR + 1)]
    return {"seiten": seiten, "aktuell": WOCHEN_ZURUECK, "monat": monat_uebersicht(con, heute, kats, cache),
            "extra": persoenliches_budget(con, heute),
            "berechnet": dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")}


def ist_setzen(con, kategorie, woche, betrag):
    """Ist einer Woche eintragen; leerer Betrag löscht den eigenen Eintrag (zurück auf Buchungen)."""
    _schema(con)
    kid = con.execute("SELECT id FROM kategorien WHERE gruppe='variabel' AND (id=? OR name=?)",
                      (kategorie, kategorie)).fetchone()
    if not kid:
        raise WochenFehler(f"Unbekannte variable Kategorie: {kategorie}")
    try:
        montag = _montag(dt.date.fromisoformat(str(woche)[:10]))
    except ValueError as err:
        raise WochenFehler(f"Ungültige Woche: {woche!r}") from err
    if montag > dt.date.today():
        raise WochenFehler("Für zukünftige Wochen kann noch kein Ist eingetragen werden")
    if betrag is None or str(betrag).strip() == "":
        con.execute("DELETE FROM woche_ist WHERE kategorie_id=? AND wochen_start=?", (kid[0], montag.isoformat()))
        aktion = "zurückgesetzt"
    else:
        try:
            wert = round(float(str(betrag).replace(",", ".").replace("€", "").strip()), 2)
        except ValueError as err:
            raise WochenFehler(f"Ungültiger Betrag: {betrag!r}") from err
        con.execute("INSERT OR REPLACE INTO woche_ist VALUES (?,?,?,?)",
                    (kid[0], montag.isoformat(), wert,
                     dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")))
        aktion = f"{wert:.2f}"
    con.commit()
    return {"kategorie": kid[0], "woche": montag.isoformat(), "ist": aktion}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
