"""Finanzen-Kern: Datenzugriff, Buchungen, Planwerte und Kontostands-Prognose.

Reines Python (keine Home-Assistant-Abhängigkeit). Wird von pyscript/finanzen.py
über task.executor aufgerufen, damit die SQLite-Zugriffe HA nicht blockieren.
Ablage in HA: /config/finanzen/finanzen_kern.py
"""
import calendar
import datetime as dt
import json
import sqlite3

LIQUIDE_TYPEN = ("giro", "tagesgeld", "gemeinschaft", "kreditkarte", "bargeld", "karte")
VIRTUELLE_TYPEN = ("bargeld", "karte")   # Bargeld/Karten ohne Bankanbindung: zählen nicht in die Ist-Werte
AUSGABE_GRUPPEN = ("fixkosten", "gk_umlage", "rueckstellung", "sparen", "kredit", "erstattung")
# Kategorien, deren Zahlungseingang im Vormonat (vorletzter Arbeitstag) zum Budget des Folgemonats zählt
VERSATZ_KATEGORIEN = ("gehalt",)
# Kategorien, die in E&A bei den Fixkosten stehen, aber Teil des Spielraums sind
SPIELRAUM_KATEGORIEN = ("persoenliches_budget",)
GRUPPEN_NAMEN = {
    "einnahme": "Einnahmen",
    "fixkosten": "Fixkosten",
    "gk_umlage": "Umlagen Gem./Hauskonto",
    "rueckstellung": "Rückstellungen",
    "sparen": "Sparen & Anlegen",
    "kredit": "Kredite",
    "erstattung": "Erstattungen",
    "variabel": "Variable Ausgaben",
    "umbuchung": "Umbuchungen",
}


class FinanzFehler(ValueError):
    """Fachlicher Fehler (ungültige Eingabe), wird dem Benutzer angezeigt."""


