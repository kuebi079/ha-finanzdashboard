"""Finanzen: Statistik über Gegenparteien (Konten wählbar, Durchschnitte, gespeicherte Auswahl).

Ablage in HA: /config/finanzen/finanzen_statistik.py
Reines Python ohne Home-Assistant-Abhängigkeit; die Dienste in pyscript/finanzen_statistik.py rufen
`ausfuehren(db_pfad, name, ...)` über task.executor auf.
"""
import calendar
import re
import json
import sqlite3
import datetime as dt


def perioden(von, bis):
    """Anzahl Tage, Wochen, Monate, Quartale und Jahre im Zeitraum von..bis (beide einschließlich).

    Teilmonate zählen nach Tagen (Tage im Zeitraum / Tage des Monats)."""
    if von > bis:
        raise ValueError("Von-Datum liegt nach dem Bis-Datum")
    tage = (bis - von).days + 1
    monate = 0.0
    j, m = von.year, von.month
    while (j, m) <= (bis.year, bis.month):
        erster = max(von, dt.date(j, m, 1))
        letzter = min(bis, dt.date(j, m, calendar.monthrange(j, m)[1]))
        monate += ((letzter - erster).days + 1) / calendar.monthrange(j, m)[1]
        j, m = (j + 1, 1) if m == 12 else (j, m + 1)
    return {"tage": tage, "wochen": tage / 7, "monate": monate, "quartale": monate / 3, "jahre": monate / 12}


_UMLAUTE = str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"})


def normalisiere(text):
    """Vergleichsform: klein, Umlaute wie ihr Grundbuchstabe, Leerraum zusammengefasst; None ergibt ''."""
    return " ".join((text or "").casefold().translate(_UMLAUTE).split())


_UMLAUTE_AE = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})


def _enthaelt(text, such):
    """Teilstring-Treffer in zwei Schreibweisen: Umlaut als Grundbuchstabe (Bäcker = Backer) oder als ae/oe/ue (Bäcker = BAECKER, wie
    Banken schreiben). `such` und `text` sind Rohtexte."""
    def form(t, tab):
        return " ".join((t or "").casefold().translate(tab).split())
    s1, s2 = form(such, _UMLAUTE), form(such, _UMLAUTE_AE)
    return bool(s1 and s1 in form(text, _UMLAUTE)) or bool(s2 and s2 in form(text, _UMLAUTE_AE))


def _spalten(con, tabelle):
    return {r[1] for r in con.execute(f"PRAGMA table_info({tabelle})")}


WAEHLBARE_TYPEN = ("giro", "gemeinschaft", "kreditkarte", "bargeld")   # Konten mit echten Ausgaben; 'karte' steht schon auf dem Giro


def _konten_alle(con):
    """Wählbare Konten (aktiv, nur Typen mit Ausgaben: kein Tagesgeld/Kredit/Depot/Karte), in Anzeigereihenfolge."""
    return [dict(r) for r in con.execute(
        f"SELECT id, name, typ FROM konten WHERE COALESCE(aktiv,1)=1 AND typ IN ({','.join('?' * len(WAEHLBARE_TYPEN))})"
        " ORDER BY COALESCE(sortierung,100), name", WAEHLBARE_TYPEN)]


def konten_liste(con):
    """Wählbare Konten für die Auswahl; `standard` = vorbelegt (Girokonten, sonst alle Nicht-Bargeld-Konten)."""
    konten = _konten_alle(con)
    std = {k["id"] for k in konten if k["typ"] == "giro"} or {k["id"] for k in konten if k["typ"] != "bargeld"}
    return [{"id": k["id"], "name": k["name"], "typ": k["typ"], "standard": k["id"] in std} for k in konten]


def _konten_ids(con, konten=None):
    """Konto-IDs der Auswahl; fehlt sie oder ist sie leer/unbekannt, gilt das Standardkonto."""
    liste = konten_liste(con)
    gueltig = [k["id"] for k in liste if k["id"] in set(konten or [])]
    return gueltig or [k["id"] for k in liste if k["standard"]]


OHNE_GEGENPARTEI = "(ohne Gegenpartei)"   # Anzeigename für Buchungen ohne Gegenpartei (z. B. ING "Zins/Dividende")


