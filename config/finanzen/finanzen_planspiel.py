"""Finanzen: Planspiel (Was wäre, wenn sich mein Plan ändert?) – aufgesetzt auf die Fach-Tabellen („Tabellen“).

Ablage in HA: /config/finanzen/finanzen_planspiel.py   (wird von pyscript/finanzen_planspiel.py geladen)

Das Planspiel verändert nichts an den echten Daten (Fach-Tabellen, Plan, E&A, Wochenbudget). Die Änderungen liegen in der
eigenen Tabelle "planspiel_eintrag". Gerechnet wird im Speicher mit denselben Regeln wie in finanzen_fach.berechnen:
  Tabelle → Position → Aktion (Betrag ändern, erhöhen/senken, Position hinzufügen/entfernen, Ø p.M. setzen),
  gültig für einen Monat, bis Jahresende oder dauerhaft. Wie im echten System wirken Änderungen erst ab dem Folgemonat;
  von Hand korrigierte Planwerte (quelle=manuell) bleiben unberührt.
Im Planspiel neu angelegte Positionen erscheinen mit dem Zusatz "(Planspiel)" in der Positionsliste und lassen sich weiter ändern.
Der Unterschied je Monat (Ergebnis der Tabelle mit minus ohne Planspiel) wird auf den Plan der Kategorie der Tabelle gelegt.
Für Kategorien ohne Tabelle (z. B. Gehalt, Kredite, variable Ausgaben) gibt es den Eintrag „Weitere Kategorien (ohne Tabelle)“.
Ergebnis: Spielraum laut Plan (Einnahmen minus Fixkosten, ohne Abzug des persönlichen Budgets), Gesamtausgaben, betroffene Tabellen, Liste der Änderungen.
"""
import calendar
import datetime as dt
import importlib.util
import os
import sqlite3

KAT = "Weitere Kategorien (ohne Tabelle)"
KAT_ID = "kategorie"
VIRTUELL = " (Planspiel)"
AKTIONEN = {"set": "Betrag ändern", "delta": "Betrag erhöhen / senken (±)", "neu": "Position hinzufügen",
            "entfernen": "Position entfernen", "avg": "Ø p.M. setzen (Durchschnitt)"}
GILT = {"monat": "nur in diesem Monat", "jahr": "ab diesem Monat bis Jahresende", "dauer": "ab diesem Monat dauerhaft"}
LAST = 2100 * 12 + 11
_cache = {}


class PlanspielFehler(ValueError):
    pass