# --------------------------------------------------------------------------- Basis
def verbinden(db_pfad):
    con = sqlite3.connect(db_pfad, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def _jetzt():
    return dt.datetime.now().isoformat(timespec="seconds")


def _datum(wert, feld="datum"):
    if isinstance(wert, dt.date):
        return wert.isoformat()[:10]
    try:
        return dt.date.fromisoformat(str(wert)[:10]).isoformat()
    except ValueError as err:
        raise FinanzFehler(f"Ungültiges {feld}: {wert!r} (erwartet JJJJ-MM-TT)") from err


def _betrag(wert, feld="betrag"):
    try:
        return round(float(str(wert).replace(",", ".")), 2)
    except (TypeError, ValueError) as err:
        raise FinanzFehler(f"Ungültiger {feld}: {wert!r}") from err


def _monatsende(jahr, monat):
    return dt.date(jahr, monat, calendar.monthrange(jahr, monat)[1])


def _monat_plus(jahr, monat, n):
    idx = jahr * 12 + (monat - 1) + n
    return idx // 12, idx % 12 + 1


def _virtuell_saldo(con, konto_id):
    """Saldo eines Bargeld-/Karten-Kontos = Summe seiner Buchungen bis heute."""
    r = con.execute("SELECT typ FROM konten WHERE id=?", (konto_id,)).fetchone()
    if not r or r["typ"] not in VIRTUELLE_TYPEN:
        return
    heute = dt.date.today().isoformat()
    summe = con.execute("SELECT COALESCE(SUM(betrag),0) FROM buchungen WHERE konto_id=? AND datum<=?",
                        (konto_id, heute)).fetchone()[0]
    con.execute("INSERT OR REPLACE INTO salden VALUES (?,?,?, 'manuell')", (konto_id, heute, round(summe, 2)))


def _protokoll(con, aktion, tabelle, schluessel, alt, neu):
    con.execute(
        "INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?,?,?,?,?,?)",
        (_jetzt(), aktion, tabelle, str(schluessel),
         json.dumps(alt, ensure_ascii=False, default=str) if alt is not None else None,
         json.dumps(neu, ensure_ascii=False, default=str) if neu is not None else None))


def _pruefe_konto(con, konto_id):
    if not con.execute("SELECT 1 FROM konten WHERE id=?", (konto_id,)).fetchone():
        raise FinanzFehler(f"Unbekanntes Konto: {konto_id}")


def _haupt_und_anzeige(con, kat_id):
    """(Hauptkategorie, Anzeige-Kategorie) zu einer gewählten Kategorie (siehe finanzen_kat_neu).
    Anzeige = None: es gilt die Hauptkategorie selbst; Anzeige = False: die Spalten gibt es noch nicht."""
    if not kat_id:
        return kat_id, None
    if "anzeige_id" not in [r[1] for r in con.execute("PRAGMA table_info(buchungen)")] \
            or "haupt_id" not in [r[1] for r in con.execute("PRAGMA table_info(kategorien)")]:
        return kat_id, False
    r = con.execute("SELECT haupt_id FROM kategorien WHERE id=?", (kat_id,)).fetchone()
    if r and r[0]:
        return r[0], kat_id
    return kat_id, None


def _pruefe_kategorie(con, kategorie_id):
    if kategorie_id and not con.execute("SELECT 1 FROM kategorien WHERE id=?", (kategorie_id,)).fetchone():
        raise FinanzFehler(f"Unbekannte Kategorie: {kategorie_id}")


# --------------------------------------------------------------------------- Stammdaten
def konten(con, nur_aktive=True):
    sql = "SELECT * FROM konten" + (" WHERE aktiv=1" if nur_aktive else "") + " ORDER BY sortierung"
    return [dict(r) for r in con.execute(sql)]


def kategorien(con):
    return [dict(r) for r in con.execute("SELECT * FROM kategorien WHERE aktiv=1 ORDER BY sortierung")]


def _konto_id_aus_name(con, wert):
    """Erlaubt Eingabe per ID oder Anzeigename (für input_select)."""
    if wert is None:
        return None
    r = con.execute("SELECT id FROM konten WHERE id=? OR name=?", (wert, wert)).fetchone()
    if not r:
        raise FinanzFehler(f"Unbekanntes Konto: {wert}")
    return r["id"]


def _kategorie_id_aus_name(con, wert):
    if wert in (None, "", "—", "(keine)"):
        return None
    r = con.execute("SELECT id FROM kategorien WHERE id=? OR name=?", (wert, wert)).fetchone()
    if not r:
        raise FinanzFehler(f"Unbekannte Kategorie: {wert}")
    return r["id"]


# --------------------------------------------------------------------------- Plan
def _plan_jahre(con):
    return [r[0] for r in con.execute("SELECT DISTINCT jahr FROM plan ORDER BY jahr")]


def plan_monat(con, jahr, monat):
    """Planwerte {kategorie_id: betrag} für einen Monat.

    Jahre ohne eigenen Plan werden mit dem letzten vorhandenen Planjahr
    (gleicher Kalendermonat) fortgeschrieben. Rückgabe: (werte, quelle_jahr)."""
    jahre = _plan_jahre(con)
    if not jahre:
        return {}, None
    quelle = jahr if jahr in jahre else (max(j for j in jahre if j <= jahr) if any(j <= jahr for j in jahre) else min(jahre))
    werte = {r["kategorie_id"]: r["betrag"] for r in con.execute(
        "SELECT kategorie_id, betrag FROM plan WHERE jahr=? AND monat=?", (quelle, monat))}
    return werte, quelle


def planwert_setzen(con, jahr, monat, kategorie, betrag, bis_jahresende=False):
    jahr, monat = int(jahr), int(monat)
    if not 1 <= monat <= 12:
        raise FinanzFehler("Monat muss zwischen 1 und 12 liegen")
    kat = _kategorie_id_aus_name(con, kategorie)
    if not kat:
        raise FinanzFehler("Kategorie fehlt")
    betrag = _betrag(betrag)
    geaendert = []
    for m in range(monat, 13 if bis_jahresende else monat + 1):
        alt = con.execute("SELECT betrag FROM plan WHERE jahr=? AND monat=? AND kategorie_id=?",
                          (jahr, m, kat)).fetchone()
        con.execute(
            """INSERT INTO plan (jahr, monat, kategorie_id, betrag, quelle, geaendert_am)
               VALUES (?,?,?,?, 'manuell', ?)
               ON CONFLICT(jahr, monat, kategorie_id) DO UPDATE SET
                 betrag=excluded.betrag, quelle='manuell', geaendert_am=excluded.geaendert_am""",
            (jahr, m, kat, betrag, _jetzt()))
        _protokoll(con, "plan_setzen", "plan", f"{jahr}-{m:02d}/{kat}", alt["betrag"] if alt else None, betrag)
        geaendert.append(m)
    con.commit()
    return {"kategorie_id": kat, "jahr": jahr, "monate": geaendert, "betrag": betrag}


# --------------------------------------------------------------------------- E&A-Karte: Ändern und Löschen
def _fach_titel(con, kategorie_id):
    """Titel der Fach-Tabelle, die diese Kategorie befüllt (sonst None)."""
    try:
        r = con.execute("SELECT titel FROM fach_tabellen WHERE kategorie_id=?", (kategorie_id,)).fetchone()
    except sqlite3.OperationalError:    # Tabelle fach_tabellen gibt es noch nicht
        return None
    return r[0] if r else None


def _ea_pruefen(con, jahr, monat, kategorie, heute):
    """Gemeinsame Prüfung für Ändern und Löschen in E&A: Monat gültig, keine Tabellen-Zeile, nicht Vergangenheit."""
    jahr, monat = int(jahr), int(monat)
    if not 1 <= monat <= 12:
        raise FinanzFehler("Monat muss zwischen 1 und 12 liegen")
    kat = _kategorie_id_aus_name(con, kategorie)
    if not kat:
        raise FinanzFehler("Kategorie fehlt")
    titel = _fach_titel(con, kat)
    if titel:
        raise FinanzFehler(f"Die Zeile kommt aus der Tabelle „{titel}“ und ist hier gesperrt")
    heute = heute or dt.date.today()
    if (jahr, monat) < (heute.year, heute.month):
        raise FinanzFehler("Vergangene Monate sind gesperrt")
    return jahr, monat, kat


def ea_planwert_setzen(con, jahr, monat, kategorie, betrag, bis_jahresende=False, folgejahre=False, heute=None):
    """Planwert aus der E&A-Karte ändern (nur freie Zeilen, nicht Vergangenheit).

    folgejahre: zusätzlich alle 12 Monate jedes späteren Planjahres setzen (nur zusammen mit bis_jahresende).
    Jahre ohne eigene Plan-Zeilen übernimmt plan_monat von selbst aus dem letzten Planjahr."""
    if folgejahre and not bis_jahresende:
        raise FinanzFehler("Folgejahre gehen nur zusammen mit „bis Jahresende“")
    jahr, monat, kat = _ea_pruefen(con, jahr, monat, kategorie, heute)
    erg = planwert_setzen(con, jahr, monat, kat, betrag, bis_jahresende)
    weitere = []
    if folgejahre:
        for j in _plan_jahre(con):
            if j > jahr:
                planwert_setzen(con, j, 1, kat, betrag, True)
                weitere.append(j)
    return {"kategorie_id": kat, "jahr": jahr, "monate": erg["monate"], "folgejahre": weitere,
            "betrag": erg["betrag"]}


def ea_zeile_loeschen(con, jahr, monat, kategorie, heute=None):
    """Planzeilen einer freien E&A-Zeile ab Monat entfernen, auch in allen späteren Planjahren."""
    jahr, monat, kat = _ea_pruefen(con, jahr, monat, kategorie, heute)
    n = 0
    for j in [jahr] + [x for x in _plan_jahre(con) if x > jahr]:
        ab = monat if j == jahr else 1
        for m, b in con.execute("SELECT monat, betrag FROM plan WHERE jahr=? AND kategorie_id=? AND monat>=? ORDER BY monat",
                                (j, kat, ab)).fetchall():
            _protokoll(con, "plan_loeschen", "plan", f"{j}-{m:02d}/{kat}", b, None)
            n += 1
        con.execute("DELETE FROM plan WHERE jahr=? AND kategorie_id=? AND monat>=?", (j, kat, ab))
    con.commit()
    return {"kategorie_id": kat, "geloescht": n}


# --------------------------------------------------------------------------- Buchungen
def buchung_anlegen(con, datum, konto, betrag, kategorie=None, gegenpartei=None,
                    verwendungszweck=None, notiz=None, art="ausgabe"):
    """art: 'ausgabe' (Betrag wird negativ gebucht) oder 'einnahme'."""
    konto_id = _konto_id_aus_name(con, konto)
    kat = _kategorie_id_aus_name(con, kategorie)
    kat, anzeige = _haupt_und_anzeige(con, kat)
    b = abs(_betrag(betrag))
    if b == 0:
        raise FinanzFehler("Betrag darf nicht 0 sein")
    if art == "ausgabe":
        b = -b
    elif art != "einnahme":
        raise FinanzFehler("art muss 'ausgabe' oder 'einnahme' sein")
    cur = con.execute(
        """INSERT INTO buchungen (datum, konto_id, betrag, gegenpartei, verwendungszweck,
               kategorie_id, kategorie_quelle, quelle, notiz, erstellt_am)
           VALUES (?,?,?,?,?,?,?, 'manuell', ?, ?)""",
        (_datum(datum), konto_id, b, gegenpartei or None, verwendungszweck or None,
         kat, "manuell" if kat else None, notiz or None, _jetzt()))
    _protokoll(con, "buchung_anlegen", "buchungen", cur.lastrowid, None,
               {"datum": datum, "konto": konto_id, "betrag": b, "kategorie": kat})
    _virtuell_saldo(con, konto_id)
    buchung_id = cur.lastrowid
    if anzeige:
        con.execute("UPDATE buchungen SET anzeige_id=? WHERE id=?", (anzeige, buchung_id))
    con.commit()
    return buchung_id


BUCHUNG_FELDER = ("datum", "konto_id", "betrag", "gegenpartei", "verwendungszweck",
                  "kategorie_id", "notiz")


def buchung_aendern(con, buchung_id, **felder):
    alt = con.execute("SELECT * FROM buchungen WHERE id=?", (int(buchung_id),)).fetchone()
    if not alt:
        raise FinanzFehler(f"Buchung {buchung_id} existiert nicht")
    neu = {}
    for feld, wert in felder.items():
        if wert is None:
            continue
        if feld == "konto":
            feld, wert = "konto_id", _konto_id_aus_name(con, wert)
        elif feld == "kategorie":
            feld, wert = "kategorie_id", _kategorie_id_aus_name(con, wert)
            wert, anzeige = _haupt_und_anzeige(con, wert)
            if anzeige is not False:
                neu["anzeige_id"] = anzeige
        elif feld == "datum":
            wert = _datum(wert)
        elif feld == "betrag":
            wert = _betrag(wert)
        if feld not in BUCHUNG_FELDER:
            raise FinanzFehler(f"Feld {feld} ist nicht änderbar")
        if alt["quelle"] == "bank" and feld in ("datum", "konto_id", "betrag"):
            raise FinanzFehler("Bei Bankumsätzen sind Datum, Konto und Betrag nicht änderbar")
        neu[feld] = wert
    if not neu:
        return dict(alt)
    if "kategorie_id" in neu:
        neu["kategorie_quelle"] = "manuell" if neu["kategorie_id"] else None
    neu["geaendert_am"] = _jetzt()
    sets = ", ".join(f"{k}=?" for k in neu)
    con.execute(f"UPDATE buchungen SET {sets} WHERE id=?", (*neu.values(), int(buchung_id)))
    _protokoll(con, "buchung_aendern", "buchungen", buchung_id,
               {k: alt[k] for k in neu if k in alt.keys()}, neu)
    _virtuell_saldo(con, alt["konto_id"])
    if "konto_id" in neu:
        _virtuell_saldo(con, neu["konto_id"])
    con.commit()
    return neu


def buchung_loeschen(con, buchung_id):
    alt = con.execute("SELECT * FROM buchungen WHERE id=?", (int(buchung_id),)).fetchone()
    if not alt:
        raise FinanzFehler(f"Buchung {buchung_id} existiert nicht")
    if alt["quelle"] == "bank":
        raise FinanzFehler("Bankumsätze können nicht gelöscht werden (nur umkategorisiert)")
    con.execute("DELETE FROM buchungen WHERE id=?", (int(buchung_id),))
    _protokoll(con, "buchung_loeschen", "buchungen", buchung_id, dict(alt), None)
    _virtuell_saldo(con, alt["konto_id"])
    con.commit()


def letzte_buchungen(con, anzahl=40):
    # Hilfszeilen aufgeteilter Umsätze (finanzen_aufteilen) nicht zeigen, falls es die Spalte gibt
    ohne = (" WHERE b.teil_von IS NULL" if any(r[1] == "teil_von" for r in con.execute("PRAGMA table_info(buchungen)"))
            else "")
    rows = con.execute(
        f"""SELECT b.id, b.datum, b.betrag, b.gegenpartei, b.verwendungszweck, b.notiz, b.quelle,
                  b.konto_id, k.name AS konto, b.kategorie_id, c.name AS kategorie
           FROM buchungen b JOIN konten k ON k.id=b.konto_id
           LEFT JOIN kategorien c ON c.id=b.kategorie_id{ohne}
           ORDER BY b.datum DESC, b.id DESC LIMIT ?""", (anzahl,))
    return [dict(r) for r in rows]


def saldo_setzen(con, konto, datum, saldo, quelle="manuell"):
    konto_id = _konto_id_aus_name(con, konto)
    d, s = _datum(datum), _betrag(saldo, "saldo")
    con.execute("INSERT OR REPLACE INTO salden VALUES (?,?,?,?)", (konto_id, d, s, quelle))
    _protokoll(con, "saldo_setzen", "salden", f"{konto_id}/{d}", None, s)
    con.commit()
    return {"konto_id": konto_id, "datum": d, "saldo": s}


# --------------------------------------------------------------------------- Ist-Werte
def ist_monat(con, jahr, monat):
    """Ist-Summen je Kategorie (Vorzeichen wie im Plan: Ausgabe positiv).

    Umlagen (Ziel Gemeinschafts-/Hauskonto) zählen nur mit der Überweisung vom Girokonto,
    nicht zusätzlich mit der echten Zahlung vom Gemeinschaftskonto.
    Das Gehalt (VERSATZ_KATEGORIEN) kommt am vorletzten Arbeitstag des Vormonats und zählt
    deshalb zum Folgemonat (Januar = Zahlungseingang aus Dezember)."""
    von = dt.date(jahr, monat, 1).isoformat()
    bis = _monatsende(jahr, monat).isoformat()
    werte = {}
    for r in con.execute(
            """SELECT b.kategorie_id, c.gruppe, SUM(b.betrag) s FROM buchungen b
               JOIN kategorien c ON c.id=b.kategorie_id
               JOIN konten k ON k.id=b.konto_id
               WHERE b.datum BETWEEN ? AND ? AND b.kategorie_id IS NOT NULL
                 AND k.typ NOT IN ('bargeld','karte')
                 AND NOT (k.typ='gemeinschaft' AND COALESCE(c.ziel_konto,'') IN ('gemeinschaft','hauskonto'))
               GROUP BY b.kategorie_id""", (von, bis)):
        s = r["s"] or 0.0
        werte[r["kategorie_id"]] = round(s if r["gruppe"] == "einnahme" else -s, 2)
    vj, vm = _monat_plus(jahr, monat, -1)
    vvon = dt.date(vj, vm, 1).isoformat()
    vbis = _monatsende(vj, vm).isoformat()
    for kid in VERSATZ_KATEGORIEN:
        s = con.execute(
            """SELECT SUM(b.betrag) FROM buchungen b JOIN konten k ON k.id=b.konto_id
               WHERE b.datum BETWEEN ? AND ? AND b.kategorie_id=? AND k.typ NOT IN ('bargeld','karte')""",
            (vvon, vbis, kid)).fetchone()[0]
        if s is None:
            werte.pop(kid, None)
        else:
            werte[kid] = round(s, 2)
    ohne = con.execute(
        """SELECT COUNT(*), COALESCE(SUM(b.betrag),0) FROM buchungen b JOIN konten k ON k.id=b.konto_id
           WHERE b.datum BETWEEN ? AND ? AND b.kategorie_id IS NULL AND k.typ NOT IN ('bargeld','karte')""",
        (von, bis)).fetchone()
    return werte, {"anzahl": ohne[0], "summe": round(ohne[1], 2)}


# --------------------------------------------------------------------------- Prognose
def _excel_salden(con, konto_id):
    return {r["datum"]: r["saldo"] for r in con.execute(
        "SELECT datum, saldo FROM salden WHERE konto_id=? AND quelle='excel'", (konto_id,))}


def anker(con, konto_id, heute):
    """Letzter verlässlicher Kontostand: Bank > manuell > Excel (nur Vergangenheit)."""
    r = con.execute(
        """SELECT datum, saldo, quelle FROM salden
           WHERE konto_id=? AND quelle IN ('bank','manuell') AND datum<=?
           ORDER BY datum DESC, CASE quelle WHEN 'bank' THEN 0 ELSE 1 END LIMIT 1""",
        (konto_id, heute.isoformat())).fetchone()
    if r:
        return dict(r)
    monatsanfang = heute.replace(day=1).isoformat()
    r = con.execute(
        """SELECT datum, saldo, quelle FROM salden WHERE konto_id=? AND quelle='excel' AND datum<?
           ORDER BY datum DESC LIMIT 1""", (konto_id, monatsanfang)).fetchone()
    return dict(r) if r else None


def _konto_delta_plan(con, konto, jahr, monat, cache):
    """Geplante Veränderung eines Kontos im Monat."""
    kid, typ = konto["id"], konto["typ"]
    if typ == "giro":
        plan, _ = plan_monat(con, jahr, monat)
        if not plan:
            return 0.0
        gruppen = cache.setdefault("gruppen", {r["id"]: r["gruppe"] for r in con.execute(
            "SELECT id, gruppe FROM kategorien")})
        ein = sum(v for k, v in plan.items() if gruppen.get(k) == "einnahme")
        aus = sum(v for k, v in plan.items() if gruppen.get(k) != "einnahme")
        return round(ein - aus, 2)
    salden = cache.setdefault(("excel", kid), _excel_salden(con, kid))
    if not salden:
        return 0.0
    jahre = sorted({int(d[:4]) for d in salden})
    for j in [jahr] + [x for x in reversed(jahre) if x != jahr]:
        ende = _monatsende(j, monat).isoformat()
        vj, vm = _monat_plus(j, monat, -1)
        vorher = _monatsende(vj, vm).isoformat()
        if ende in salden and vorher in salden:
            return round(salden[ende] - salden[vorher], 2)
    return 0.0


def prognose(con, heute=None, monate=36):
    heute = heute or dt.date.today()
    alle = [k for k in konten(con) if k["typ"] in LIQUIDE_TYPEN]
    cache = {}
    ergebnis_konten, verlauf = {}, {}
    for k in alle:
        a = anker(con, k["id"], heute)
        ergebnis_konten[k["id"]] = {
            "name": k["name"], "typ": k["typ"], "sync": k["sync"],
            "saldo": a["saldo"] if a else None,
            "stand": a["datum"] if a else None,
            "quelle": a["quelle"] if a else None,
        }
        if not a:
            verlauf[k["id"]] = None
            continue
        ad = dt.date.fromisoformat(a["datum"])
        saldo = a["saldo"]
        werte = {}
        j, m = ad.year, ad.month
        ist_monatsende = ad == _monatsende(j, m)
        if ist_monatsende:
            j, m = _monat_plus(j, m, 1)
        letzter = _monat_plus(heute.year, heute.month, monate)
        while (j, m) <= letzter:
            delta = _konto_delta_plan(con, k, j, m, cache)
            if not ist_monatsende and (j, m) == (ad.year, ad.month):
                tage = calendar.monthrange(j, m)[1]
                delta = delta * (tage - ad.day) / tage   # nur der Rest des Monats
            saldo = round(saldo + delta, 2)
            werte[f"{j}-{m:02d}"] = saldo
            j, m = _monat_plus(j, m, 1)
        verlauf[k["id"]] = werte

    monatsliste = []
    for i in range(0, monate + 1):
        j, m = _monat_plus(heute.year, heute.month, i)
        schluessel = f"{j}-{m:02d}"
        salden = {kid: (v.get(schluessel) if v else None) for kid, v in verlauf.items()}
        bekannt = [v for v in salden.values() if v is not None]
        monatsliste.append({
            "monat": schluessel,
            "konten": salden,
            "gesamt": round(sum(bekannt), 2) if bekannt else None,
            "vollstaendig": len(bekannt) == len(salden),
        })
    fehlend = [ergebnis_konten[k]["name"] for k, v in verlauf.items() if v is None]
    tief = min((x for x in monatsliste if x["gesamt"] is not None), key=lambda x: x["gesamt"], default=None)
    return {
        "berechnet": _jetzt(),
        "heute": heute.isoformat(),
        "konten": ergebnis_konten,
        "monate": monatsliste,
        "ohne_saldo": fehlend,
        "tiefster_stand": {"monat": tief["monat"], "gesamt": tief["gesamt"]} if tief else None,
    }


# --------------------------------------------------------------------------- Auswertungen
def monatsdetail(con, jahr, monat, prog=None):
    plan, quelle = plan_monat(con, jahr, monat)
    ist, ohne_kat = ist_monat(con, jahr, monat)
    kats = {k["id"]: k for k in kategorien(con)}
    gruppen = {}
    zeilen = []
    for kid, k in kats.items():
        p, i = plan.get(kid), ist.get(kid)
        if p is None and i is None:
            continue
        zeilen.append({"id": kid, "name": k["name"], "gruppe": k["gruppe"],
                       "plan": round(p or 0, 2), "ist": i})
        g = gruppen.setdefault(k["gruppe"], {"plan": 0.0, "ist": 0.0})
        g["plan"] += p or 0
        g["ist"] += i or 0
    ein = gruppen.get("einnahme", {}).get("plan", 0.0)
    fix = sum(v["plan"] for g, v in gruppen.items() if g in AUSGABE_GRUPPEN)
    var_plan = gruppen.get("variabel", {}).get("plan", 0.0)
    var_ist = gruppen.get("variabel", {}).get("ist", 0.0)
    salden = None
    if prog:
        eintrag = next((x for x in prog["monate"] if x["monat"] == f"{jahr}-{monat:02d}"), None)
        salden = eintrag
    return {
        "monat": f"{jahr}-{monat:02d}",
        "titel": f"{_MONATSNAMEN[monat - 1]} {jahr}",
        "plan_quelle": "fortgeschrieben aus " + str(quelle) if quelle and quelle != jahr else "Plan " + str(jahr),
        "einnahmen": round(ein, 2),
        "fixkosten": round(fix, 2),
        "frei_verfuegbar": round(ein - fix, 2),
        "spielraum": round(ein - fix + sum(plan.get(k) or 0 for k in SPIELRAUM_KATEGORIEN), 2),
        "variabel_plan": round(var_plan, 2),
        "variabel_ist": round(var_ist, 2),
        "rest_nach_variabel": round(ein - fix + sum(plan.get(k) or 0 for k in SPIELRAUM_KATEGORIEN) - var_plan, 2),
        "gruppen": {g: {"name": GRUPPEN_NAMEN.get(g, g), "plan": round(v["plan"], 2),
                        "ist": round(v["ist"], 2)} for g, v in gruppen.items()},
        "kategorien": zeilen,
        "ohne_kategorie": ohne_kat,
        "salden": salden,
    }


_MONATSNAMEN = ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August",
                "September", "Oktober", "November", "Dezember"]