def _basis(con, konten=None, leere=False):
    """Alle für Statistiken zulässigen Buchungen der gewählten Konten (Standard: Girokonto) ohne Umbuchungen.

    leere=True nimmt auch Buchungen ohne Gegenpartei mit (Stichwortsuche im Verwendungszweck); Gegenpartei-Liste und
    Händler brauchen sie nicht.

    Ausgeschlossen: vorgemerkt=1, Kategorie-Gruppe 'umbuchung', Buchungen mit gegenkonto_id (Umbuchung zwischen eigenen
    Konten) und unkategorisierte Buchungen, deren Gegen-IBAN-Endung zu einem eigenen Konto gehört. Spalten, die es in
    einer Installation nicht gibt, werden übersprungen."""
    spalten = _spalten(con, "buchungen")
    filter_ = []
    if "vorgemerkt" in spalten:
        filter_.append("COALESCE(b.vorgemerkt,0)=0")
    if "gegenkonto_id" in spalten:
        filter_.append("b.gegenkonto_id IS NULL")
    if "teil_von" in spalten:     # aufgeteilte Umsätze: nur die Teile zählen (finanzen_aufteilen), nicht Ursprung und Gegenbuchung
        filter_.append("COALESCE(b.teil_art,'')<>'gegen' AND NOT EXISTS (SELECT 1 FROM buchungen t WHERE t.teil_von=b.id)")
    if "gegen_ende" in spalten and _spalten(con, "eigene_konten"):
        filter_.append("NOT (c.id IS NULL AND b.gegen_ende IS NOT NULL AND b.gegen_ende IN (SELECT ende FROM eigene_konten))")
    zusatz = "".join(f" AND {f}" for f in filter_)
    leer = "" if leere else "\n                AND TRIM(COALESCE(b.gegenpartei,''))<>''"
    ids = _konten_ids(con, konten)
    notiz = "b.notiz" if "notiz" in spalten else "NULL"
    sql = f"""SELECT b.id, b.datum, b.betrag, b.gegenpartei, b.verwendungszweck, {notiz} AS notiz, k.name AS konto
              FROM buchungen b JOIN konten k ON k.id=b.konto_id LEFT JOIN kategorien c ON c.id=b.kategorie_id
              WHERE b.konto_id IN ({",".join("?" * len(ids))})
                AND COALESCE(c.gruppe,'')<>'umbuchung'
{leer}{zusatz}
              ORDER BY b.datum, b.id"""
    return [dict(r) for r in con.execute(sql, ids)]


def gegenparteien(con, suche="", limit=50, konten=None):
    """Gegenpartei-Einträge mit Anzahl Buchungen, optional gefiltert (Teilstring wie bei der Stichwortsuche)."""
    such = normalisiere(suche)
    zaehler = {}
    for r in _basis(con, konten):
        if such and not _enthaelt(r["gegenpartei"], suche):
            continue
        zaehler[r["gegenpartei"]] = zaehler.get(r["gegenpartei"], 0) + 1
    liste = [{"name": n, "anzahl": a} for n, a in zaehler.items()]
    liste.sort(key=lambda g: (normalisiere(g["name"]), g["name"]))
    return liste[:limit]


def auswahl(con, regel):
    """Buchungen der Auswahlregel: (exakte Gegenparteien ∪ Stichwort-Treffer) ∖ Ausschlüsse, jede Buchung einmal."""
    exakt = {normalisiere(g) for g in regel.get("gegenparteien", []) if normalisiere(g)}
    woerter = [w for w in (str(s) for s in regel.get("stichwoerter", [])) if normalisiere(w)]
    aus = {normalisiere(a) for a in regel.get("ausschluesse", [])}
    mit_zweck = bool(regel.get("verwendungszweck"))
    treffer = []
    for r in _basis(con, regel.get("konten"), leere=True):
        roh = (r["gegenpartei"] or "").strip()
        anzeige = roh or OHNE_GEGENPARTEI
        name = normalisiere(anzeige)
        if name in aus:
            continue
        if not roh and not (mit_zweck and woerter):   # ohne Gegenpartei nur per Stichwort im Verwendungszweck auffindbar
            continue
        heu = roh + (" " + (r["verwendungszweck"] or "") if mit_zweck else "")
        if name in exakt or any(_enthaelt(heu, w) for w in woerter):
            treffer.append({"id": r["id"], "datum": r["datum"], "betrag": r["betrag"], "gegenpartei": anzeige,
                            "verwendungszweck": r["verwendungszweck"], "notiz": r["notiz"], "konto": r["konto"]})
    return treffer


