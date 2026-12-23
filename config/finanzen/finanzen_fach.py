"""Fach-Tabellen: Berechnungsgrundlagen der Rückstellungen und Sammelpositionen (Ersatz der Excel-Untertabellen).

Ablage in HA: /config/finanzen/finanzen_fach.py     Startdaten: /config/finanzen/fach_seed.json

Arten von Tabellen:
  durchschnitt  Zahlungen je Position und Monat; Durchschnitt je Position = AUFRUNDEN(Jahressumme / 12),
                (von Hand überschreibbar); Plan in E&A = Summe der Durchschnitte.  Gezahlte Posten werden in den
                Bankumsätzen erkannt (gleicher Betrag im Monat) und grün markiert.
  durchschnitt_exakt  wie durchschnitt, aber Jahressumme / 12 ohne Aufrunden.
  bilanz        Gas / Strom: Abschlag (kosten) gegen Guthaben (gutschrift) und Einzahlung (einzahlung);
                Plan in E&A = Einzahlung; Differenz und Saldo zeigen, ob die Einzahlungen die Kosten decken.
  summe         Beträge je Position und Monat; Plan in E&A = Summe der Positionen.
                Positionen der Art "faktor" (Taschengeld) gelten je Sonntag: Betrag = Faktor x Anzahl Sonntage.
                Sie zählen nicht im Ergebnis / Plan in E&A (FAKTOR_IM_PLAN): Das Taschengeld wird bar gezahlt und
                steckt schon im Bargeld-Budget (Kategorie Bargeld); sonst wäre es im Plan doppelt.
Änderungen wirken nur auf Monate NACH dem aktuellen Monat; Monate bis einschließlich heute bleiben im
Plan unverändert (Excel: "Durchschnitt alt").  Von Hand korrigierte Planwerte (quelle=manuell) bleiben unberührt.

Positionen entfernen: "ab Jahr X" (bis_jahr = X-1) blendet die Position ab dem Jahr X aus; frühere Jahre behalten sie
samt Werten.  Ohne Jahr wird sie in allen Jahren ausgeblendet (aktiv = 0).  Die Werte bleiben immer erhalten:
Eine Position mit gleichem Namen wieder hinzufügen stellt sie in allen Jahren wieder her.
"""
import calendar
import datetime as dt
import json
import os
import sqlite3
from decimal import ROUND_UP, Decimal

MONATE = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"]


class FachFehler(ValueError):
    pass


DDL = """
CREATE TABLE IF NOT EXISTS fach_tabellen (
    id TEXT PRIMARY KEY, titel TEXT NOT NULL, typ TEXT NOT NULL, kategorie_id TEXT NOT NULL,
    sortierung INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS fach_zeilen (
    id INTEGER PRIMARY KEY AUTOINCREMENT, tabelle_id TEXT NOT NULL, name TEXT NOT NULL,
    art TEXT NOT NULL DEFAULT 'wert', sortierung INTEGER NOT NULL DEFAULT 0, aktiv INTEGER NOT NULL DEFAULT 1,
    bis_jahr INTEGER,
    UNIQUE (tabelle_id, name));
CREATE TABLE IF NOT EXISTS fach_werte (
    zeile_id INTEGER NOT NULL, jahr INTEGER NOT NULL, monat INTEGER NOT NULL, betrag REAL NOT NULL,
    PRIMARY KEY (zeile_id, jahr, monat));
CREATE TABLE IF NOT EXISTS fach_avg (
    zeile_id INTEGER NOT NULL, jahr INTEGER NOT NULL, betrag REAL NOT NULL, PRIMARY KEY (zeile_id, jahr));
"""


# Position ist im Jahr ? sichtbar: aktiv und (kein Ende oder Ende nicht vor dem Jahr)
SICHTBAR = "aktiv=1 AND (bis_jahr IS NULL OR bis_jahr >= ?)"

# Faktor-Positionen (Taschengeld je Sonntag) im Ergebnis / Plan in E&A mitzählen?  False: Das Taschengeld wird bar
# gezahlt und ist schon im Bargeld-Budget enthalten; die Position bleibt sichtbar, zählt aber nicht in den Plan.
# True: Taschengeld wird überwiesen und gehört in den Plan der Tabelle.
FAKTOR_IM_PLAN = False