def ea_jahr(con, jahr):
    """E&A-Übersicht eines Jahres wie in der Excel, ergänzt um Ist-Werte."""
    kats = kategorien(con)
    zeilen = {k["id"]: {"id": k["id"], "name": k["name"], "gruppe": k["gruppe"],
                        "plan": [None] * 12, "ist": [None] * 12} for k in kats}
    for m in range(1, 13):
        plan, _ = plan_monat(con, jahr, m)
        ist, _ = ist_monat(con, jahr, m)
        for kid, v in plan.items():
            if kid in zeilen:
                zeilen[kid]["plan"][m - 1] = round(v, 2)
        for kid, v in ist.items():
            if kid in zeilen:
                zeilen[kid]["ist"][m - 1] = v
    liste = [z for z in zeilen.values() if any(v is not None for v in z["plan"] + z["ist"])]
    for z in liste:
        z["summe_plan"] = round(sum(v or 0 for v in z["plan"]), 2)
        z["summe_ist"] = round(sum(v or 0 for v in z["ist"]), 2)

    def summe(gruppen, art="plan"):
        return [round(sum((z[art][i] or 0) for z in liste if z["gruppe"] in gruppen), 2) for i in range(12)]

    ein = summe(("einnahme",))
    fix = summe(AUSGABE_GRUPPEN)
    var = summe(("variabel",))
    frei = [round(e - f, 2) for e, f in zip(ein, fix)]
    spielraum = [round(f + sum((zeilen[k]["plan"][i] or 0) for k in SPIELRAUM_KATEGORIEN if k in zeilen), 2)
                 for i, f in enumerate(frei)]
    return {
        "jahr": jahr,
        "zeilen": liste,
        "kennzahlen": {
            "einnahmen": ein, "fixkosten": fix, "frei_verfuegbar": frei, "spielraum": spielraum,
            "wochenbudget": [round(x / 4.33, 2) for x in spielraum],
            "variabel_plan": var,
            "rest": [round(s - v, 2) for s, v in zip(spielraum, var)],
        },
    }


