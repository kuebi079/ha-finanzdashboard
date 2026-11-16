"""Finanzen: Kredite – Zinsen, Tilgung, Restschuld und Prognose bis zur letzten Rate.

Ablage in HA: /config/finanzen/finanzen_kredit.py
Tabellen (werden bei Bedarf angelegt): kredite (Vertragsdaten), kredit_ist (Auszahlungen, Raten mit Zinsanteil, Sondertilgungen).
Zinsen je Monat = Restschuld vor der Rate x Sollzins / 12 (stimmt bei üblichen Ratenkrediten auf den Cent mit dem Kontoauszug).
Raten, die auf dem Konto in der Kategorie des Kredits gebucht werden, zählen automatisch als Ist (Zinsen berechnet).
Wer die echten Zinsen vom Kontoauszug eintragen will, überschreibt den Monat mit monat_speichern().
"""
import datetime as dt
import sqlite3

MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]
MAX_MONATE = 600
ART_TEXT = {"auszahlung": "Auszahlung", "sonder": "Sondertilgung"}

DDL = """
CREATE TABLE IF NOT EXISTS kredite (
    id           TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    konto_id     TEXT,
    start_datum  TEXT NOT NULL,
    zins_soll    REAL NOT NULL,
    zins_eff     REAL,
    rate         REAL NOT NULL,
    kategorie_id TEXT,
    aktiv        INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS kredit_ist (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    kredit_id TEXT NOT NULL,
    datum     TEXT NOT NULL,
    art       TEXT NOT NULL CHECK (art IN ('auszahlung','rate','sonder')),
    betrag    REAL NOT NULL,
    zinsen    REAL,
    quelle    TEXT NOT NULL DEFAULT 'manuell',
    UNIQUE (kredit_id, datum, art, betrag)
);
"""

# Beispiel-Kredit (ersetzen oder nach der ersten Einrichtung im Reiter „Kredit“ pflegen)
SEED_KREDIT = ("ratenkredit", "Ratenkredit", "ratenkredit", "2026-01-15", 5.00, 5.12, 300.00,
               "ratenkredit_tilgung")
SEED_IST = [
    ("2026-01-15", "auszahlung", 10000.00, None),
    ("2026-02-27", "rate", 300.00, 41.67),
    ("2026-03-31", "rate", 300.00, 40.59),
    ("2026-04-30", "rate", 300.00, 39.51),
]


class KreditFehler(ValueError):
    pass


def _de(d):
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def _monat(d):
    return f"{MONATE[d.month - 1]} {d.year}"


def einrichten(con):
    """Legt Tabellen an und trägt beim ersten Mal den Beispiel-Ratenkredit ein."""
    con.executescript(DDL)
    erledigt = con.execute("SELECT wert FROM meta WHERE schluessel='kredit_seed'").fetchone()
    if erledigt:
        return
    if not con.execute("SELECT 1 FROM kredite WHERE id=?", (SEED_KREDIT[0],)).fetchone():
        kat = SEED_KREDIT[7]
        if not con.execute("SELECT 1 FROM kategorien WHERE id=?", (kat,)).fetchone():
            r = con.execute("SELECT id FROM kategorien WHERE lower(name)=lower(?)",
                            ("Ratenkredit Tilgung",)).fetchone()
            kat = r[0] if r else None
        con.execute("""INSERT INTO kredite (id, name, konto_id, start_datum, zins_soll, zins_eff, rate, kategorie_id)
                       VALUES (?,?,?,?,?,?,?,?)""", SEED_KREDIT[:7] + (kat,))
        for datum, art, betrag, zinsen in SEED_IST:
            con.execute("""INSERT OR IGNORE INTO kredit_ist (kredit_id, datum, art, betrag, zinsen, quelle)
                           VALUES (?,?,?,?,?, 'import')""", (SEED_KREDIT[0], datum, art, betrag, zinsen))
    con.execute("INSERT OR REPLACE INTO meta (schluessel, wert) VALUES ('kredit_seed', ?)",
                (dt.datetime.now().replace(microsecond=0).isoformat(),))
    con.commit()