def im_plan(z):
    """Zählt die Position (Dict mit "art") im Ergebnis / Plan in E&A?"""
    return FAKTOR_IM_PLAN or z["art"] != "faktor"


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _sonntage(jahr, monat):
    return sum(1 for t in range(1, calendar.monthrange(jahr, monat)[1] + 1)
               if dt.date(jahr, monat, t).weekday() == 6)


def _aufrunden(x):
    """Wie Excel AUFRUNDEN(x; 0): vom Nullpunkt weg."""
    return float(Decimal(str(round(x, 6))).quantize(Decimal("1"), rounding=ROUND_UP))


def _schema(con):
    con.executescript(DDL)
    if "bis_jahr" not in [r[1] for r in con.execute("PRAGMA table_info(fach_zeilen)")]:
        con.execute("ALTER TABLE fach_zeilen ADD COLUMN bis_jahr INTEGER")
    con.commit()


# --------------------------------------------------------------------------- Einrichtung
def einrichten(con, seed_pfade):
    """Tabellen anlegen und fehlende aus den Startdateien ergänzen (idempotent)."""
    _schema(con)
    if isinstance(seed_pfade, str):
        seed_pfade = [seed_pfade]
    vorhanden = {r[0] for r in con.execute("SELECT id FROM fach_tabellen")}
    sort = con.execute("SELECT COALESCE(MAX(sortierung), -10) + 10 FROM fach_tabellen").fetchone()[0]
    n = 0
    neu = []
    for pfad in seed_pfade:
        if not os.path.exists(pfad):
            continue
        for t in json.load(open(pfad, encoding="utf-8")):
            if t["id"] in vorhanden:
                continue
            if not con.execute("SELECT 1 FROM kategorien WHERE id=?", (t["kategorie"],)).fetchone():
                raise FachFehler(f"Kategorie fehlt: {t['kategorie']}")
            con.execute("INSERT INTO fach_tabellen VALUES (?,?,?,?,?)",
                        (t["id"], t["titel"], t["typ"], t["kategorie"], sort))
            sort += 10
            for zi, z in enumerate(t["zeilen"]):
                cur = con.execute("INSERT INTO fach_zeilen (tabelle_id, name, art, sortierung) VALUES (?,?,?,?)",
                                  (t["id"], z["name"], z["art"], zi * 10))
                for jahr, werte in z["werte"].items():
                    for m, b in enumerate(werte, 1):
                        con.execute("INSERT INTO fach_werte VALUES (?,?,?,?)", (cur.lastrowid, int(jahr), m, b))
                for jahr, b in z.get("avg", {}).items():
                    con.execute("INSERT INTO fach_avg VALUES (?,?,?)", (cur.lastrowid, int(jahr), b))
                n += 1
            neu.append(t["id"])
    con.commit()
    return {"importiert": n, "tabellen": neu}


# --------------------------------------------------------------------------- Rechnen
def _lade(con, tid, jahr=None):
    t = con.execute("SELECT * FROM fach_tabellen WHERE id=?", (tid,)).fetchone()
    if jahr is None:
        zeilen = [dict(r) for r in con.execute(
            "SELECT * FROM fach_zeilen WHERE tabelle_id=? AND aktiv=1 ORDER BY sortierung, id", (tid,))]
    else:
        zeilen = [dict(r) for r in con.execute(
            f"SELECT * FROM fach_zeilen WHERE tabelle_id=? AND {SICHTBAR} ORDER BY sortierung, id", (tid, int(jahr)))]
    ids = [z["id"] for z in zeilen]
    werte = {}
    avg = {}
    if ids:
        marks = ",".join("?" * len(ids))
        for r in con.execute(f"SELECT * FROM fach_werte WHERE zeile_id IN ({marks})", ids):
            werte[(r["zeile_id"], r["jahr"], r["monat"])] = r["betrag"]
        for r in con.execute(f"SELECT * FROM fach_avg WHERE zeile_id IN ({marks})", ids):
            avg[(r["zeile_id"], r["jahr"])] = r["betrag"]
    return dict(t), zeilen, werte, avg