def reiter_tabelle(con, datei, reiter):
    """Monatstabellen eines Excel-Reiters (für die Fach-Ansichten)."""
    bloecke = {}
    for r in con.execute(
            """SELECT block, position, zeile, ist_summe, jahr, monat, betrag FROM detail
               WHERE datei=? AND reiter=? ORDER BY block, zeile, jahr, monat""", (datei, reiter)):
        b = bloecke.setdefault(r["block"], {})
        z = b.setdefault((r["zeile"], r["position"]), {"position": r["position"],
                                                      "summe": bool(r["ist_summe"]), "werte": {}})
        z["werte"][f"{r['jahr']}-{r['monat']:02d}"] = r["betrag"]
    return [{"block": name, "zeilen": [z for _, z in sorted(zeilen.items())]}
            for name, zeilen in bloecke.items()]


# --------------------------------------------------------------------------- Einstieg für pyscript
def ausfuehren(db_pfad, name, *args, **kwargs):
    """Öffnet die DB, ruft eine Kernfunktion auf und schließt die Verbindung wieder.

    Wird von pyscript per task.executor aufgerufen (läuft im Executor-Thread)."""
    funktion = globals()[name]
    con = verbinden(db_pfad)
    try:
        return funktion(con, *args, **kwargs)
    finally:
        con.close()