def _standard(con, kredit_id=None):
    if kredit_id:
        r = con.execute("SELECT * FROM kredite WHERE id=?", (kredit_id,)).fetchone()
    else:
        r = con.execute("SELECT * FROM kredite WHERE aktiv=1 ORDER BY id LIMIT 1").fetchone()
    if not r:
        raise KreditFehler("Kein Kredit angelegt")
    return r


def _iso(datum):
    try:
        return dt.date.fromisoformat(str(datum)[:10])
    except ValueError:
        raise KreditFehler(f"Ungültiges Datum: {datum}")


def monat_speichern(con, datum, zinsen, rate=None, kredit_id=None):
    """Trägt eine Rate mit den echten Zinsen vom Kontoauszug ein (ersetzt den Eintrag desselben Monats)."""
    einrichten(con)
    k = _standard(con, kredit_id)
    d = _iso(datum)
    zinsen = round(float(zinsen), 2)
    rate = round(float(rate), 2) if rate not in (None, "", 0, 0.0) else k["rate"]
    if zinsen < 0 or zinsen >= rate:
        raise KreditFehler(f"Zinsen {zinsen:.2f} € passen nicht zur Rate {rate:.2f} €")
    monat = d.isoformat()[:7]
    con.execute("DELETE FROM kredit_ist WHERE kredit_id=? AND art='rate' AND substr(datum,1,7)=?", (k["id"], monat))
    con.execute("""INSERT INTO kredit_ist (kredit_id, datum, art, betrag, zinsen, quelle)
                   VALUES (?,?,'rate',?,?,'manuell')""", (k["id"], d.isoformat(), rate, zinsen))
    con.commit()
    return {"kredit": k["name"], "monat": _monat(d), "rate": rate, "zinsen": zinsen, "tilgung": round(rate - zinsen, 2)}


def sonder_speichern(con, datum, betrag, kredit_id=None):
    """Trägt eine Sondertilgung ein (senkt die Restschuld, die Rate bleibt gleich)."""
    einrichten(con)
    k = _standard(con, kredit_id)
    d = _iso(datum)
    betrag = round(float(betrag), 2)
    if betrag <= 0:
        raise KreditFehler("Betrag der Sondertilgung muss größer als 0 sein")
    con.execute("""INSERT OR IGNORE INTO kredit_ist (kredit_id, datum, art, betrag, zinsen, quelle)
                   VALUES (?,?,'sonder',?,NULL,'manuell')""", (k["id"], d.isoformat(), betrag))
    con.commit()
    return {"kredit": k["name"], "datum": _de(d), "betrag": betrag}


def letzten_loeschen(con, kredit_id=None):
    """Löscht den zuletzt von Hand eingetragenen Monat bzw. die letzte Sondertilgung."""
    einrichten(con)
    k = _standard(con, kredit_id)
    r = con.execute("""SELECT id, datum, art, betrag FROM kredit_ist
                       WHERE kredit_id=? AND quelle='manuell' ORDER BY id DESC LIMIT 1""", (k["id"],)).fetchone()
    if not r:
        raise KreditFehler("Es gibt keinen von Hand eingetragenen Eintrag zum Löschen")
    con.execute("DELETE FROM kredit_ist WHERE id=?", (r["id"],))
    con.commit()
    return {"kredit": k["name"], "datum": r["datum"], "art": r["art"], "betrag": r["betrag"]}