def _jahre(con):
    return sorted(r[0] for r in con.execute("SELECT DISTINCT jahr FROM fach_werte"))


def berechnen(con, tid, jahr):
    """Zeilenwerte, Summen und Ergebnis (12 Monate) einer Tabelle für ein Jahr."""
    t, zeilen, werte, avg = _lade(con, tid, jahr)
    out = []
    for z in zeilen:
        w = [werte.get((z["id"], jahr, m), 0.0) for m in range(1, 13)]
        eff = [round(x * _sonntage(jahr, m), 2) for m, x in enumerate(w, 1)] if z["art"] == "faktor" else w
        summe = round(sum(eff), 2)
        auto = _aufrunden(summe / 12) if t["typ"] == "durchschnitt" else round(summe / 12, 2)
        manuell = avg.get((z["id"], jahr))
        out.append({"id": z["id"], "name": z["name"], "art": z["art"], "werte": w, "eff": eff, "summe": summe,
                    "avg_auto": auto, "avg_manuell": manuell, "avg": auto if manuell is None else manuell})
    diff = saldo = None
    if t["typ"].startswith("durchschnitt"):
        gesamt = round(sum(z["avg"] for z in out), 2)
        ergebnis = [gesamt] * 12
    elif t["typ"] == "bilanz":
        def mon(art):
            return [round(sum(z["eff"][m] for z in out if z["art"] == art), 2) for m in range(12)]
        kosten, gut, ein = mon("kosten"), mon("gutschrift"), mon("einzahlung")
        ergebnis = ein
        diff = [round(gut[m] + ein[m] - kosten[m], 2) for m in range(12)]
        saldo, lauf = [], 0.0
        for d in diff:
            lauf = round(lauf + d, 2)
            saldo.append(lauf)
    else:
        ergebnis = [round(sum(z["eff"][m] for z in out if im_plan(z)), 2) for m in range(12)]
    return {"tabelle": t, "zeilen": out, "ergebnis": ergebnis, "diff": diff, "saldo": saldo,
            "summen": [round(sum(z["eff"][m] for z in out), 2) for m in range(12)]}


def _erkennung(con, zeilen, jahr, heute):
    """Gezahlte Posten in den Bankumsätzen finden: gleicher Betrag, im Monat (-3 / +10 Tage), nicht doppelt belegt.
    Umbuchungen zwischen eigenen Konten (Kategorie 'umbuchung') zählen nie als Zahlung."""
    start = con.execute("SELECT MIN(b.datum) FROM buchungen b JOIN konten k ON k.id=b.konto_id "
                        "WHERE k.typ NOT IN ('bargeld','karte')").fetchone()[0]
    if not start:
        return {}
    start = dt.date.fromisoformat(start)
    bu = [dict(r) for r in con.execute(
        """SELECT b.id, b.datum, b.betrag, b.gegenpartei FROM buchungen b JOIN konten k ON k.id=b.konto_id
           WHERE b.betrag < 0 AND b.gegenkonto_id IS NULL AND k.typ NOT IN ('bargeld','karte')
           AND COALESCE(b.kategorie_id, '') <> 'umbuchung'
           AND b.datum BETWEEN ? AND ?""", (f"{jahr - 1}-12-20", f"{jahr + 1}-01-15"))]
    benutzt, res = set(), {}
    for z in zeilen:
        for m in range(1, 13):
            w = z["werte"][m - 1]
            erster = dt.date(jahr, m, 1)
            letzter = erster.replace(day=calendar.monthrange(jahr, m)[1])
            if not w or erster > heute or erster < start:
                continue
            lo, hi = (erster - dt.timedelta(days=3)).isoformat(), (letzter + dt.timedelta(days=10)).isoformat()
            kand = [b for b in bu if b["id"] not in benutzt and lo <= b["datum"] <= hi and abs(-b["betrag"] - w) <= 0.02]
            if kand:
                mitte = erster.replace(day=15)
                b = min(kand, key=lambda x: abs((dt.date.fromisoformat(x["datum"]) - mitte).days))
                benutzt.add(b["id"])
                d = dt.date.fromisoformat(b["datum"])
                res[(z["id"], m)] = ("erledigt", f"Gebucht am {d.day:02d}.{d.month:02d}.{d.year}: {(b['gegenpartei'] or '')[:40]}")
            elif letzter + dt.timedelta(days=10) < heute:
                res[(z["id"], m)] = ("offen", "Fällig, aber noch keine passende Buchung gefunden")
    return res


