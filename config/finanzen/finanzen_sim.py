"""Finanzen: Simulator („Was wäre, wenn …“) für Kontostände Tag für Tag.

Ablage in HA: /config/finanzen/finanzen_sim.py   (wird von pyscript/finanzen_sim.py geladen)

Der Simulator verändert nichts an den echten Daten. Simulierte Umsätze liegen in eigenen Tabellen (sim_posten,
sim_szenarien) und fließen nirgends sonst ein (nicht in Kontostände, E&A, Prognose, Tage oder Umsätze).

Ausgangspunkt: aktuelle Kontostände + bestehende Planung
  - Konten mit Tagesvorschau (Giro, Gemeinschaftskonto …): erkannte Serien, geplante und vorgemerkte Umsätze
    (finanzen_tag.vorschau, hier auf 12 Monate verlängert).
  - Übrige liquide Konten (z. B. Tagesgeld ohne Bankanbindung): aktueller Stand.
  - Girokonto: zusätzlich die noch nicht verplanten Budgets aus E&A (siehe budgets_einrechnen, Regler „Alltagsausgaben“).
  - Optional, nur wenn ein Modul finanzen_extra.py vorhanden ist (gehört nicht zu dieser Vorlage): Extra-Konten bekommen zusätzlich die
    geplanten Zu- und Abgänge aus der Planung der Girokonten, und Überweisungen zwischen Konten mit Vorschau werden beim Empfänger
    gegengebucht (gegenbuchungen). Fehlt das Modul, überspringt der Simulator diesen Teil ohne Fehlermeldung.
Darauf kommen die Posten der eingeschalteten Szenarien. Ergebnis: je Konto und gesamt eine Linie ohne und eine mit
Simulation, dazu Stand am Ende des gewählten Zeithorizonts und tiefster Stand (mit Datum).
"""
import calendar
import datetime as dt
import importlib.util
import os
import sqlite3

# OPTIONAL (nur mit eigenem Modul finanzen_extra.py): Zuordnung geplanter Umsätze (Reiter Tage → „Geplant & vorgemerkt“) zu Extra-Konten
# ohne Bankanbindung. (Text-Teil, Konto-ID): kommt der Text-Teil im Text des geplanten Umsatzes vor (Groß-/Kleinschreibung egal), geht das
# Geld vom Girokonto auf dieses Konto (Ausgang) bzw. kommt von dort (Eingang). Beispiel:  (("Rücklage Auto", "rueckstellungen"),)
# Die Tabelle sim_plan lässt sich auch direkt in der Datenbank pflegen; fehlende Einträge aus PLAN_SEED werden bei jedem Start ergänzt.
PLAN_SEED = ()
TAGE = 365
STANDARD_SZENARIO = "Standard"
WIEDERHOLUNGEN = {"einmalig": 0, "monatlich": 1, "alle 3 Monate": 3, "halbjährlich": 6, "jährlich": 12}
WIEDERHOLUNG_NAME = {v: k for k, v in WIEDERHOLUNGEN.items()}

# Budgets aus E&A: was in der Tagesvorschau nicht schon geplant (bzw. im laufenden Monat gebucht) ist, geht vom Girokonto ab.
# Gilt für alle Kategorien der Gruppe „variabel“ und die zusätzlich genannten.
GIRO = "giro"            # ID des Girokontos; fehlt sie, gilt das erste Konto vom Typ „giro“
BUDGET_AUS_PLAN = True   # False = aus
BUDGET_ZUSATZ = ()       # weitere Kategorie-IDs, z. B. ("persoenliches_budget",)
# Optional: Posten mit diesem Namensteil (klein geschrieben) zählen zum Budget, auch wenn sie anders kategorisiert sind,
# z. B. {"taschengeld": "name des empfängers"}
BUDGET_NAMEN = {}
BUDGET_TAGE = (1, 8, 15, 22)   # Der offene Monatsrest wird in gleichen Teilen an diesen Tagen abgezogen


class SimFehler(ValueError):
    pass