def _lade(datei, name):
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), datei)
    spec = importlib.util.spec_from_file_location(name, pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _kern():
    if "kern" not in _cache:
        _cache["kern"] = _lade("finanzen_kern.py", "finanzen_kern_planspiel")
    return _cache["kern"]


def _fach():
    if "fach" not in _cache:
        _cache["fach"] = _lade("finanzen_fach.py", "finanzen_fach_planspiel")
    return _cache["fach"]


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _idx(j, m):
    return j * 12 + m - 1


def _jm(idx):
    return idx // 12, idx % 12 + 1


def einrichten(con):
    con.execute("""CREATE TABLE IF NOT EXISTS planspiel_eintrag (
                   id INTEGER PRIMARY KEY AUTOINCREMENT, tabelle_id TEXT NOT NULL, ziel TEXT NOT NULL, name TEXT NOT NULL,
                   aktion TEXT NOT NULL, ab INTEGER NOT NULL, bis INTEGER NOT NULL, betrag REAL NOT NULL, notiz TEXT,
                   angelegt TEXT)""")
    con.commit()


def _kategorien(con):
    """[(Anzeigename, id, Gruppe)] ohne Umbuchungen; bei doppelten Namen mit Gruppe."""
    ks = [k for k in _kern().kategorien(con) if k["gruppe"] != "umbuchung"]
    zaehler = {}
    for k in ks:
        zaehler[k["name"]] = zaehler.get(k["name"], 0) + 1
    out = [((k["name"] if zaehler[k["name"]] == 1 else f"{k['name']} ({k['gruppe']})"), k["id"], k["gruppe"]) for k in ks]
    out.sort(key=lambda x: x[0].lower())
    return out


def _monatsname(idx):
    j, m = _jm(idx)
    return f"{_kern()._MONATSNAMEN[m - 1]} {j}"


def _kurz(idx):
    j, m = _jm(idx)
    return f"{_kern()._MONATSNAMEN[m - 1][:3]} {str(j)[2:]}"


def _monat_lesen(text):
    try:
        name, jahr = str(text).strip().rsplit(" ", 1)
        return _idx(int(jahr), _kern()._MONATSNAMEN.index(name) + 1)
    except (ValueError, TypeError):
        raise PlanspielFehler("Bitte einen Monat wählen")


def _schluessel(text, tabelle, was):
    s = str(text or "").strip().lower()
    for k, v in tabelle.items():
        if s in (k, v.lower()):
            return k
    raise PlanspielFehler(f"Bitte {was} wählen")


def optionen(con, heute=None):
    """Auswahllisten für die Maske."""
    heute = heute or dt.date.today()
    fach = _fach()
    fach._schema(con)
    start = _idx(heute.year, heute.month) + 1      # Änderungen wirken erst ab dem Folgemonat
    jahre = fach._jahre(con)
    ende = _idx(max(jahre), 12) if jahre else start + 11
    if ende < start:
        ende = start + 11
    return {"tabellen": [r[0] for r in con.execute("SELECT titel FROM fach_tabellen ORDER BY sortierung")] + [KAT],
            "monate": [_monatsname(i) for i in range(start, ende + 1)],
            "aktionen": list(AKTIONEN.values()), "gilt": list(GILT.values())}


def positionen_liste(con, tabelle):
    einrichten(con)
    if tabelle == KAT:
        return [l for l, _i, _g in _kategorien(con)]
    fach = _fach()
    liste = list(fach.positionen(con, tabelle)["positionen"])
    try:
        tid = fach._tabelle_id(con, tabelle)
    except Exception:
        return liste
    for (nm,) in con.execute("SELECT name FROM planspiel_eintrag WHERE tabelle_id=? AND aktion='neu' ORDER BY id",
                             (str(tid),)).fetchall():
        if nm + VIRTUELL not in liste:
            liste.append(nm + VIRTUELL)
    return liste


# --------------------------------------------------------------------------- Pflege
def anlegen(con, tabelle, position, aktion, name, monat, gilt, betrag, notiz=None, heute=None):
    einrichten(con)
    fach = _fach()
    heute = heute or dt.date.today()
    a = _schluessel(aktion, AKTIONEN, "eine Aktion")
    g = _schluessel(gilt, GILT, "den Zeitraum (Gilt)")
    ab = _monat_lesen(monat)
    if ab <= _idx(heute.year, heute.month):
        raise PlanspielFehler("Änderungen wirken wie in den Tabellen erst ab dem Folgemonat")
    try:
        b = round(float(str(betrag).replace(",", ".")), 2)
    except (TypeError, ValueError):
        raise PlanspielFehler("Betrag fehlt oder ist ungültig")
    bis = {"monat": ab, "jahr": _idx(_jm(ab)[0], 12), "dauer": LAST}[g]
    if not tabelle or tabelle == "unknown":
        raise PlanspielFehler("Bitte eine Tabelle wählen")
    if tabelle == KAT:
        if a in ("neu", "avg"):
            raise PlanspielFehler("„Position hinzufügen“ und „Ø setzen“ gibt es nur für Tabellen. Hier bitte „Betrag ändern“ nehmen")
        ids = {l: (i, ) for l, i, _g in _kategorien(con)}
        if position not in ids:
            raise PlanspielFehler("Bitte eine Kategorie wählen")
        tid, ziel, anzeige = KAT_ID, ids[position][0], position
        if a == "entfernen":
            a, b, bis = "set", 0.0, LAST
    else:
        try:
            tid = fach._tabelle_id(con, tabelle)
        except fach.FachFehler:
            raise PlanspielFehler("Bitte eine Tabelle wählen")
        tid = str(tid)
        typ = con.execute("SELECT typ FROM fach_tabellen WHERE id=?", (tid,)).fetchone()[0]
        virtuell = None
        if a == "neu":
            nm = (name or "").strip()
            if len(nm) < 2:
                raise PlanspielFehler("Bitte unter „Neue Position: Name“ einen Namen eintragen")
            if typ == "bilanz":
                raise PlanspielFehler("Bei Gas und Strom lassen sich nur vorhandene Positionen ändern")
            if con.execute("SELECT 1 FROM fach_zeilen WHERE tabelle_id=? AND aktiv=1 AND lower(name)=lower(?)",
                           (tid, nm)).fetchone():
                raise PlanspielFehler(f"„{nm}“ gibt es in dieser Tabelle schon")
            vorhanden = con.execute(
                "SELECT name FROM planspiel_eintrag WHERE tabelle_id=? AND aktion='neu' AND lower(name)=lower(?)",
                (tid, nm)).fetchone()
            if vorhanden:           # Position gibt es im Planspiel schon: neuer Betrag für diese Position
                virtuell, a = vorhanden[0], "set"
            else:
                ziel, anzeige = nm, nm
        elif str(position).endswith(VIRTUELL):
            nm = str(position)[:-len(VIRTUELL)]
            row = con.execute("SELECT name FROM planspiel_eintrag WHERE tabelle_id=? AND aktion='neu' AND lower(name)=lower(?)",
                              (tid, nm)).fetchone()
            if not row:
                raise PlanspielFehler("Diese Planspiel-Position gibt es nicht mehr. Bitte neu wählen")
            virtuell = row[0]
        if virtuell:
            ziel, anzeige = "n:" + virtuell.lower(), virtuell
            if a == "avg" and not typ.startswith("durchschnitt"):
                raise PlanspielFehler("Ein Ø p.M. gibt es nur in Tabellen mit Durchschnitt (z. B. Abos, Rückstellungen)")
            if a == "entfernen":
                b, bis = 0.0, LAST
        elif a != "neu":
            z = con.execute("SELECT id, name FROM fach_zeilen WHERE tabelle_id=? AND aktiv=1 AND name=?",
                            (tid, position)).fetchone()
            if not z:
                raise PlanspielFehler("Bitte eine Position wählen")
            ziel, anzeige = str(z[0]), z[1]
            if a == "avg" and not typ.startswith("durchschnitt"):
                raise PlanspielFehler("Ein Ø p.M. gibt es nur in Tabellen mit Durchschnitt (z. B. Abos, Rückstellungen)")
            if a == "entfernen":
                b, bis = 0.0, LAST
    if a in ("delta", "neu") and b == 0:
        raise PlanspielFehler("Der Betrag darf nicht 0 sein")
    cur = con.execute("""INSERT INTO planspiel_eintrag (tabelle_id, ziel, name, aktion, ab, bis, betrag, notiz, angelegt)
                         VALUES (?,?,?,?,?,?,?,?,?)""",
                      (tid, ziel, anzeige, a, ab, bis, b, (notiz or "").strip() or None, _jetzt()))
    con.commit()
    return {"id": cur.lastrowid}


def loeschen(con, eintrag_id):
    einrichten(con)
    r = con.execute("SELECT tabelle_id, name, aktion FROM planspiel_eintrag WHERE id=?", (int(eintrag_id),)).fetchone()
    con.execute("DELETE FROM planspiel_eintrag WHERE id=?", (int(eintrag_id),))
    if r and r[2] == "neu":     # abhängige Änderungen an dieser Planspiel-Position entfernen
        con.execute("DELETE FROM planspiel_eintrag WHERE tabelle_id=? AND ziel=?", (r[0], "n:" + r[1].lower()))
    con.commit()
    return {"id": int(eintrag_id)}


def letzte_rueckgaengig(con):
    einrichten(con)
    r = con.execute("SELECT id FROM planspiel_eintrag ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        raise PlanspielFehler("Es gibt keine Änderung im Planspiel")
    return loeschen(con, r[0])


def zuruecksetzen(con):
    einrichten(con)
    n = con.execute("SELECT COUNT(*) FROM planspiel_eintrag").fetchone()[0]
    con.execute("DELETE FROM planspiel_eintrag")
    con.commit()
    return {"geloescht": n}


def aktion(con, kind, schluessel, aktion):
    if not aktion:
        return {}
    if kind == "eintrag" and aktion == "loeschen":
        return loeschen(con, schluessel)
    raise PlanspielFehler(f"Unbekannte Aktion: {kind}/{aktion}")


# --------------------------------------------------------------------------- Rechnung
def _ergebnis(fach, t, zeilen, werte, avg, jahr):
    """Ergebnis (12 Monate) einer Tabelle für ein Jahr – gleiche Regeln wie finanzen_fach.berechnen, aber im Speicher."""
    out = []
    for z in zeilen:
        w = [werte.get((z["id"], jahr, m), 0.0) for m in range(1, 13)]
        eff = [round(x * fach._sonntage(jahr, m), 2) for m, x in enumerate(w, 1)] if z["art"] == "faktor" else w
        summe = round(sum(eff), 2)
        auto = fach._aufrunden(summe / 12) if t["typ"] == "durchschnitt" else round(summe / 12, 2)
        manuell = avg.get((z["id"], jahr))
        out.append({"art": z["art"], "eff": eff, "avg": auto if manuell is None else manuell})
    if t["typ"].startswith("durchschnitt"):
        return [round(sum(z["avg"] for z in out), 2)] * 12
    if t["typ"] == "bilanz":
        return [round(sum(z["eff"][m] for z in out if z["art"] == "einzahlung"), 2) for m in range(12)]
    im_plan = getattr(fach, "im_plan", lambda z: True)   # Faktor-Positionen (Taschengeld) zählen ggf. nicht im Plan
    return [round(sum(z["eff"][m] for z in out if im_plan(z)), 2) for m in range(12)]


def _anwenden_fach(eintraege, jahr, zeilen, werte, avg):
    virt = {e["name"].lower(): -e["id"] for e in eintraege if e["aktion"] == "neu"}
    for e in eintraege:
        a = e["aktion"]
        if a == "neu":
            zid = -e["id"]
            if not any(z["id"] == zid for z in zeilen):
                zeilen.append({"id": zid, "name": e["name"], "art": "wert"})
        elif str(e["ziel"]).startswith("n:"):
            zid = virt.get(str(e["ziel"])[2:])
            if zid is None:
                continue
        else:
            zid = int(e["ziel"])
        if a == "avg":
            if any(e["ab"] <= _idx(jahr, m) <= e["bis"] for m in range(1, 13)):
                avg[(zid, jahr)] = e["betrag"]
            continue
        for m in range(1, 13):
            if not e["ab"] <= _idx(jahr, m) <= e["bis"]:
                continue
            if a in ("set", "neu"):
                werte[(zid, jahr, m)] = e["betrag"]
            elif a == "delta":
                werte[(zid, jahr, m)] = round(werte.get((zid, jahr, m), 0.0) + e["betrag"], 2)
            elif a == "entfernen":
                werte[(zid, jahr, m)] = 0.0


def _summen(plan, gruppen, kern):
    ein = fix = var = 0.0
    for kid, v in plan.items():
        g = gruppen.get(kid)
        if g == "einnahme":
            ein += v
        elif g == "variabel":
            var += v
        elif g in kern.AUSGABE_GRUPPEN:
            fix += v
    return ein, fix, var


def _spielraum(plan, gruppen, kern):
    """Einnahmen minus Fixkosten; das persönliche Budget zählt zum Spielraum und wird nicht abgezogen."""
    ein, fix, _var = _summen(plan, gruppen, kern)
    return round(ein - fix + sum(plan.get(k) or 0 for k in kern.SPIELRAUM_KATEGORIEN), 2)


def _zeitraum(e):
    if e["bis"] >= LAST:
        return f"ab {_kurz(e['ab'])}"
    return _kurz(e["ab"]) if e["bis"] == e["ab"] else f"{_kurz(e['ab'])} – {_kurz(e['bis'])}"


def rechnen(con, heute=None):
    einrichten(con)
    kern, fach = _kern(), _fach()
    fach._schema(con)
    heute = heute or dt.date.today()
    start = _idx(heute.year, heute.month)
    aktuell = (heute.year, heute.month)
    kats = {k["id"]: k for k in kern.kategorien(con)}
    gruppen = {kid: k["gruppe"] for kid, k in kats.items()}
    eintraege = [dict(r) for r in con.execute("SELECT * FROM planspiel_eintrag ORDER BY id")]
    basis, sim = {}, {}
    for idx in range(start - 1, start + 12):
        j, m = _jm(idx)
        plan, _x = kern.plan_monat(con, j, m)
        basis[idx], sim[idx] = dict(plan), dict(plan)

    # Tabellen: Unterschied (mit minus ohne Planspiel) je Monat auf den Plan der Kategorie legen
    delta, tabellen = {}, {}
    for tid in dict.fromkeys(e["tabelle_id"] for e in eintraege if e["tabelle_id"] != KAT_ID):
        trow = con.execute("SELECT * FROM fach_tabellen WHERE id=?", (tid,)).fetchone()
        if not trow:
            continue
        tabellen[tid] = (trow["titel"], trow["kategorie_id"])
        es = [e for e in eintraege if e["tabelle_id"] == tid]
        for jahr in fach._jahre(con):
            t, zeilen, werte, avg = fach._lade(con, tid, jahr)
            ohne = _ergebnis(fach, t, zeilen, werte, avg, jahr)
            z2, w2, a2 = list(zeilen), dict(werte), dict(avg)
            _anwenden_fach(es, jahr, z2, w2, a2)
            mit = _ergebnis(fach, t, z2, w2, a2, jahr)
            for m in range(1, 13):
                if (jahr, m) <= aktuell or abs(mit[m - 1] - ohne[m - 1]) < 0.005:
                    continue
                q = con.execute("SELECT quelle FROM plan WHERE jahr=? AND monat=? AND kategorie_id=?",
                                (jahr, m, t["kategorie_id"])).fetchone()
                if q and q[0] == "manuell":
                    continue
                key = (t["kategorie_id"], _idx(jahr, m))
                delta[key] = delta.get(key, 0.0) + (mit[m - 1] - ohne[m - 1])
    for (kid, idx), d in delta.items():
        if idx in sim:
            sim[idx][kid] = round(sim[idx].get(kid, 0.0) + d, 2)
    # Kategorien ohne Tabelle
    for e in (x for x in eintraege if x["tabelle_id"] == KAT_ID):
        for idx in range(start, start + 12):
            if e["ab"] <= idx <= e["bis"]:
                if e["aktion"] == "set":
                    sim[idx][e["ziel"]] = e["betrag"]
                elif e["aktion"] == "delta":
                    sim[idx][e["ziel"]] = round(sim[idx].get(e["ziel"], 0.0) + e["betrag"], 2)

    def kennzahlen(plan):
        ein, fix, var = _summen(plan, gruppen, kern)
        return round(ein, 2), round(fix, 2), round(var, 2)

    zf, zg = [], []
    sf = {"heute": 0.0, "sim": 0.0}
    sg = {"fh": 0.0, "fs": 0.0, "gh": 0.0, "gs": 0.0}
    vor = _spielraum(basis[start - 1], gruppen, kern)
    for idx in range(start, start + 12):
        j, m = _jm(idx)
        eh, fh, vh = kennzahlen(basis[idx])
        es_, fs, vs = kennzahlen(sim[idx])
        frei_h, frei_s = _spielraum(basis[idx], gruppen, kern), _spielraum(sim[idx], gruppen, kern)
        wochen = calendar.monthrange(j, m)[1] / 7.0
        zf.append({"monat": _monatsname(idx), "heute": frei_h, "sim": frei_s, "diff": round(frei_s - frei_h, 2),
                   "woche": round(frei_s / wochen, 2), "vormonat": round(frei_s - vor, 2), "rest": round(frei_s - vs, 2)})
        vor = frei_s
        zg.append({"monat": _monatsname(idx), "fix_h": fh, "fix_s": fs, "fix_d": round(fs - fh, 2), "var": vs,
                   "ges_h": round(fh + vh, 2), "ges_s": round(fs + vs, 2), "ges_d": round(fs + vs - fh - vh, 2)})
        sf["heute"] += frei_h
        sf["sim"] += frei_s
        sg["fh"] += fh
        sg["fs"] += fs
        sg["gh"] += fh + vh
        sg["gs"] += fs + vs
    n = len(eintraege)
    nt = f"{n} Änderung{'en' if n != 1 else ''}"
    hinweis_basis = ("Das Planspiel ändert nichts am echten Plan, an den Tabellen oder am Wochenbudget. Wie in den Tabellen wirken "
                     "Änderungen erst ab dem Folgemonat. ")
    frei = {
        "tab": "Spielraum", "titel": f"Planspiel mit {nt} – Spielraum laut Plan je Monat",
        "hinweis": ("„Spielraum“ = Einnahmen minus Fixkosten laut Plan, ohne Abzug des persönlichen Budgets (wie in E&A): das Geld, das für Lebenshaltung und Persönliches bleibt. "
                    "„Pro Woche“ = Planspiel-Wert geteilt durch die Wochen des Monats. „Zum Vormonat“ vergleicht den Planspiel-Wert mit dem "
                    "Vormonat (im ersten Monat mit dem echten Vormonat). „Rest nach Lebenshaltung“ zieht zusätzlich die geplanten "
                    "variablen Ausgaben ab. ") + hinweis_basis,
        "spalten": [
            {"k": "monat", "t": "Monat", "w": "name", "fmt": "text"},
            {"k": "heute", "t": "Spielraum heute", "fmt": "eur0"},
            {"k": "sim", "t": "Spielraum mit Planspiel", "fmt": "eur0"},
            {"k": "diff", "t": "Unterschied", "fmt": "eur0", "color": "diff"},
            {"k": "woche", "t": "Pro Woche mit Planspiel", "fmt": "eur0"},
            {"k": "vormonat", "t": "Zum Vormonat", "fmt": "eur0", "color": "diff"},
            {"k": "rest", "t": "Rest nach Lebenshaltung", "fmt": "eur0", "color": "diff"}],
        "zeilen": zf,
        "summe": {"monat": "Summe 12 Monate", "heute": round(sf["heute"], 2), "sim": round(sf["sim"], 2),
                  "diff": round(sf["sim"] - sf["heute"], 2)}}
    ausgaben = {
        "tab": "Gesamtausgaben", "titel": f"Planspiel mit {nt} – Ausgaben je Monat (der umgekehrte Blick)",
        "hinweis": ("Fixkosten = alle geplanten Ausgaben-Gruppen laut E&A (Fixkosten, Umlage GK, Rückstellungen, Sparen, Kredite, "
                    "abzüglich Erstattungen). Gesamtausgaben = Fixkosten plus geplante variable Ausgaben. „Mehr / weniger“: + = du gibst "
                    "mehr aus, − = weniger. ") + hinweis_basis,
        "spalten": [
            {"k": "monat", "t": "Monat", "w": "name", "fmt": "text"},
            {"k": "fix_h", "t": "Fixkosten heute", "fmt": "eur0"},
            {"k": "fix_s", "t": "Fixkosten mit Planspiel", "fmt": "eur0"},
            {"k": "fix_d", "t": "Mehr (+) / weniger (−) Fixkosten", "fmt": "eur0"},
            {"k": "var", "t": "Variabel (Plan)", "fmt": "eur0"},
            {"k": "ges_h", "t": "Gesamtausgaben heute", "fmt": "eur0"},
            {"k": "ges_s", "t": "Gesamtausgaben mit Planspiel", "fmt": "eur0"},
            {"k": "ges_d", "t": "Mehr (+) / weniger (−) gesamt", "fmt": "eur0"}],
        "zeilen": zg,
        "summe": {"monat": "Summe 12 Monate", "fix_h": round(sg["fh"], 2), "fix_s": round(sg["fs"], 2),
                  "fix_d": round(sg["fs"] - sg["fh"], 2), "ges_h": round(sg["gh"], 2), "ges_s": round(sg["gs"], 2),
                  "ges_d": round(sg["gs"] - sg["gh"], 2)}}

    # betroffene Tabellen / Kategorien: Plan der Kategorie je Monat heute und mit Planspiel
    ziele = [(titel + " (Tabelle)", kid) for titel, kid in tabellen.values()]
    for e in eintraege:
        if e["tabelle_id"] == KAT_ID and (e["name"], e["ziel"]) not in [(z, k) for z, k in ziele]:
            ziele.append((e["name"], e["ziel"]))
    sp = [{"k": "name", "t": "Tabelle / Kategorie", "w": "name", "fmt": "text"}]
    sp += [{"k": f"m{i}", "t": _kurz(start + i), "fmt": "eur"} for i in range(12)]
    sp.append({"k": "summe", "t": "Summe", "fmt": "eur"})
    kz = []
    for name, kid in ziele:
        h, s, d = {"name": f"{name} heute"}, {"name": "mit Planspiel"}, {"name": "Änderung", "_cls": "zw"}
        sh = ss = 0.0
        for i in range(12):
            vh, vs = round(basis[start + i].get(kid, 0.0), 2), round(sim[start + i].get(kid, 0.0), 2)
            h[f"m{i}"], s[f"m{i}"], d[f"m{i}"] = vh, vs, round(vs - vh, 2)
            sh += vh
            ss += vs
        h["summe"], s["summe"], d["summe"] = round(sh, 2), round(ss, 2), round(ss - sh, 2)
        kz += [h, s, d]
    betroffen = {
        "tab": "Betroffene Tabellen",
        "titel": "Plan der betroffenen Tabellen und Kategorien je Monat" if kz else "Noch keine Tabelle betroffen",
        "hinweis": ("Das ist der Plan-Wert je Monat, den E&A für die Kategorie der Tabelle zeigen würde (bei Ausgaben ist + mehr Ausgabe). "
                    "Bei Tabellen mit Ø p.M. ist es der Durchschnitt, der für alle Folgemonate gilt." if kz else
                    "Im Formular eine Änderung eintragen, dann erscheint hier die Entwicklung je Tabelle."),
        "spalten": sp, "zeilen": kz}

    aenderungen = {
        "tab": f"Änderungen ({n})", "titel": f"Änderungen im Planspiel: {n}",
        "hinweis": "„Rückgängig“ entfernt die einzelne Änderung. Wird eine neu angelegte Position zurückgenommen, entfallen auch ihre späteren Änderungen. Alle auf einmal entfernst du mit „Planspiel zurücksetzen“ im Formular.",
        "spalten": [
            {"k": "tabelle", "t": "Tabelle", "w": "16%", "fmt": "text", "txt": True},
            {"k": "position", "t": "Position", "w": "20%", "fmt": "text", "txt": True},
            {"k": "aktion_text", "t": "Aktion", "w": "15%", "fmt": "text", "txt": True},
            {"k": "zeitraum", "t": "Zeitraum", "w": "13%", "fmt": "text"},
            {"k": "betrag", "t": "Betrag", "w": "9%", "fmt": "eur"},
            {"k": "notiz", "t": "Notiz", "w": "14%", "fmt": "text", "txt": True},
            {"k": "aktion", "t": "Aktion", "w": "13%", "select": True, "param": "aktion", "dienst": "pyscript.finanzen_planspiel_aktion"}],
        "optionen": [{"v": "loeschen", "t": "Rückgängig"}],
        "dienst": "pyscript.finanzen_planspiel_aktion",
        "zeilen": [{"tabelle": (tabellen.get(e["tabelle_id"]) or ("Weitere Kategorien",))[0], "position": e["name"],
                    "aktion_text": AKTIONEN[e["aktion"]], "zeitraum": _zeitraum(e), "betrag": e["betrag"],
                    "notiz": e["notiz"] or "", "aktion": "", "_key": {"art": "eintrag", "schluessel": str(e["id"])}}
                   for e in eintraege]}
    return {"seiten": [frei, ausgaben, betroffen, aenderungen], "anzahl": n, "berechnet": _jetzt()}


def selbsttest(con):
    """Vergleicht die Speicher-Rechnung ohne Änderungen mit finanzen_fach.berechnen (alle Tabellen und Jahre)."""
    fach = _fach()
    fach._schema(con)
    abweichungen, geprueft = [], 0
    for (tid,) in con.execute("SELECT id FROM fach_tabellen").fetchall():
        for jahr in fach._jahre(con):
            t, zeilen, werte, avg = fach._lade(con, tid, jahr)
            mein = _ergebnis(fach, t, zeilen, werte, avg, jahr)
            echt = fach.berechnen(con, tid, jahr)["ergebnis"]
            geprueft += 1
            if any(abs(a - b) > 0.005 for a, b in zip(mein, echt)):
                abweichungen.append([tid, jahr, mein, echt])
    return {"geprueft": geprueft, "abweichungen": abweichungen}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