def _plan(con, kategorie, jahr):
    r = {m: (b, q) for m, b, q in con.execute(
        "SELECT monat, betrag, quelle FROM plan WHERE jahr=? AND kategorie_id=?", (jahr, kategorie))}
    return r


def plan_schreiben(con, heute=None, nur_vorschau=False):
    """Ergebnisse der Tabellen in den Plan übernehmen (nur Monate nach dem aktuellen Monat)."""
    _schema(con)
    heute = heute or dt.date.today()
    grenze = (heute.year, heute.month)
    aenderungen = []
    for (tid,) in con.execute("SELECT id FROM fach_tabellen ORDER BY sortierung").fetchall():
        for jahr in _jahre(con):
            b = berechnen(con, tid, jahr)
            kat = b["tabelle"]["kategorie_id"]
            plan = _plan(con, kat, jahr)
            for m in range(1, 13):
                if (jahr, m) <= grenze:
                    continue
                neu = round(b["ergebnis"][m - 1], 2)
                alt, quelle = plan.get(m, (None, None))
                if quelle == "manuell" or (alt is not None and abs(alt - neu) < 0.005):
                    continue
                aenderungen.append({"tabelle": tid, "jahr": jahr, "monat": m, "alt": alt, "neu": neu})
                if nur_vorschau:
                    continue
                con.execute(
                    """INSERT INTO plan (jahr, monat, kategorie_id, betrag, quelle, geaendert_am) VALUES (?,?,?,?, 'fach', ?)
                       ON CONFLICT(jahr, monat, kategorie_id) DO UPDATE SET betrag=excluded.betrag, quelle='fach',
                       geaendert_am=excluded.geaendert_am""", (jahr, m, kat, neu, _jetzt()))
                con.execute("INSERT INTO protokoll (zeit, aktion, tabelle, schluessel, alt, neu) VALUES (?,?,?,?,?,?)",
                            (_jetzt(), "fach_plan", "plan", f"{jahr}-{m:02d}/{kat}", json.dumps(alt), json.dumps(neu)))
    if not nur_vorschau:
        con.commit()
    return {"geaendert": len(aenderungen), "details": aenderungen}


# --------------------------------------------------------------------------- Bearbeiten
def _zeile(con, zeile_id):
    z = con.execute("SELECT * FROM fach_zeilen WHERE id=?", (int(zeile_id),)).fetchone()
    if not z:
        raise FachFehler(f"Position {zeile_id} existiert nicht")
    return z


def _zahl(betrag):
    if betrag is None or str(betrag).strip() == "":
        return None
    try:
        return round(float(str(betrag).replace(",", ".").replace("€", "").strip()), 2)
    except ValueError as err:
        raise FachFehler(f"Ungültiger Betrag: {betrag!r}") from err


def wert_setzen(con, zeile, jahr, monat, betrag):
    z = _zeile(con, zeile)
    monat, jahr = int(monat), int(jahr)
    if not 1 <= monat <= 12:
        raise FachFehler("Monat muss zwischen 1 und 12 liegen")
    b = _zahl(betrag)
    con.execute("INSERT OR REPLACE INTO fach_werte VALUES (?,?,?,?)", (z["id"], jahr, monat, b or 0.0))
    con.commit()
    return {"zeile": z["name"], "jahr": jahr, "monat": monat, "betrag": b or 0.0}


def avg_setzen(con, zeile, jahr, betrag):
    """Durchschnitt einer Position überschreiben; leer = wieder automatisch (Jahressumme / 12, aufgerundet)."""
    z = _zeile(con, zeile)
    b = _zahl(betrag)
    if b is None:
        con.execute("DELETE FROM fach_avg WHERE zeile_id=? AND jahr=?", (z["id"], int(jahr)))
    else:
        con.execute("INSERT OR REPLACE INTO fach_avg VALUES (?,?,?)", (z["id"], int(jahr), b))
    con.commit()
    return {"zeile": z["name"], "jahr": int(jahr), "avg": b}