def _lade(datei, name):
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), datei)
    spec = importlib.util.spec_from_file_location(name, pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _de(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


# --------------------------------------------------------------------------- Einrichtung
def einrichten(con):
    con.execute("CREATE TABLE IF NOT EXISTS sim_szenarien (name TEXT PRIMARY KEY, aktiv INTEGER NOT NULL DEFAULT 1)")
    con.execute("""CREATE TABLE IF NOT EXISTS sim_posten (
                   id INTEGER PRIMARY KEY AUTOINCREMENT, szenario TEXT NOT NULL, konto_id TEXT NOT NULL,
                   gegen_id TEXT, datum TEXT NOT NULL, betrag REAL NOT NULL, text TEXT,
                   wiederholung INTEGER NOT NULL DEFAULT 0, anzahl INTEGER NOT NULL DEFAULT 0)""")
    con.execute("CREATE TABLE IF NOT EXISTS sim_plan (muster TEXT NOT NULL, konto_id TEXT NOT NULL, PRIMARY KEY (muster, konto_id))")
    con.executemany("INSERT OR IGNORE INTO sim_plan (muster, konto_id) VALUES (?,?)", PLAN_SEED)
    con.commit()


def _konto_id(con, wert):
    r = con.execute("SELECT id FROM konten WHERE id=? OR name=?", (wert, wert)).fetchone()
    if not r:
        raise SimFehler(f"Unbekanntes Konto: {wert}")
    return r[0]


# --------------------------------------------------------------------------- Pflege
def posten_anlegen(con, szenario, konto, datum, betrag, art="Ausgabe", text=None, wiederholung="einmalig",
                   gegenkonto=None, anzahl=0):
    """Neuer simulierter Umsatz. Mit Gegenkonto: Umbuchung von konto nach gegenkonto (Betrag immer positiv eingeben; Art Einnahme kehrt die Richtung um)."""
    einrichten(con)
    szenario = (szenario or "").strip() or STANDARD_SZENARIO
    konto_id = _konto_id(con, konto)
    gegen_id = None
    if gegenkonto and gegenkonto not in ("(keins)", "(keine)", "-"):
        gegen_id = _konto_id(con, gegenkonto)
        if gegen_id == konto_id:
            raise SimFehler("Konto und Gegenkonto sind gleich")
    try:
        b = abs(round(float(str(betrag).replace(",", ".")), 2))
        d = dt.date.fromisoformat(str(datum)[:10])
    except ValueError:
        raise SimFehler("Datum oder Betrag ungültig")
    if b == 0:
        raise SimFehler("Der Betrag darf nicht 0 sein")
    rhythmus = WIEDERHOLUNGEN.get(str(wiederholung or "einmalig").strip().lower(), None)
    if rhythmus is None:
        raise SimFehler(f"Unbekannte Wiederholung: {wiederholung}")
    # Ausgabe = negativ, Einnahme = positiv. Mit Gegenkonto (Umbuchung): Ausgabe = Geld geht vom Konto zum Gegenkonto,
    # Einnahme = Geld kommt vom Gegenkonto aufs Konto (Richtung kehrt sich um).
    if art != "Einnahme":
        b = -b
    n = int(float(anzahl or 0))
    con.execute("INSERT OR IGNORE INTO sim_szenarien (name, aktiv) VALUES (?, 1)", (szenario,))
    cur = con.execute("""INSERT INTO sim_posten (szenario, konto_id, gegen_id, datum, betrag, text, wiederholung, anzahl)
                         VALUES (?,?,?,?,?,?,?,?)""",
                      (szenario, konto_id, gegen_id, d.isoformat(), b, (text or "").strip() or None, rhythmus, max(0, n)))
    con.commit()
    return {"id": cur.lastrowid, "szenario": szenario}


def posten_loeschen(con, posten_id):
    einrichten(con)
    r = con.execute("SELECT szenario FROM sim_posten WHERE id=?", (int(posten_id),)).fetchone()
    con.execute("DELETE FROM sim_posten WHERE id=?", (int(posten_id),))
    if r:
        _leere_szenarien_entfernen(con)
    con.commit()
    return {"id": int(posten_id)}


def _leere_szenarien_entfernen(con):
    con.execute("DELETE FROM sim_szenarien WHERE name NOT IN (SELECT DISTINCT szenario FROM sim_posten)")


def szenario_umschalten(con, name):
    einrichten(con)
    con.execute("UPDATE sim_szenarien SET aktiv=1-aktiv WHERE name=?", (name,))
    con.commit()
    r = con.execute("SELECT aktiv FROM sim_szenarien WHERE name=?", (name,)).fetchone()
    return {"szenario": name, "aktiv": bool(r[0]) if r else None}


def szenario_loeschen(con, name):
    einrichten(con)
    con.execute("DELETE FROM sim_posten WHERE szenario=?", (name,))
    con.execute("DELETE FROM sim_szenarien WHERE name=?", (name,))
    con.commit()
    return {"szenario": name}


def aktion(con, kind, schluessel, aktion):
    """Aktion aus der Tabelle: kind 'posten' (schluessel = ID) oder 'szenario' (schluessel = Name)."""
    if not aktion:
        return {}
    if kind == "posten":
        if aktion == "loeschen":
            return posten_loeschen(con, schluessel)
    elif kind == "szenario":
        if aktion == "umschalten":
            return szenario_umschalten(con, schluessel)
        if aktion == "loeschen":
            return szenario_loeschen(con, schluessel)
    raise SimFehler(f"Unbekannte Aktion: {kind}/{aktion}")


# --------------------------------------------------------------------------- Rechnung
def _plus_monate(d, n, tag):
    idx = d.year * 12 + (d.month - 1) + n
    j, m = idx // 12, idx % 12 + 1
    return dt.date(j, m, min(tag, calendar.monthrange(j, m)[1]))


def _termine(p, heute, ende):
    """Alle Termine eines Postens zwischen heute und ende (heute eingeschlossen)."""
    start = dt.date.fromisoformat(p["datum"])
    if p["wiederholung"] == 0:
        start = max(start, heute)   # liegt das Datum in der Vergangenheit, wirkt der Umsatz ab heute
        return [start] if start <= ende else []
    out, k = [], 0
    while True:
        d = _plus_monate(start, k * p["wiederholung"], start.day)
        if d > ende or (p["anzahl"] and k >= p["anzahl"]):
            break
        if d >= heute:
            out.append(d)
        k += 1
    return out


def _ms(d):
    return int(dt.datetime.combine(d, dt.time(12)).timestamp() * 1000)


def _punkte(tage, werte):
    """Nur Tage mit geänderter Linie (plus erster und letzter Tag): hält die Datenmenge klein."""
    out, letzter = [], None
    for i, (d, v) in enumerate(zip(tage, werte)):
        if v != letzter or i == len(tage) - 1:
            out.append([_ms(d), round(v, 2)])
            letzter = v
    return out


def _minimum(tage, werte):
    i = min(range(len(werte)), key=lambda x: werte[x])
    return round(werte[i], 2), tage[i].isoformat()


def _gegenstueck(historie, b):
    """Konto, auf dem derselbe Betrag (mit umgekehrtem Vorzeichen) innerhalb weniger Tage gebucht wurde, sonst None."""
    d = dt.date.fromisoformat(str(b["datum"])[:10])
    for c in historie:
        if c["konto_id"] == b["konto_id"] or abs(c["betrag"] + b["betrag"]) > 0.005:
            continue
        if abs((dt.date.fromisoformat(str(c["datum"])[:10]) - d).days) <= 4:
            return c["konto_id"]
    return None


def _extra_ziele(con, tagmod, heute):
    """Zuordnung geplanter Umsätze zu Extra-Konten ohne Bankanbindung über ein optionales Modul finanzen_extra.py.
    Ohne dieses Modul: None (der Simulator rechnet dann ohne diesen Teil)."""
    try:
        ex = _lade("finanzen_extra.py", "finanzen_extra_sim")
        if not ex._eingerichtet(con):
            return None
        ende2konto, regeln, hand = ex._lade_zuordnung(con)
        historie = ex._umsaetze(con, (heute - dt.timedelta(days=400)).isoformat(), heute.isoformat())
    except Exception:
        return None
    serien = {}
    for s in con.execute("SELECT * FROM serien WHERE gesperrt=0"):
        beste = None
        for b in historie:
            if b["konto_id"] != s["konto_id"] or (b["betrag"] > 0) != (s["betrag"] > 0):
                continue
            if tagmod._norm(tagmod._schluessel(b["gegenpartei"], b["verwendungszweck"])) != (tagmod._norm(s["schluessel"]) or s["schluessel"]):
                continue
            if abs(b["betrag"] - s["betrag"]) > abs(s["betrag"]) * 0.1 + 0.5:
                continue
            beste = b
        if beste is not None:
            ziel, _art = ex._ziel(beste, ende2konto, regeln, hand)
            if not ziel:
                ziel = _gegenstueck(historie, beste)   # Umbuchung zwischen zwei synchronisierten Konten
            if ziel:
                serien[s["id"]] = ziel
    plan = [(r[0], r[1]) for r in con.execute("SELECT muster, konto_id FROM sim_plan")]
    return {"serien": serien, "ende2konto": ende2konto, "regeln": regeln, "hand": hand, "modul": ex, "plan": plan}


def _extra_ziel_posten(z, p):
    """Extra-Konto für einen geplanten Posten der Tagesvorschau (Serie über ihre Nummer, sonst über den Text)."""
    if p.get("i") in z["serien"]:
        return z["serien"][p["i"]]
    b = {"id": None, "gegen_ende": None, "betrag": p["b"], "gegenpartei": p["t"], "verwendungszweck": p["t"]}
    ziel, _art = z["modul"]._ziel(b, z["ende2konto"], z["regeln"], z["hand"])
    if ziel:
        return ziel
    text = (p["t"] or "").lower()
    for muster, konto in z["plan"]:
        if muster.lower() in text:
            return konto
    return None


def gegenbuchungen(con, tagmod, voll, heute):
    """Überweisungen zwischen synchronisierten Konten (z. B. Girokonto → Gemeinschaftskonto) in die Tagesvorschau einrechnen:
    Beim Empfänger erscheint der Zugang aus der Planung des Senders, ein dort selbst erkannter Eingang (gleiche Überweisung)
    entfällt, damit nichts doppelt zählt. Verändert voll (Ergebnis von finanzen_tag.vorschau) direkt. Braucht finanzen_extra.py."""
    ziele = _extra_ziele(con, tagmod, heute)
    if not ziele:
        return
    iso = heute.isoformat()
    neu, weg = [], []     # (Konto, Datum, Posten)
    for kid, v in voll.items():
        for t in v["tage"]:
            if t["d"] <= iso:
                continue
            for p in t["p"]:
                if p["a"] in ("bank", "gegenbuchung"):
                    continue
                ziel = _extra_ziel_posten(ziele, p)
                if not ziel or ziel == kid or ziel not in voll:
                    continue
                if p["b"] < 0:
                    neu.append((ziel, t["d"], {"t": "Zugang von " + v["name"] + ": " + p["t"], "b": round(-p["b"], 2),
                                               "k": p.get("k", ""), "a": "gegenbuchung"}))
                elif p.get("i") in ziele["serien"]:
                    weg.append((kid, t["d"], p))
    delta = {}
    for kid, d, p in weg:
        tag = [t for t in voll[kid]["tage"] if t["d"] == d][0]
        tag["p"].remove(p)
        delta.setdefault(kid, {})[d] = delta.setdefault(kid, {}).get(d, 0.0) - p["b"]
    for kid, d, p in neu:
        tag = [t for t in voll[kid]["tage"] if t["d"] == d][0]
        tag["p"].append(p)
        delta.setdefault(kid, {})[d] = delta.setdefault(kid, {}).get(d, 0.0) + p["b"]
    for kid, dd in delta.items():
        lauf = 0.0
        for t in voll[kid]["tage"]:
            if t["d"] > iso:
                lauf += dd.get(t["d"], 0.0)
                t["s"] = round(t["s"] + lauf, 2)
                t["p"].sort(key=lambda x: -x["b"])


def alltag_prozent(con):
    """Regler „Alltagsausgaben in %“: Anteil der variablen E&A-Budgets, mit dem der Simulator rechnet (Standard 100)."""
    con.execute("CREATE TABLE IF NOT EXISTS sim_einstellungen (name TEXT PRIMARY KEY, wert TEXT)")
    r = con.execute("SELECT wert FROM sim_einstellungen WHERE name='alltag_prozent'").fetchone()
    return float(r[0]) if r else 100.0


def alltag_setzen(con, prozent):
    try:
        p = float(str(prozent).replace(",", "."))
    except ValueError:
        raise SimFehler("Prozentwert ungültig")
    if not 0 <= p <= 150:
        raise SimFehler("Alltagsausgaben müssen zwischen 0 und 150 % liegen")
    alltag_prozent(con)   # legt die Tabelle an
    con.execute("INSERT OR REPLACE INTO sim_einstellungen (name, wert) VALUES ('alltag_prozent', ?)", (str(p),))
    con.commit()
    return {"alltag": p}


def _girokonto(con, voll):
    if GIRO in voll:
        return GIRO
    for r in con.execute("SELECT id FROM konten WHERE typ='giro' ORDER BY sortierung, id"):
        if r[0] in voll:
            return r[0]
    return None


def budgets_einrechnen(con, kern, voll, heute, ende):
    """Abzüge vom Girokonto für die noch nicht verplanten Budgets aus E&A: ({Datum: Betrag (negativ)}, {Monat: Rest}).

    Je Monat und Kategorie: Planwert minus künftige Girokonto-Abgänge der Vorschau (gleiche Kategorie oder Namensteil aus
    BUDGET_NAMEN), im laufenden Monat zusätzlich minus Ist. Nie unter 0. Angebrochene Monate am Ende zählen anteilig."""
    giro = _girokonto(con, voll)
    if not giro:
        return {}, {}
    kats = {r["id"]: (r["name"], r["gruppe"]) for r in con.execute("SELECT id, name, gruppe FROM kategorien")}
    iso = heute.isoformat()
    abzug, reste = {}, {}
    faktor = alltag_prozent(con) / 100.0   # wirkt nur auf die Gruppe „variabel“
    j, m = heute.year, heute.month
    while dt.date(j, m, 1) <= ende:
        monat = f"{j}-{m:02d}"
        laufend = (j, m) == (heute.year, heute.month)
        plan, _q = kern.plan_monat(con, j, m)
        ist = kern.ist_monat(con, j, m)[0] if laufend else {}
        posten = [(t["d"], p) for t in voll[giro]["tage"] if t["d"][:7] == monat for p in t["p"] if p["a"] != "gegenbuchung"]
        rest = 0.0
        for kid, soll in plan.items():
            name, gruppe = kats.get(kid, (kid, ""))
            if not soll or soll <= 0 or (gruppe != "variabel" and kid not in BUDGET_ZUSATZ):
                continue
            teil = BUDGET_NAMEN.get(kid)
            gedeckt = max(0.0, ist.get(kid, 0.0))
            for d, p in posten:
                if p["b"] >= 0:
                    continue
                per_name = bool(teil) and teil in (p["t"] or "").lower()
                if p["a"] == "bank":
                    # schon im Ist enthalten, außer es ist anders kategorisiert und zählt nur über den Namen
                    if laufend and per_name and p.get("k") != name:
                        gedeckt += -p["b"]
                elif d > iso and (p.get("k") == name or per_name):
                    gedeckt += -p["b"]
            if gruppe == "variabel":
                soll = soll * faktor
            rest += max(0.0, soll - gedeckt)
        tage = [dt.date(j, m, t) for t in BUDGET_TAGE]
        if laufend:
            tage = [d for d in tage if d > heute]
            if not tage:
                letzter = dt.date(j, m, calendar.monthrange(j, m)[1])
                tage = [letzter] if letzter > heute else []
        if tage and rest:
            for d in tage:
                if d <= ende:
                    abzug[d.isoformat()] = abzug.get(d.isoformat(), 0.0) - rest / len(tage)
        reste[monat] = round(rest, 2)
        j, m = kern._monat_plus(j, m, 1)
    return abzug, reste


def simulation(con, heute=None, tage=TAGE):
    einrichten(con)
    heute = heute or dt.date.today()
    ende = heute + dt.timedelta(days=tage)
    kern = _lade("finanzen_kern.py", "finanzen_kern_sim")
    liste = [heute + dt.timedelta(days=i) for i in range(tage + 1)]
    tagmod = _lade("finanzen_tag.py", "finanzen_tag_sim")
    try:
        tagmod.TAGE_VOR = tage
        voll = tagmod.vorschau(con, heute)["konten"]
    except Exception:
        voll = {}
    basis, namen = {}, {}
    ziele = _extra_ziele(con, tagmod, heute) if voll else None
    korrektur = {}   # Konto-ID -> {Datum: Betrag}: Gegenbuchungen auf Extra-Konten ohne Bankanbindung
    if ziele:
        for kid, v in voll.items():
            for t in v["tage"]:
                if t["d"] < heute.isoformat():
                    continue
                for p in t["p"]:
                    if p["a"] in ("bank", "gegenbuchung"):
                        continue
                    ziel = _extra_ziel_posten(ziele, p)
                    if not ziel or ziel == kid or ziel in voll:   # Umbuchungen zwischen Konten mit Vorschau macht gegenbuchungen()
                        continue
                    korrektur.setdefault(ziel, {})[t["d"]] = korrektur.setdefault(ziel, {}).get(t["d"], 0.0) - p["b"]
    if voll:
        # Optional (finanzen_geplant.GEGENKONTO gepflegt): Abgänge, die auf einem Extra-Konto selbst vorgemerkt sind, stehen in der
        # Tagesvorschau als Zugang auf dem Gegenkonto. Hier gehört der Abgang auf das Extra-Konto (sonst zählt die Gesamtliquidität
        # den Betrag doppelt).
        try:
            gp = _lade("finanzen_geplant.py", "finanzen_geplant_sim")
            for extra_id, ziel_konto in getattr(gp, "GEGENKONTO", {}).items():
                if extra_id in voll or ziel_konto not in voll:
                    continue
                for d, g, _vorg in gp.posten(con, extra_id, heute, ende):
                    if g["betrag"] < 0 and d <= ende:
                        tag_iso = d.isoformat()
                        korrektur.setdefault(extra_id, {})[tag_iso] = korrektur.setdefault(extra_id, {}).get(tag_iso, 0.0) + g["betrag"]
        except Exception:
            pass
    budgets, fehler = None, None
    if voll and BUDGET_AUS_PLAN:
        try:
            giro = _girokonto(con, voll)
            abzug, budgets = budgets_einrechnen(con, kern, voll, heute, ende)
            for d, b in abzug.items():
                korrektur.setdefault(giro, {})[d] = korrektur.setdefault(giro, {}).get(d, 0.0) + b
        except Exception as err:
            fehler = f"Budgets aus E&A nicht eingerechnet ({err!r})"
    for k in kern.konten(con):
        if k["typ"] not in kern.LIQUIDE_TYPEN:
            continue
        a = kern.anker(con, k["id"], heute)
        if not a:
            continue
        namen[k["id"]] = k["name"]
        v = voll.get(k["id"])
        plan = korrektur.get(k["id"], {})
        if v:
            tagwert = {t["d"]: t["s"] for t in v["tage"]}
            lauf, extra, reihe = a["saldo"], 0.0, []
            for d in liste:
                lauf = tagwert.get(d.isoformat(), lauf)
                extra += plan.get(d.isoformat(), 0.0)
                reihe.append(round(lauf + extra, 2))
        else:
            lauf, reihe = a["saldo"], []
            for d in liste:
                lauf = round(lauf + plan.get(d.isoformat(), 0.0), 2)
                reihe.append(lauf)
        basis[k["id"]] = reihe
    szenarien = {r["name"]: bool(r["aktiv"]) for r in con.execute("SELECT name, aktiv FROM sim_szenarien ORDER BY name")}
    index = {d: i for i, d in enumerate(liste)}
    delta = {kid: [0.0] * len(liste) for kid in basis}
    posten_zeilen, ohne_konto = [], []
    for p in con.execute("SELECT * FROM sim_posten ORDER BY szenario, datum, id"):
        aktiv = szenarien.get(p["szenario"], True)
        termine = _termine(p, heute, ende)
        posten_zeilen.append((p, aktiv, termine))
        if not aktiv:
            continue
        for kid, vorz in ((p["konto_id"], 1), (p["gegen_id"], -1)):
            if not kid:
                continue
            if kid not in delta:
                ohne_konto.append(p["id"])
                continue
            for d in termine:
                delta[kid][index[d]] += p["betrag"] * vorz
    sim = {}
    for kid, reihe in basis.items():
        lauf, s = 0.0, []
        for i, b in enumerate(reihe):
            lauf += delta[kid][i]
            s.append(round(b + lauf, 2))
        sim[kid] = s
    zeilen, reihen = [], {}

    def zusammen(name, b, s):
        mb, db = _minimum(liste, b)
        ms, ds = _minimum(liste, s)
        return {"name": name, "heute": round(b[0], 2), "min_basis": mb, "min_basis_datum": db,
                "min_sim": ms, "min_sim_datum": ds, "ende_basis": round(b[-1], 2), "ende_sim": round(s[-1], 2)}

    gesamt_b = [round(sum(basis[k][i] for k in basis), 2) for i in range(len(liste))]
    gesamt_s = [round(sum(sim[k][i] for k in sim), 2) for i in range(len(liste))]
    if basis:
        zeilen.append(zusammen("Gesamt", gesamt_b, gesamt_s))
        reihen["Gesamt"] = {"basis": _punkte(liste, gesamt_b), "sim": _punkte(liste, gesamt_s)}
    for kid in basis:
        zeilen.append(zusammen(namen[kid], basis[kid], sim[kid]))
        reihen[namen[kid]] = {"basis": _punkte(liste, basis[kid]), "sim": _punkte(liste, sim[kid])}
    posten = []
    for p, aktiv, termine in posten_zeilen:
        posten.append({"id": p["id"], "szenario": p["szenario"], "aktiv": aktiv, "datum": p["datum"],
                       "konto": namen.get(p["konto_id"], p["konto_id"]),
                       "gegen": namen.get(p["gegen_id"], p["gegen_id"] or ""), "text": p["text"] or "",
                       "betrag": p["betrag"], "wiederholung": WIEDERHOLUNG_NAME.get(p["wiederholung"], ""),
                       "anzahl": p["anzahl"], "termine": len(termine)})
    anz = {}
    for p in posten:
        anz[p["szenario"]] = anz.get(p["szenario"], 0) + 1
    voll_reihen = {"Gesamt": (gesamt_b, gesamt_s)}
    for kid in basis:
        voll_reihen[namen[kid]] = (basis[kid], sim[kid])
    return {"_liste": liste, "_reihen": voll_reihen,
            "berechnet": _jetzt(), "heute": heute.isoformat(), "zeilen": zeilen, "reihen": reihen,
            "posten": posten, "szenarien": [{"name": n, "aktiv": a, "anzahl": anz.get(n, 0)} for n, a in szenarien.items()],
            "ohne_konto": sorted(set(ohne_konto)), "konten": [namen[k] for k in basis],
            "budgets": budgets, "alltag": alltag_prozent(con), "fehler": fehler}


# --------------------------------------------------------------------------- Anzeige
def seiten(con, heute=None):
    e = simulation(con, heute)
    return seiten_aus(e), e


HORIZONTE = {"1 Monat": 1, "2 Monate": 2, "3 Monate": 3, "6 Monate": 6, "9 Monate": 9, "12 Monate": 12}


def _kennzahlen(e, monate):
    """Tabellenzeilen für den gewählten Zeithorizont (Monate ab heute, höchstens 12)."""
    liste = e["_liste"]
    heute = liste[0]
    ende = _plus_monate(heute, max(1, min(12, int(monate))), heute.day)
    n = max(i for i, d in enumerate(liste) if d <= ende)
    zeilen = []
    for name, (b, s) in e["_reihen"].items():
        i = min(range(n + 1), key=lambda x: s[x])
        zeilen.append({"name": name, "heute": round(b[0], 2), "ende_basis": round(b[n], 2), "ende_sim": round(s[n], 2),
                       "diff": round(s[n] - b[n], 2), "tief": round(s[i], 2) if i > 0 else None,
                       "tief_datum": _de(liste[i].isoformat()) if i > 0 else "–", "_c": "diff",
                       "_cls": "summe" if name == "Gesamt" else ""})
    return liste[n], zeilen


def _datum_anzeige(p, heute):
    if p["wiederholung"] == "einmalig" and p["datum"] < heute:
        return "ab heute"
    return _de(p["datum"])


def seiten_aus(e, monate=12):
    aktive = [s["name"] for s in e["szenarien"] if s["aktiv"]]
    ende, kz = _kennzahlen(e, monate)
    ende_text = _de(ende.isoformat())
    ergebnis = {"tab": "Ergebnis", "titel": (("Szenario: " + ", ".join(aktive)) if aktive else "Kein Szenario eingeschaltet") + f" – Stände bis {ende_text}",
                "hinweis": "„Ohne“ = aktuelle Stände plus bestehende Planung (Serien, geplant, vorgemerkt), „mit“ = zusätzlich die simulierten Umsätze "
                           "der eingeschalteten Szenarien. Tiefster Stand = niedrigster Stand mit Simulation im gewählten Zeitraum; „–“ heißt: "
                           "das Konto fällt nach heute nicht unter seinen heutigen Stand. Den Zeitraum stellst du über „Zeithorizont Tabelle“ ein. "
                           "Die noch nicht verplanten Budgets aus E&A (variable Ausgaben) gehen wöchentlich vom Girokonto ab. "
                           f"Variable Ausgaben gerechnet mit {e.get('alltag', 100):.0f} % des Plans (Regler „Alltagsausgaben“). "
                           "Es ändert sich nichts an den echten Daten."
                           + (f" ACHTUNG: {e['fehler']}." if e.get("fehler") else ""),
                "spalten": [
                    {"k": "name", "t": "Konto", "w": "name", "fmt": "text"},
                    {"k": "heute", "t": "Heute", "fmt": "eur0"},
                    {"k": "ende_basis", "t": f"Ohne Sim. am {ende_text}", "fmt": "eur0"},
                    {"k": "ende_sim", "t": "Mit Sim.", "fmt": "eur0"},
                    {"k": "diff", "t": "Unterschied", "fmt": "eur0", "color": "diff"},
                    {"k": "tief", "t": "Tiefster Stand mit Sim.", "fmt": "eur0"},
                    {"k": "tief_datum", "t": "am", "fmt": "text"}],
                "zeilen": kz}
    aktion_opt = [{"v": "loeschen", "t": "Löschen"}]
    posten = {"tab": f"Umsätze ({len(e['posten'])})", "titel": f"Simulierte Umsätze: {len(e['posten'])}",
              "hinweis": "Neue Umsätze oben im Formular eintragen. Ein Gegenkonto macht daraus eine Umbuchung (Ausgabe: Konto → Gegenkonto, Einnahme: Gegenkonto → Konto). Nur Umsätze eingeschalteter "
                         "Szenarien wirken. Liegt das Datum in der Vergangenheit, wirkt der Umsatz ab heute. "
                         "Anzahl 0 = wiederholt sich bis zum Ende des Zeitraums.",
              "spalten": [
                  {"k": "szenario", "t": "Szenario", "w": "14%", "fmt": "text", "txt": True},
                  {"k": "datum", "t": "Datum", "w": "11%", "fmt": "text"},
                  {"k": "konto", "t": "Konto", "w": "13%", "fmt": "text", "txt": True},
                  {"k": "gegen", "t": "Gegenkonto", "w": "13%", "fmt": "text", "txt": True},
                  {"k": "text", "t": "Text", "w": "20%", "fmt": "text", "txt": True},
                  {"k": "betrag", "t": "Betrag", "w": "9%", "fmt": "eur"},
                  {"k": "wiederholung", "t": "Rhythmus", "w": "10%", "fmt": "text"},
                  {"k": "aktion", "t": "Aktion", "w": "12%", "select": True, "param": "aktion", "dienst": "pyscript.finanzen_sim_aktion"}],
              "optionen": aktion_opt, "dienst": "pyscript.finanzen_sim_aktion",
              "zeilen": [{"szenario": p["szenario"] + ("" if p["aktiv"] else " (aus)"), "datum": _datum_anzeige(p, e["heute"]), "konto": p["konto"],
                          "gegen": p["gegen"], "text": p["text"], "betrag": p["betrag"], "wiederholung": p["wiederholung"],
                          "aktion": "", "_key": {"art": "posten", "schluessel": str(p["id"])}, "_c": "diff",
                          "_cls": "" if p["aktiv"] else "muted"} for p in e["posten"]]}
    szen = {"tab": f"Szenarien ({len(e['szenarien'])})", "titel": f"Szenarien: {len(e['szenarien'])}",
            "hinweis": "Ein Szenario gruppiert Umsätze (z. B. „Urlaub“ oder „Auto kaufen“). Ausgeschaltete Szenarien bleiben gespeichert, wirken aber nicht.",
            "spalten": [
                {"k": "name", "t": "Szenario", "w": "name", "fmt": "text"},
                {"k": "status", "t": "Status", "fmt": "text"},
                {"k": "anzahl", "t": "Umsätze", "fmt": "num"},
                {"k": "aktion", "t": "Aktion", "w": "20%", "select": True, "param": "aktion", "dienst": "pyscript.finanzen_sim_aktion"}],
            "optionen": [{"v": "umschalten", "t": "Ein-/ausschalten"}, {"v": "loeschen", "t": "Löschen (mit Umsätzen)"}],
            "dienst": "pyscript.finanzen_sim_aktion",
            "zeilen": [{"name": s["name"], "status": "eingeschaltet" if s["aktiv"] else "aus", "anzahl": s["anzahl"], "aktion": "",
                        "_key": {"art": "szenario", "schluessel": s["name"]}} for s in e["szenarien"]]}
    return [ergebnis, posten, szen]


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