def _auto_raten(con, k, ereignisse):
    """Raten auf dem Konto (Kategorie des Kredits), die noch nicht von Hand eingetragen sind."""
    hinweise = []
    if not k["kategorie_id"]:
        return [], hinweise
    belegt = set(e["datum"][:7] for e in ereignisse if e["art"] == "rate")
    ergebnis = []
    for r in con.execute("""SELECT datum, betrag FROM buchungen WHERE kategorie_id=? AND betrag<0 AND datum>=?
                            ORDER BY datum""", (k["kategorie_id"], k["start_datum"])):
        monat = r["datum"][:7]
        if monat in belegt:
            continue
        betrag = round(-r["betrag"], 2)
        if abs(betrag - k["rate"]) > 0.01:
            hinweise.append(f"{k['name']}: Buchung {_de(dt.date.fromisoformat(r['datum']))} über {betrag:.2f} € "
                            f"passt nicht zur Rate {k['rate']:.2f} € – bitte als Monat oder Sondertilgung nachtragen.")
            continue
        belegt.add(monat)
        ergebnis.append({"datum": r["datum"], "art": "rate", "betrag": betrag, "zinsen": None, "quelle": "auto"})
    return ergebnis, hinweise


def _berechne(con, k, heute, extra=0.0):
    satz = k["zins_soll"] / 100.0 / 12.0
    ereignisse = [dict(r) for r in con.execute(
        "SELECT * FROM kredit_ist WHERE kredit_id=? ORDER BY datum, id", (k["id"],))]
    auto, hinweise = _auto_raten(con, k, ereignisse)
    reihenfolge = {"auszahlung": 0, "rate": 1, "sonder": 2}
    alle = sorted(ereignisse + auto, key=lambda e: (e["datum"], reihenfolge[e["art"]]))
    zeilen = []
    rest = 0.0
    auszahlung = 0.0
    zinsen_summe = 0.0
    tilgung_summe = 0.0
    raten_n = 0
    for e in alle:
        d = dt.date.fromisoformat(e["datum"])
        if e["art"] == "auszahlung":
            rest = round(rest + e["betrag"], 2)
            auszahlung = round(auszahlung + e["betrag"], 2)
            if zeilen and zeilen[-1]["art"] == "Auszahlung" and zeilen[-1]["datum"] == e["datum"]:
                zeilen[-1]["rate"] = round(zeilen[-1]["rate"] + e["betrag"], 2)
                zeilen[-1]["rest"] = rest
            else:
                zeilen.append({"datum": e["datum"], "monat": _monat(d), "art": "Auszahlung", "rate": e["betrag"],
                               "zinsen": None, "tilgung": None, "rest": rest, "jahr": d.year, "plan": False})
        elif e["art"] == "sonder":
            t = round(min(e["betrag"], rest), 2)
            rest = round(rest - t, 2)
            tilgung_summe = round(tilgung_summe + t, 2)
            zeilen.append({"datum": e["datum"], "monat": _monat(d), "art": "Sondertilgung", "rate": t,
                           "zinsen": 0.0, "tilgung": t, "rest": rest, "jahr": d.year, "plan": False})
        else:
            z = e["zinsen"] if e["zinsen"] is not None else round(rest * satz, 2)
            t = round(e["betrag"] - z, 2)
            rest = round(rest - t, 2)
            zinsen_summe = round(zinsen_summe + z, 2)
            tilgung_summe = round(tilgung_summe + t, 2)
            raten_n += 1
            zeilen.append({"datum": e["datum"], "monat": _monat(d), "art": "Ist" if e["quelle"] != "auto" else "berechnet",
                           "rate": e["betrag"], "zinsen": z, "tilgung": t, "rest": rest, "jahr": d.year, "plan": False})
    rest_ist = rest
    letzte_rate = None
    for z in zeilen:
        if z["art"] in ("Ist", "berechnet"):
            letzte_rate = dt.date.fromisoformat(z["datum"])
    if letzte_rate is None:
        letzte_rate = dt.date.fromisoformat(k["start_datum"])
    jahr, monat = letzte_rate.year, letzte_rate.month
    plan = []
    zinsen_plan = 0.0
    abbruch = None
    while rest > 0.005 and len(plan) < MAX_MONATE:
        monat += 1
        if monat > 12:
            monat, jahr = 1, jahr + 1
        z = round(rest * satz, 2)
        rate = min(round(k["rate"] + extra, 2), round(rest + z, 2))
        if rate <= z:
            abbruch = f"{k['name']}: Die Rate deckt die Zinsen nicht – der Kredit wird nie abbezahlt."
            break
        t = round(rate - z, 2)
        rest = round(rest - t, 2)
        zinsen_plan = round(zinsen_plan + z, 2)
        d = dt.date(jahr, monat, 1)
        plan.append({"datum": d.isoformat(), "monat": _monat(d), "art": "Plan", "rate": rate, "zinsen": z,
                     "tilgung": t, "rest": rest, "jahr": jahr, "plan": True})
    if abbruch:
        hinweise.append(abbruch)
    zeilen_alle = zeilen + plan
    ende = plan[-1]["datum"][:7] if plan else (zeilen[-1]["datum"][:7] if zeilen else None)
    return {"zeilen": zeilen_alle, "ist_n": len(zeilen), "rest": rest_ist, "auszahlung": auszahlung,
            "zinsen_bezahlt": zinsen_summe, "tilgung_bezahlt": tilgung_summe, "raten_bezahlt": raten_n,
            "raten_rest": len(plan), "zinsen_rest": zinsen_plan, "ende": ende,
            "letzte_rate": plan[-1]["rate"] if plan else None, "plan": plan, "hinweise": hinweise}