FORTSCHREIBEN = ()   # Tabellen, deren Beträge im Folgejahr zunächst unverändert weitergelten


def _kopiere_zeile(con, zid, von, nach, modus):
    """Monatswerte einer Position von einem Jahr ins andere kopieren.
    monate  = alle 12 Monate 1:1
    letzter = Zahlungsmonate des Vorjahres bleiben, die regulären Beträge werden durch den letzten Betrag des
              Vorjahres ersetzt (kleine Einzelbeträge unter der Hälfte des letzten Betrags bleiben unverändert)."""
    w = {m: b for m, b in con.execute("SELECT monat, betrag FROM fach_werte WHERE zeile_id=? AND jahr=?", (zid, von))}
    letzter = next((w[m] for m in range(12, 0, -1) if w.get(m)), 0.0)
    for m in range(1, 13):
        b = w.get(m, 0.0) or 0.0
        if modus == "letzter" and b and letzter and b >= letzter / 2:
            b = letzter
        con.execute("INSERT OR REPLACE INTO fach_werte VALUES (?,?,?,?)", (zid, nach, m, round(b, 2)))
    return 1


def kopieren(con, tabelle=None, zeile=None, jahr=None, nach=None, modus="monate"):
    """Werte eines Jahres ins Folgejahr kopieren (eine Position oder alle im Zieljahr sichtbaren Positionen einer Tabelle)."""
    _schema(con)
    if modus not in ("monate", "letzter"):
        raise FachFehler("Modus muss „monate“ oder „letzter“ sein")
    jahre = _jahre(con)
    if jahr in (None, ""):
        if len(jahre) < 2:
            raise FachFehler("Kein Vorjahr zum Kopieren vorhanden")
        jahr = jahre[-2]
    jahr = int(jahr)
    nach = int(nach) if nach not in (None, "") else jahr + 1
    if nach == jahr:
        raise FachFehler("Quell- und Zieljahr sind gleich")
    if zeile not in (None, ""):
        ids = [_zeile(con, zeile)["id"]]
    else:
        tid = _tabelle_id(con, tabelle)
        ids = [r[0] for r in con.execute(f"SELECT id FROM fach_zeilen WHERE tabelle_id=? AND {SICHTBAR}", (tid, nach))]
    n = sum(_kopiere_zeile(con, zid, jahr, nach, modus) for zid in ids)
    con.commit()
    return {"positionen": n, "von": jahr, "nach": nach, "modus": modus}


def fortschreiben(con, heute=None):
    """Ab November: Tabellen mit Fortschreibungs-Regel bekommen das Folgejahr aus dem letzten Vorjahreswert,
    sofern dafür noch nichts eingetragen ist (die Aktualisierung folgt Ende Januar / Anfang Februar)."""
    _schema(con)
    heute = heute or dt.date.today()
    if heute.month < 11:
        return {"positionen": 0}
    n = 0
    for tid in FORTSCHREIBEN:
        for (zid,) in con.execute(f"SELECT id FROM fach_zeilen WHERE tabelle_id=? AND {SICHTBAR}",
                                  (tid, heute.year + 1)).fetchall():
            hat = con.execute("SELECT 1 FROM fach_werte WHERE zeile_id=? AND jahr=?", (zid, heute.year + 1)).fetchone()
            quelle = con.execute("SELECT 1 FROM fach_werte WHERE zeile_id=? AND jahr=?", (zid, heute.year)).fetchone()
            if not hat and quelle:
                n += _kopiere_zeile(con, zid, heute.year, heute.year + 1, "letzter")
    con.commit()
    return {"positionen": n}


def _tabelle_id(con, tabelle):
    r = con.execute("SELECT id FROM fach_tabellen WHERE id=? OR titel=?", (tabelle, tabelle)).fetchone()
    if not r:
        raise FachFehler(f"Unbekannte Tabelle: {tabelle}")
    return r[0]