def gesamtbild(con, monat_offset=0, heute=None, monate=36):
    """Alles, was die Sensoren brauchen, in einem Durchlauf."""
    heute = heute or dt.date.today()
    prog = prognose(con, heute, monate)
    jahre = sorted(set(_plan_jahre(con)) | {heute.year})
    aktuell = monatsdetail(con, heute.year, heute.month, prog)
    return {
        "prognose": prog,
        "aktueller_monat": aktuell,
        "ausgewaehlter_monat": monatsdetail_offset(con, monat_offset, heute),
        "ea": {str(jahr): ea_jahr(con, jahr) for jahr in jahre},
        "buchungen": letzte_buchungen(con, 40),
        "konten": [{"id": k["id"], "name": k["name"], "typ": k["typ"]} for k in konten(con)],
        "kategorien": [{"id": k["id"], "name": k["name"], "gruppe": k["gruppe"]} for k in kategorien(con)],
    }


def monatsdetail_offset(con, monat_offset, heute=None):
    """Monatsdetail für 'heute + n Monate' inkl. Kontoständen aus der Prognose."""
    heute = heute or dt.date.today()
    n = max(-24, min(36, int(monat_offset)))
    prog = prognose(con, heute, max(36, n))
    j, m = _monat_plus(heute.year, heute.month, n)
    detail = monatsdetail(con, j, m, prog)
    if n < 0:
        detail["salden"] = historische_salden(con, j, m)
    return detail


def historische_salden(con, jahr, monat):
    """Kontostände zum Ende eines vergangenen Monats (letzter bekannter Wert je Konto)."""
    ende = _monatsende(jahr, monat).isoformat()
    werte = {}
    for k in konten(con):
        if k["typ"] not in LIQUIDE_TYPEN:
            continue
        r = con.execute(
            """SELECT saldo FROM salden WHERE konto_id=? AND datum<=? AND datum>=?
               ORDER BY datum DESC, CASE quelle WHEN 'bank' THEN 0 WHEN 'manuell' THEN 1 ELSE 2 END
               LIMIT 1""", (k["id"], ende, dt.date(jahr, monat, 1).isoformat())).fetchone()
        werte[k["id"]] = r["saldo"] if r else None
    bekannt = [v for v in werte.values() if v is not None]
    return {"monat": f"{jahr}-{monat:02d}", "konten": werte,
            "gesamt": round(sum(bekannt), 2) if bekannt else None,
            "vollstaendig": len(bekannt) == len(werte)}