def _ende_text(schluessel):
    if not schluessel:
        return ""
    return f"{MONATE[int(schluessel[5:7]) - 1]} {schluessel[:4]}"


def _seiten(k, b, zeilen_ist_plan):
    spalten = [
        {"k": "monat", "t": "Monat", "w": "name", "fmt": "text"},
        {"k": "art", "t": "Art", "w": "12%", "fmt": "text", "txt": True},
        {"k": "rate", "t": "Rate", "w": "12%", "fmt": "eur"},
        {"k": "zinsen", "t": "Zinsen", "w": "12%", "fmt": "eur"},
        {"k": "tilgung", "t": "Tilgung", "w": "12%", "fmt": "eur"},
        {"k": "rest", "t": "Restschuld", "w": "14%", "fmt": "eur"}]

    def zeile(z):
        r = {"monat": z["monat"], "art": z["art"], "rate": z["rate"], "zinsen": z["zinsen"],
             "tilgung": z["tilgung"], "rest": z["rest"]}
        if z["plan"]:
            r["_cls"] = "muted"
        if z["art"] == "berechnet":
            r["_t"] = {"art": "Rate vom Konto, Zinsen berechnet (Restschuld x Zinssatz / 12). "
                              "Mit echten Zinsen vom Kontoauszug überschreibbar."}
        return r

    ist = [z for z in zeilen_ist_plan if not z["plan"]]
    plan = [z for z in zeilen_ist_plan if z["plan"]]
    hinweis = (f"{k['name']}: Sollzins {k['zins_soll']:.2f} % p.a."
               + (f", effektiv {k['zins_eff']:.2f} %" if k["zins_eff"] else "")
               + f", Rate {k['rate']:.2f} €. Zinsen = Restschuld x Zinssatz / 12. Graue Zeilen sind Prognose.")
    jahre = {}
    for z in zeilen_ist_plan:
        if z["art"] == "Auszahlung":
            continue
        j = jahre.setdefault(z["jahr"], {"jahr": str(z["jahr"]), "n": 0, "rate": 0.0, "zinsen": 0.0, "tilgung": 0.0,
                                         "rest": 0.0, "plan": 0, "ist": 0})
        if z["art"] in ("Ist", "berechnet", "Plan"):
            j["n"] += 1
        j["rate"] = round(j["rate"] + z["rate"], 2)
        j["zinsen"] = round(j["zinsen"] + (z["zinsen"] or 0.0), 2)
        j["tilgung"] = round(j["tilgung"] + (z["tilgung"] or 0.0), 2)
        j["rest"] = z["rest"]
        j["plan" if z["plan"] else "ist"] += 1
    jahr_zeilen = []
    for key in sorted(jahre):
        j = jahre[key]
        r = {"monat": j["jahr"], "art": "Ist" if not j["plan"] else ("Plan" if not j["ist"] else "Ist + Plan"),
             "raten": j["n"], "rate": j["rate"], "zinsen": j["zinsen"], "tilgung": j["tilgung"], "rest": j["rest"]}
        if j["plan"] and not j["ist"]:
            r["_cls"] = "muted"
        jahr_zeilen.append(r)
    jahr_spalten = [dict(spalten[0], t="Jahr"), spalten[1],
                    {"k": "raten", "t": "Raten", "w": "8%", "fmt": "num"}] + spalten[2:]
    summe = {"monat": "Summe", "raten": sum([r["raten"] for r in jahr_zeilen]),
             "rate": round(sum([r["rate"] for r in jahr_zeilen]), 2),
             "zinsen": round(sum([r["zinsen"] for r in jahr_zeilen]), 2),
             "tilgung": round(sum([r["tilgung"] for r in jahr_zeilen]), 2)}
    verlauf = ist[-24:] + plan[:12]
    return [
        {"grp": k["name"], "tab": "Verlauf", "titel": f"{k['name']}: bisheriger Verlauf und die nächsten 12 Monate",
         "hinweis": hinweis, "spalten": spalten, "zeilen": [zeile(z) for z in verlauf]},
        {"grp": k["name"], "tab": "Je Jahr", "titel": f"{k['name']}: Zinsen und Tilgung je Jahr",
         "hinweis": hinweis, "spalten": jahr_spalten, "zeilen": jahr_zeilen, "summe": summe},
        {"grp": k["name"], "tab": f"Gesamtplan ({len(plan)} Raten offen)",
         "titel": f"{k['name']}: alle Monate bis zur letzten Rate", "hinweis": hinweis, "spalten": spalten,
         "zeilen": [zeile(z) for z in zeilen_ist_plan]}]