def zeile_neu(con, tabelle, name):
    _schema(con)
    tid = _tabelle_id(con, tabelle)
    name = (name or "").strip()
    if len(name) < 2:
        raise FachFehler("Bitte einen Namen für die neue Position eintragen")
    alt = con.execute("SELECT id, aktiv, bis_jahr FROM fach_zeilen WHERE tabelle_id=? AND lower(name)=lower(?)",
                      (tid, name)).fetchone()
    if alt and alt["aktiv"] and alt["bis_jahr"] is None:
        raise FachFehler(f"„{name}“ gibt es in dieser Tabelle schon")
    if alt:
        con.execute("UPDATE fach_zeilen SET aktiv=1, bis_jahr=NULL WHERE id=?", (alt["id"],))
    else:
        sort = con.execute("SELECT COALESCE(MAX(sortierung),0)+10 FROM fach_zeilen WHERE tabelle_id=?", (tid,)).fetchone()[0]
        con.execute("INSERT INTO fach_zeilen (tabelle_id, name, art, sortierung) VALUES (?,?, 'wert', ?)", (tid, name, sort))
    con.commit()
    return {"tabelle": tid, "name": name}


def zeile_entfernen(con, tabelle, name, jahr=None):
    """Position ausblenden.  Mit Jahr: ab diesem Jahr (frühere Jahre behalten sie); ohne Jahr: in allen Jahren.
    Werte bleiben erhalten; Monate bis heute bleiben im Plan unverändert."""
    _schema(con)
    tid = _tabelle_id(con, tabelle)
    jahr = int(jahr) if jahr not in (None, "") else None
    sichtbar = SICHTBAR if jahr is not None else "aktiv=1 AND ? IS NULL"
    z = con.execute(f"SELECT id FROM fach_zeilen WHERE tabelle_id=? AND lower(name)=lower(?) AND {sichtbar}",
                    (tid, (name or "").strip(), jahr)).fetchone()
    if not z:
        raise FachFehler(f"Position „{name}“ nicht gefunden" + (f" (für {jahr})" if jahr else ""))
    if jahr is None:
        con.execute("UPDATE fach_zeilen SET aktiv=0 WHERE id=?", (z["id"],))
    else:
        con.execute("UPDATE fach_zeilen SET bis_jahr=? WHERE id=?", (jahr - 1, z["id"]))
    con.commit()
    return {"tabelle": tid, "name": name, "ab_jahr": jahr}


def positionen(con, tabelle, jahr=None):
    """Namen der Positionen einer Tabelle, die im Jahr sichtbar sind (für die Auswahlliste)."""
    _schema(con)
    try:
        tid = _tabelle_id(con, tabelle)
    except FachFehler:
        return {"positionen": [], "jahre": _jahre(con)}
    jahr = int(jahr) if jahr not in (None, "") else None
    if jahr is None:
        rows = con.execute("SELECT name FROM fach_zeilen WHERE tabelle_id=? AND aktiv=1 ORDER BY sortierung, id", (tid,))
    else:
        rows = con.execute(f"SELECT name FROM fach_zeilen WHERE tabelle_id=? AND {SICHTBAR} ORDER BY sortierung, id",
                           (tid, jahr))
    return {"positionen": [r[0] for r in rows], "jahre": _jahre(con)}


# --------------------------------------------------------------------------- Anzeige
def _spalten_monate(art):
    return [{"k": f"m{m}", "t": MONATE[m - 1], "fmt": "eurk", "edit": art, "extra": {"monat": m}}
            for m in range(1, 13)]