def trefferliste(con, regel):
    """Auswahl je Gegenpartei: Anzahl und Summe (Vorzeichen wie in der Buchung), nach Name sortiert."""
    gruppen = {}
    for r in auswahl(con, regel):
        g = gruppen.setdefault(r["gegenpartei"], {"name": r["gegenpartei"], "anzahl": 0, "summe": 0.0})
        g["anzahl"] += 1
        g["summe"] = round(g["summe"] + r["betrag"], 2)
    return sorted(gruppen.values(), key=lambda g: (normalisiere(g["name"]), g["name"]))


# --------------------------------------------------------------------------- Ausblick (vorgemerkt & geplant)
# Vormerkungen liegen in der Tabelle `geplant` (finanzen_geplant.py), nicht in `buchungen`. Sie zählen NIE in die Ist-Kennzahlen,
# sondern nur im getrennten Block "ausblick" (Schalter regel["planung"]). Doppelzählung gibt es nicht: der Abgleich löscht eine
# Vormerkung (bzw. rückt eine wiederkehrende weiter), sobald die echte Bankbuchung da ist.
VORGEMERKT_ALT = 7   # Tage: ältere, noch offene Vormerkungen bekommen den Hinweis "evtl. veraltet"


def _geplant_modul():
    import importlib.util
    import os
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_geplant.py")
    spec = importlib.util.spec_from_file_location("finanzen_geplant_stat", pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _ausblick_ende(bis, heute):
    """Ende des Ausblicks: Bis-Datum, wenn es in der Zukunft liegt, sonst Jahresende."""
    b = dt.date.fromisoformat(bis[:10]) if bis else None
    return b if b and b > heute else dt.date(heute.year, 12, 31)


def planung(con, regel, ende, heute=None):
    """Vorgemerkte und geplante Einträge der gewählten Konten bis `ende`, die zur Auswahlregel passen.

    Wiederkehrende werden in einzelne Termine aufgeteilt (Betrag je Monat wie in der Tagesvorschau). Zuordnung: exakte Gegenpartei =
    gleicher Text; Stichwort im Text oder Empfänger-Stichwort. Nicht dabei: Kleingeld Plus und Kategorie-Gruppe 'umbuchung'."""
    heute = heute or dt.date.today()
    if not _spalten(con, "geplant"):
        return []
    gm = _geplant_modul()
    exakt = {normalisiere(g) for g in regel.get("gegenparteien", []) if normalisiere(g)}
    woerter = [w for w in (str(s) for s in regel.get("stichwoerter", [])) if normalisiere(w)]
    aus = {normalisiere(a) for a in regel.get("ausschluesse", [])}
    umbuchung = {r[0] for r in con.execute("SELECT id FROM kategorien WHERE COALESCE(gruppe,'')='umbuchung'")}
    namen = {k["id"]: k["name"] for k in konten_liste(con)}
    zeilen = []
    for kid in _konten_ids(con, regel.get("konten")):
        for wirksam, g, vorgemerkt in gm.posten(con, kid, heute, ende):
            if wirksam > ende:
                continue
            g = dict(g)
            text = " ".join((g.get("text") or "").split())
            if g.get("kleingeld_zu") or gm._ist_kleingeld(text) or g.get("kategorie_id") in umbuchung:
                continue
            name = normalisiere(text)
            if not name or name in aus:
                continue
            heu = text + " " + (g.get("empfaenger") or "")
            if not (name in exakt or any(_enthaelt(heu, w) for w in woerter)):
                continue
            original = dt.date.fromisoformat(str(g["datum"])[:10])
            zeilen.append({"id": g["id"], "datum": (original if vorgemerkt else wirksam).isoformat(), "wirksam": wirksam.isoformat(),
                           "betrag": round(float(g["betrag"]), 2), "text": text, "konto": namen.get(kid, kid),
                           "status": "vorgemerkt" if vorgemerkt else "geplant",
                           "alt": bool(vorgemerkt and (heute - original).days > VORGEMERKT_ALT)})
    zeilen.sort(key=lambda z: (z["wirksam"], z["id"]))
    return zeilen


def _ausblick(con, regel, bis, heute, vz, ist_jahr):
    """Block "Ausblick": vorgemerkt (bis heute offen), geplant (ab morgen bis Ende) und laufendes Jahr hochgerechnet
    (Ist seit 01.01. + vorgemerkt + geplant bis 31.12.). Vorzeichen wie die Ist-Anzeige (vz)."""
    ende = _ausblick_ende(bis, heute)
    jahresende = dt.date(heute.year, 12, 31)
    rows = planung(con, regel, max(ende, jahresende), heute)
    vor = [z for z in rows if z["status"] == "vorgemerkt"]
    gep = [z for z in rows if z["status"] == "geplant" and z["wirksam"] <= ende.isoformat()]
    im_jahr = [z for z in rows if z["wirksam"] <= jahresende.isoformat()]
    s = lambda liste: round(vz * sum(z["betrag"] for z in liste), 2)
    return {"bis": ende.isoformat(),
            "vorgemerkt": {"summe": s(vor), "anzahl": len(vor), "alt": sum(1 for z in vor if z["alt"])},
            "geplant": {"von": (heute + dt.timedelta(days=1)).isoformat(), "bis": ende.isoformat(), "summe": s(gep), "anzahl": len(gep)},
            "jahr": {"bis": jahresende.isoformat(), "ist": ist_jahr, "plan": s(im_jahr), "summe": round(ist_jahr + s(im_jahr), 2)}}


def _jahr_zurueck(d):
    """Gleicher Kalendertag ein Jahr früher (29.02. wird zum 28.02.)."""
    return dt.date(d.year - 1, d.month, min(d.day, calendar.monthrange(d.year - 1, d.month)[1]))


def _fenster(rows, von, bis, vorzeichen, mit_quartal_jahr):
    """Summe und Durchschnitte der Buchungen im Fenster; vorzeichen: -1 = Ausgaben positiv, +1 = Einnahmen positiv."""
    summe = sum(r["betrag"] for r in rows if von.isoformat() <= r["datum"] <= bis.isoformat())
    summe = round(vorzeichen * summe, 2)
    p = perioden(von, bis) if von <= bis else {"wochen": 1, "monate": 1, "quartale": 1, "jahre": 1}
    out = {"von": von.isoformat(), "bis": bis.isoformat(), "summe": summe,
           "avg_woche": round(summe / p["wochen"], 2), "avg_monat": round(summe / p["monate"], 2)}
    if mit_quartal_jahr:
        out["avg_quartal"] = round(summe / p["quartale"], 2)
        out["avg_jahr"] = round(summe / p["jahre"], 2)
    return out


def _daten_ab(con, konten=None):
    """Datum der ersten echten Buchung der gewählten Konten (Beginn der Historie) oder None."""
    ids = _konten_ids(con, konten)
    zusatz = " AND COALESCE(vorgemerkt,0)=0" if "vorgemerkt" in _spalten(con, "buchungen") else ""
    r = con.execute(f"SELECT MIN(datum) FROM buchungen WHERE konto_id IN ({','.join('?' * len(ids))}){zusatz}", ids).fetchone()
    return r[0][:10] if r and r[0] else None


def berechne(con, regel, von=None, bis=None, heute=None):
    """Kennzahlen der Auswahl: gewählter Zeitraum (mit Quartal/Jahr) und zwei feste Fenster.

    Beträge positiv: art "ausgaben" (Summe der Ausgaben, Rückzahlungen mindern) oder "einnahmen" (Netto-Einnahme)."""
    heute = heute or dt.date.today()
    rows = auswahl(con, regel)
    von_d = dt.date.fromisoformat(von[:10]) if von else None
    von_angegeben = von_d is not None
    bis_d = min(dt.date.fromisoformat(bis[:10]), heute) if bis else heute
    meldung = None
    if not rows:
        meldung = "Keine Buchungen in der Auswahl"
    elif von_d is None:
        von_d = dt.date.fromisoformat(rows[0]["datum"][:10])
    elif von_d > bis_d:
        meldung = "Von-Datum liegt nach dem Bis-Datum"
    von_d = von_d or bis_d
    zeitraum_rows = [r for r in rows if von_d.isoformat() <= r["datum"][:10] <= bis_d.isoformat()]
    if rows and not meldung and not zeitraum_rows:
        meldung = "Keine Buchungen im Zeitraum"
    basis = zeitraum_rows if zeitraum_rows else rows
    netto = -sum(r["betrag"] for r in basis)
    einnahmen = netto < 0
    vz = 1 if einnahmen else -1
    gueltig = meldung != "Von-Datum liegt nach dem Bis-Datum"
    zeitraum = _fenster(zeitraum_rows if gueltig else [], von_d, bis_d, vz, True)
    zeitraum["anzahl"] = len(zeitraum_rows) if gueltig else 0
    namen = {k["id"]: k["name"] for k in konten_liste(con)}
    daten_ab = _daten_ab(con, regel.get("konten"))
    fenster_j = dt.date(heute.year, 1, 1)
    fenster_r = _jahr_zurueck(heute) + dt.timedelta(days=1)
    luecke = {
        "zeitraum": bool(daten_ab and von_angegeben and gueltig and von_d.isoformat() < daten_ab),
        "jahr_laufend": bool(daten_ab and fenster_j.isoformat() < daten_ab),
        "rollierend_12m": bool(daten_ab and fenster_r.isoformat() < daten_ab),
    }
    jahr_laufend = _fenster(rows, dt.date(heute.year, 1, 1), heute, vz, False)
    return {
        "ausblick": _ausblick(con, regel, bis, heute, vz, jahr_laufend["summe"]) if regel.get("planung") else None,
        "daten_ab": daten_ab,
        "daten_luecke": luecke,
        "konten": [namen[i] for i in _konten_ids(con, regel.get("konten"))],
        "meldung": meldung,
        "art": "einnahmen" if einnahmen else "ausgaben",
        "hinweis": "Einnahmen" if einnahmen else None,
        "zeitraum": zeitraum,
        "jahr_laufend": jahr_laufend,
        "rollierend_12m": _fenster(rows, _jahr_zurueck(heute) + dt.timedelta(days=1), heute, vz, False),
    }


def _zweck_kurz(text, grenze=160):
    """Lesbarer Verwendungszweck: bei Bank-Rohtext (mandatereference:…,remittanceinformation:…) nur der eigentliche Zweck; gekürzt."""
    t = " ".join(str(text or "").split())
    i = t.lower().find("remittanceinformation:")
    if i >= 0:
        t = t[i + len("remittanceinformation:"):].strip()
    return t if len(t) <= grenze else t[:grenze - 1].rstrip() + "…"


_AMAZON = re.compile(r"amazon|amzn", re.I)
_BESTELLNR = re.compile(r"(?:^|\D)(\d{3}-\d{7}-\d{7})(?!\d)")   # wie in finanzen-notiz.js (Umsatzliste)


def _bestellnr(gegenpartei, zweck):
    """Amazon-Bestellnummer (###-#######-#######) – nur wenn Amazon/AMZN im Text vorkommt, gesucht im vollständigen Text."""
    t = f"{gegenpartei or ''} {zweck or ''}"
    if not _AMAZON.search(t):
        return None
    m = _BESTELLNR.search(t)
    return m.group(1) if m else None


def umsaetze(con, regel, von=None, bis=None, heute=None, limit=300):
    """Einzelumsätze der Auswahl im Zeitraum von berechne(): neueste zuerst, Vorzeichen wie in der Anzeige (Ausgaben positiv,
    Erstattungen negativ; bei Netto-Einnahmen umgekehrt). Mehr als `limit` Zeilen werden abgeschnitten (anzahl = Gesamtzahl)."""
    heute = heute or dt.date.today()
    e = berechne(con, regel, von, bis, heute=heute)
    z = e["zeitraum"]
    vz = 1 if e["art"] == "einnahmen" else -1
    plan = []
    if regel.get("planung"):    # vorgemerkt & geplant bis Ausblick-Ende, getrennt geliefert (Karte zeigt sie abgesetzt oben)
        plan = [{"datum": p["datum"], "betrag": round(vz * p["betrag"], 2), "gegenpartei": p["text"], "konto": p["konto"],
                 "status": p["status"], "alt": p["alt"]}
                for p in reversed(planung(con, regel, _ausblick_ende(bis, heute), heute))]
    if e["meldung"] or not z["anzahl"]:
        return {"zeilen": [], "anzahl": 0, "angezeigt": 0, "art": e["art"], "plan": plan}
    rows = [r for r in auswahl(con, regel) if z["von"] <= r["datum"][:10] <= z["bis"]]
    rows.sort(key=lambda r: (r["datum"], r["id"]), reverse=True)
    zeilen = [{"datum": r["datum"][:10], "betrag": round(vz * r["betrag"], 2), "gegenpartei": r["gegenpartei"],
               "verwendungszweck": _zweck_kurz(r["verwendungszweck"]), "konto": r["konto"],
               "notiz": (r["notiz"] or "").strip(), "bestellnr": _bestellnr(r["gegenpartei"], r["verwendungszweck"])}
              for r in rows[:max(0, int(limit))]]
    return {"zeilen": zeilen, "anzahl": len(rows), "angezeigt": len(zeilen), "art": e["art"], "plan": plan}


# --------------------------------------------------------------------------- Gespeicherte Statistiken
def statistiken_tabelle(con):
    """Legt die Tabelle an (idempotent). `schluessel` = normalisierter Name, damit "Bäcker" und "bäcker" derselbe Eintrag
    sind (SQLites NOCASE kennt nur ASCII)."""
    con.execute("""CREATE TABLE IF NOT EXISTS statistiken (
        schluessel TEXT PRIMARY KEY, name TEXT NOT NULL, regel TEXT NOT NULL, von TEXT, bis TEXT, geaendert TEXT NOT NULL)""")
    con.commit()


def _name(name):
    sauber = " ".join((name or "").split())
    if not sauber:
        raise ValueError("Name fehlt")
    return sauber


def _regel_voll(regel):
    voll = {"gegenparteien": list(regel.get("gegenparteien", [])), "stichwoerter": list(regel.get("stichwoerter", [])),
            "ausschluesse": list(regel.get("ausschluesse", [])), "verwendungszweck": bool(regel.get("verwendungszweck"))}
    if regel.get("konten"):
        voll["konten"] = list(regel["konten"])
    if regel.get("planung"):
        voll["planung"] = True
    return voll


def _jetzt():
    return dt.datetime.now().isoformat(timespec="seconds")


def stat_speichern(con, name, regel, von, bis, ueberschreiben=False):
    """Speichert die Auswahlregel (nicht das Ergebnis). Vorhandener Name ohne `ueberschreiben`: nichts ändern."""
    name = _name(name)
    schluessel = normalisiere(name)
    existiert = con.execute("SELECT 1 FROM statistiken WHERE schluessel=?", (schluessel,)).fetchone() is not None
    if existiert and not ueberschreiben:
        return {"ok": False, "existiert": True}
    con.execute("INSERT OR REPLACE INTO statistiken (schluessel, name, regel, von, bis, geaendert) VALUES (?,?,?,?,?,?)",
                (schluessel, name, json.dumps(_regel_voll(regel), ensure_ascii=False), von or None, bis or None, _jetzt()))
    con.commit()
    return {"ok": True, "existiert": existiert}


def stat_liste(con):
    namen = [r[0] for r in con.execute("SELECT name FROM statistiken")]
    return sorted(namen, key=lambda n: (normalisiere(n), n))


def stat_laden(con, name):
    r = con.execute("SELECT name, regel, von, bis FROM statistiken WHERE schluessel=?",
                    (normalisiere(name),)).fetchone()
    if not r:
        return None
    return {"name": r["name"], "regel": json.loads(r["regel"]), "von": r["von"], "bis": r["bis"]}


def stat_umbenennen(con, alt, neu):
    neu = _name(neu)
    alt_k, neu_k = normalisiere(alt), normalisiere(neu)
    if not con.execute("SELECT 1 FROM statistiken WHERE schluessel=?", (alt_k,)).fetchone():
        raise ValueError(f"Statistik {alt!r} existiert nicht")
    if neu_k != alt_k and con.execute("SELECT 1 FROM statistiken WHERE schluessel=?", (neu_k,)).fetchone():
        return {"ok": False, "existiert": True}
    con.execute("UPDATE statistiken SET schluessel=?, name=?, geaendert=? WHERE schluessel=?",
                (neu_k, neu, _jetzt(), alt_k))
    con.commit()
    return {"ok": True, "existiert": False}


def stat_loeschen(con, name):
    n = con.execute("DELETE FROM statistiken WHERE schluessel=?", (normalisiere(name),)).rowcount
    con.commit()
    return n > 0


# Gegenparteien, die keine Händler sind (eigene Überweisungen, Sparbuchungen): Teilstrings der normalisierten Gegenpartei.
# Beispiel: HAENDLER_AUSSCHLUSS = ("kleingeld plus", "mustermann")
HAENDLER_AUSSCHLUSS = ("bargeld beim einkauf",)   # Bargeld-Teil aufgeteilter Umsätze (finanzen_aufteilen)


def haendler(con, monate=12, limit=300, konten=None, heute=None):
    """Bekannte Händler für die Erfassen-Maske: Gegenparteien echter Ausgaben der letzten `monate` Monate
    (Standardkonto Girokonto, ohne Umbuchungen und Vormerkungen), häufigste zuerst.

    Schreibweisen, die sich nur in Groß-/Kleinschreibung, Umlauten oder Leerraum unterscheiden, zählen als ein Händler;
    angezeigt wird die häufigste Schreibweise (bei Gleichstand die alphabetisch erste). Erstattungen (Betrag >= 0) zählen nicht;
    Gegenparteien aus HAENDLER_AUSSCHLUSS (eigene Überweisungen, Sparbuchungen) auch nicht."""
    heute = heute or dt.date.today()
    monate = max(1, min(36, int(monate or 12)))
    j, m = heute.year, heute.month - monate
    while m < 1:
        m += 12
        j -= 1
    ab = dt.date(j, m, min(heute.day, calendar.monthrange(j, m)[1])).isoformat()
    gruppen = {}
    for r in _basis(con, konten):
        if r["betrag"] >= 0 or r["datum"][:10] < ab:
            continue
        schluessel = normalisiere(r["gegenpartei"])
        if any(x in schluessel for x in HAENDLER_AUSSCHLUSS):
            continue
        g = gruppen.setdefault(schluessel, {"schreibweisen": {}, "anzahl": 0, "zuletzt": ""})
        name = " ".join(r["gegenpartei"].split())
        g["schreibweisen"][name] = g["schreibweisen"].get(name, 0) + 1
        g["anzahl"] += 1
        g["zuletzt"] = max(g["zuletzt"], r["datum"][:10])
    liste = [{"name": sorted(g["schreibweisen"].items(), key=lambda kv: (-kv[1], kv[0]))[0][0],
              "anzahl": g["anzahl"], "zuletzt": g["zuletzt"]} for g in gruppen.values()]
    liste.sort(key=lambda h: (-h["anzahl"], normalisiere(h["name"]), h["name"]))
    return liste[:max(1, min(1000, int(limit or 300)))]


ERLAUBT = ("konten_liste", "gegenparteien", "haendler", "trefferliste", "berechne", "umsaetze", "stat_speichern", "stat_liste", "stat_laden",
           "stat_umbenennen", "stat_loeschen")


def ausfuehren(db_pfad, name, *args, **kwargs):
    """Einstieg für pyscript (task.executor): DB öffnen, Tabelle sicherstellen, Funktion aufrufen, schließen."""
    if name not in ERLAUBT:
        raise ValueError(f"Unbekannte Funktion: {name}")
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        statistiken_tabelle(con)
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