def uebersicht(con, heute=None, extra=0.0):
    einrichten(con)
    heute = heute or dt.date.today()
    extra = round(float(extra or 0.0), 2)
    kredite = []
    seiten = []
    hinweise = []
    rest_gesamt = 0.0
    for k in con.execute("SELECT * FROM kredite WHERE aktiv=1 ORDER BY id").fetchall():
        b = _berechne(con, k, heute, 0.0)
        hinweise.extend(b["hinweise"])
        naechste = b["plan"][0] if b["plan"] else None
        info = {"id": k["id"], "name": k["name"], "zins_soll": k["zins_soll"], "zins_eff": k["zins_eff"],
                "rate": k["rate"], "start": k["start_datum"], "auszahlung": b["auszahlung"], "rest": b["rest"],
                "zinsen_bezahlt": b["zinsen_bezahlt"], "tilgung_bezahlt": b["tilgung_bezahlt"],
                "raten_bezahlt": b["raten_bezahlt"], "raten_rest": b["raten_rest"],
                "zinsen_rest": b["zinsen_rest"], "zinsen_gesamt": round(b["zinsen_bezahlt"] + b["zinsen_rest"], 2),
                "ende": _ende_text(b["ende"]), "letzte_rate": b["letzte_rate"],
                "naechste": ({"monat": naechste["monat"], "rate": naechste["rate"], "zinsen": naechste["zinsen"],
                              "tilgung": naechste["tilgung"]} if naechste else None),
                "extra": extra, "ende_extra": "", "raten_rest_extra": None, "zinsen_ersparnis": None}
        if extra > 0:
            b2 = _berechne(con, k, heute, extra)
            info.update({"ende_extra": _ende_text(b2["ende"]), "raten_rest_extra": b2["raten_rest"],
                         "zinsen_ersparnis": round(b["zinsen_rest"] - b2["zinsen_rest"], 2),
                         "monate_frueher": b["raten_rest"] - b2["raten_rest"]})
        kredite.append(info)
        rest_gesamt = round(rest_gesamt + b["rest"], 2)
        seiten.extend(_seiten(k, b, b["zeilen"]))
    return {"kredite": kredite, "seiten": seiten, "hinweise": hinweise, "rest_gesamt": rest_gesamt,
            "berechnet": dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