def uebersicht(con, heute=None):
    _schema(con)
    heute = heute or dt.date.today()
    grenze = (heute.year, heute.month)
    seiten = []
    jahre = _jahre(con)
    for jahr in jahre:
        for (tid,) in con.execute("SELECT id FROM fach_tabellen ORDER BY sortierung").fetchall():
            b = berechnen(con, tid, jahr)
            t = b["tabelle"]
            avg_typ = t["typ"].startswith("durchschnitt")
            bilanz = t["typ"] == "bilanz"
            ohne_bank = con.execute("SELECT gruppe FROM kategorien WHERE id=?", (t["kategorie_id"],)).fetchone()
            ohne_bank = bool(ohne_bank) and ohne_bank[0] == "gk_umlage"   # Zahlung läuft über das Gemeinschaftskonto
            status = _erkennung(con, b["zeilen"], jahr, heute) if avg_typ and not ohne_bank else {}
            spalten = [{"k": "name", "t": "Position"}] + _spalten_monate(True) + [
                {"k": "summe", "t": "Summe", "fmt": "eur", "w": "7%"}]
            spalten[0]["w"] = "name"
            if avg_typ:
                spalten.append({"k": "avg", "t": "Ø p.M.", "fmt": "eur", "edit": True,
                                "dienst": "pyscript.finanzen_fach_avg", "w": "7%"})
            zeilen = []
            for z in b["zeilen"]:
                row = {"name": z["name"] + (" ·" if z["art"] == "faktor" else ""),
                       "summe": None if z["art"] == "faktor" else z["summe"],
                       "_key": {"zeile": z["id"], "jahr": jahr}}
                for m in range(12):
                    row[f"m{m + 1}"] = z["werte"][m]
                row["_q"], row["_t"] = {}, {}
                if avg_typ:
                    row["avg"] = z["avg"]
                    if z["avg_manuell"] is not None:
                        row["_q"]["avg"] = "manuell"
                    for m in range(1, 13):
                        st = status.get((z["id"], m))
                        if st:
                            row["_q"][f"m{m}"], row["_t"][f"m{m}"] = st
                zeilen.append(row)
                if z["art"] == "faktor":
                    r2 = {"name": "   = Taschengeld (Faktor × Sonntage)" + ("" if im_plan(z) else ", bar – nicht im Plan"),
                          "summe": z["summe"], "_cls": "muted"}
                    for m in range(12):
                        r2[f"m{m + 1}"] = z["eff"][m]
                    zeilen.append(r2)
            plan = _plan(con, t["kategorie_id"], jahr)
            # Ergebniszeile: bei Summen-Tabellen das Ergebnis, das in den Plan geht (ohne bar gezahltes Taschengeld)
            zsum = b["summen"] if avg_typ or bilanz else b["ergebnis"]
            summe = {"name": "Summe" if avg_typ else "Ergebnis", "summe": round(sum(zsum), 2)}
            for m in range(12):
                summe[f"m{m + 1}"] = zsum[m]
            if avg_typ:
                summe["avg"] = b["ergebnis"][0]
            if bilanz:
                summe["name"] = "Gesamt Gutschriften + Einzahlung − Kosten"
                for m in range(12):
                    summe[f"m{m + 1}"] = b["diff"][m]
                summe["summe"] = round(sum(b["diff"]), 2)
                zeilen.append(dict(summe, name="Differenz (+ gedeckt / − Lücke)", _cls="summe", _c="diff"))
                sal = {"name": "Saldo kumuliert (Jahr)", "_cls": "zw", "_c": "diff", "summe": b["saldo"][11]}
                for m in range(12):
                    sal[f"m{m + 1}"] = b["saldo"][m]
                zeilen.append(sal)
            else:
                zeilen.append(dict(summe, _cls="summe"))
            if avg_typ:
                neu = {"name": "Ø neu (gilt ab Folgemonat)", "_cls": "zw"}
                for m in range(12):
                    neu[f"m{m + 1}"] = b["ergebnis"][m]
                zeilen.append(neu)
            pz = {"name": "Plan in E&A", "_cls": "summe", "_f": {}}
            for m in range(1, 13):
                pz[f"m{m}"] = plan.get(m, (None, None))[0]
                if (jahr, m) <= grenze:
                    pz["_f"][f"m{m}"] = True
            pz["summe"] = round(sum(plan.get(m, (0, None))[0] or 0 for m in range(1, 13)), 2)
            zeilen.append(pz)
            if bilanz:
                hinweis = ("Abschlag = Kosten; Guthaben und Einspeisung mindern sie. Die Einzahlung geht als Plan nach E&A. "
                           "Differenz: positiv = gedeckt, negativ = Lücke; der Saldo summiert die Differenzen seit Januar. ")
            elif avg_typ:
                hinweis = ("Positionen: Zahlungen je Monat. Ø = Jahressumme / 12" +
                           (", aufgerundet" if t["typ"] == "durchschnitt" else "") +
                           " (Ø-Feld überschreibbar, leer = automatisch). " + (
                               "Zahlung über das Gemeinschaftskonto: keine automatische Erkennung. " if ohne_bank else
                               "Grün = Zahlung in den Bankumsätzen erkannt, gelb = fällig, aber noch nicht gefunden. "))
            else:
                hinweis = "Beträge je Monat; Taschengeld = Faktor × Sonntage des Monats" + (
                    ". " if FAKTOR_IM_PLAN else
                    " (wird bar gezahlt und steckt im Bargeld-Budget, zählt daher nicht im Ergebnis und im Plan). ")
            hinweis += ("Änderungen wirken ab dem Folgemonat; die grauen Monate (bis heute) bleiben im Plan unverändert.")
            if tid in FORTSCHREIBEN:
                hinweis += " Regel: Der letzte Betrag des Vorjahres gilt im Folgejahr; Aktualisierung Ende Januar / Anfang Februar."
            aktionen = []
            if jahr + 1 in jahre:
                aktionen = [
                    {"label": f"Alle Werte {jahr} → {jahr + 1}", "dienst": "pyscript.finanzen_fach_kopieren",
                     "daten": {"tabelle": tid, "jahr": jahr, "nach": jahr + 1, "modus": "monate"},
                     "tip": f"Kopiert alle Monatswerte dieser Tabelle von {jahr} nach {jahr + 1} (überschreibt {jahr + 1})."},
                    {"label": f"Letzten Betrag {jahr} → {jahr + 1}", "dienst": "pyscript.finanzen_fach_kopieren",
                     "daten": {"tabelle": tid, "jahr": jahr, "nach": jahr + 1, "modus": "letzter"},
                     "tip": f"Zahlungsmonate wie {jahr}, reguläre Beträge = letzter Betrag aus {jahr}."}]
                spalten.append({"k": "kopie", "t": "", "w": "6%", "aktion": {"label": f"→{str(jahr + 1)[2:]}", "dienst": "pyscript.finanzen_fach_kopieren",
                                                                    "extra": {"nach": jahr + 1, "modus": "monate"}}})
                for zl in zeilen:
                    if zl.get("_key"):
                        zl["kopie"] = True
            seiten.append({"grp": str(jahr), "tab": t["titel"], "titel": f"{t['titel']} {jahr}", "hinweis": hinweis,
                           "spalten": spalten, "zeilen": zeilen, "dienst": "pyscript.finanzen_fach_wert", "tid": tid,
                           "aktionen": aktionen})
    return {"seiten": seiten, "tabellen": [r[0] for r in con.execute("SELECT titel FROM fach_tabellen ORDER BY sortierung")],
            "berechnet": _jetzt()}


# Dienste, mit denen der Nutzer Tabellenwerte ändert
AENDERT = ("wert_setzen", "avg_setzen", "auffuellen", "kopieren", "zeile_neu", "zeile_entfernen")


def _ergebnisse(con, heute):
    """Tabellenergebnis je (Kategorie, Jahr, Monat) für alle Monate nach dem aktuellen."""
    _schema(con)
    out = {}
    for (tid,) in con.execute("SELECT id FROM fach_tabellen ORDER BY sortierung").fetchall():
        for jahr in range(heute.year, heute.year + 4):
            b = berechnen(con, tid, jahr)
            for m in range(1, 13):
                if (jahr, m) > (heute.year, heute.month):
                    out[(b["tabelle"]["kategorie_id"], jahr, m)] = round(b["ergebnis"][m - 1], 2)
    return out


def mit_vorrang(con, name, *args, heute=None, **kwargs):
    """Die letzte Änderung gilt: Monate, deren Ergebnis sich durch diese Änderung ändert, verlieren die
    Handmarkierung aus E&A, damit plan_schreiben den Tabellenwert übernimmt."""
    heute = heute or dt.date.today()
    vorher = _ergebnisse(con, heute)
    r = globals()[name](con, *args, **kwargs)
    for (kat, jahr, m), wert in _ergebnisse(con, heute).items():
        if abs(wert - vorher.get((kat, jahr, m), 0.0)) >= 0.005:
            con.execute("UPDATE plan SET quelle='fach' WHERE jahr=? AND monat=? AND kategorie_id=? AND quelle='manuell'",
                        (jahr, m, kat))
    con.commit()
    return r


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        if name in AENDERT:
            return mit_vorrang(con, name, *args, **kwargs)
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
