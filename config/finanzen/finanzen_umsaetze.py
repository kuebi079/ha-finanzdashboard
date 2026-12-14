"""Finanzen: Umsatzliste nach Kategorien (tatsächliche, geplante und vorgemerkte Umsätze) mit Kategorie-Änderung.

Ablage in HA: /config/finanzen/finanzen_umsaetze.py
Seiten: "Alle" und "Ohne Kategorie", danach je Kategorie eine Seite (Reiter-Gruppe = Budget-Gruppe).
Zeilen: Bank- und manuelle Buchungen der letzten TAGE Tage plus alles Geplante der nächsten HORIZONT_TAGE Tage:
  - Einträge aus "geplant": wiederkehrende bei jedem Termin (nicht nur beim nächsten), Art "Geplant (monatlich)" usw.
  - erkannte Serien ("Geplant (Serie)", "Geplant (erwartet)") und Überweisungen zwischen den eigenen Konten
    ("Geplant (Gegenbuchung)") aus der Tagesvorschau, genau wie in den Konto-Dialogen.
Sobald der echte Bankumsatz da ist, verschwindet der geplante Eintrag (Abgleich in der Tagesvorschau / bei "geplant").
Die Auswahlliste der Kategorien steht nur auf der ersten Seite (die Karte nutzt sie für alle Seiten).
Bei Überweisungen zwischen eigenen Konten steht das Gegenkonto statt des eigenen Namens (finanzen_pruefen.anzeige_name).
"""
import datetime as dt
import importlib.util
import os
import re
import sqlite3

TAGE = 150
HORIZONT_TAGE = 335          # bis Ende September 2027
LIMIT_ALLE = 2500
LIMIT_KATEGORIE = 600
GRUPPEN = {
    "einnahme": "Einnahmen", "fixkosten": "Fixkosten", "gk_umlage": "Umlagen GK/Haus",
    "rueckstellung": "Rückstellungen", "sparen": "Sparen", "kredit": "Kredite",
    "erstattung": "Erstattungen", "variabel": "Variabel", "umbuchung": "Umbuchungen",
}
WIEDERHOLUNG_TEXT = {0: "", 1: "monatlich", 3: "alle 3 Monate", 6: "halbjährlich", 12: "jährlich"}
# Arten aus der Tagesvorschau, die hier als geplant erscheinen (geplante Einträge kommen aus der Tabelle "geplant")
VORSCHAU_ARTEN = {"serie": "Geplant (Serie)", "erwartet": "Geplant (erwartet)", "gegenbuchung": "Geplant (Gegenbuchung)"}


class UmsatzFehler(ValueError):
    pass


def _lade(datei, name):
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), datei)
    spec = importlib.util.spec_from_file_location(name, pfad)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _de(d):
    return f"{d.day:02d}.{d.month:02d}.{d.year}"


def _zweck(text):
    t = text or ""
    m = re.search(r"remittanceinformation:(.*)$", t, re.S)
    if m:
        t = m.group(1)
    return re.sub(r"\s+", " ", t).strip()[:70]


def _zweizeilig(gegenpartei, zweck=""):
    """Zeile 1 = Gegenpartei, Zeile 2 = Text (getrennt durch einen Zeilenumbruch; die Karte zeigt zwei Zeilen)."""
    g = re.sub(r"\s+", " ", gegenpartei or "").strip()
    z = re.sub(r"\s+", " ", zweck or "").strip()
    if not g:
        return z
    return f"{g}\n{z}" if z else g


def _sortname(name):
    """Sortierschlüssel: ohne Groß-/Kleinschreibung, Umlaute wie ihr Grundbuchstabe."""
    return (name or "").lower().translate(str.maketrans({"ä": "a", "ö": "o", "ü": "u", "ß": "ss"}))


def _geplante_zeilen(con, heute):
    """Einträge aus "geplant", wiederkehrende bei jedem Termin bis heute + HORIZONT_TAGE."""
    ende = heute + dt.timedelta(days=HORIZONT_TAGE)
    namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM konten")}
    rohzeilen = []
    try:
        gp = _lade("finanzen_geplant.py", "finanzen_geplant_umsaetze")
        gp._tabelle(con)
        konten = [r[0] for r in con.execute("SELECT DISTINCT konto_id FROM geplant")]
    except sqlite3.Error:
        return rohzeilen
    try:
        gt = _lade("finanzen_geplant_teile.py", "finanzen_geplant_teile_umsaetze")
        geteilt = gt.alle(con)
    except Exception:
        gt, geteilt = None, {}
    for kid in konten:
        for d, g, vorgemerkt in gp.posten(con, kid, heute, ende):
            if vorgemerkt:
                d = dt.date.fromisoformat(g["datum"][:10])   # vorgemerkt: mit dem eigenen Datum zeigen
            w = WIEDERHOLUNG_TEXT.get(g["wiederholung"], "")
            art = "Vorgemerkt" if vorgemerkt else "Geplant"
            zeile = {
                "datum": _de(d), "konto": namen.get(kid, kid), "text": _zweizeilig(g["text"]),
                "art": f"{art} ({w})" if w else art, "betrag": g["betrag"], "kat": g["kategorie_id"] or "",
                "_key": {"art": "geplant", "id": g["id"]}, "_c": "diff"}
            if gt and not g["wiederholung"]:     # Aufteilen auch bei Vormerkungen (finanzen_geplant_teile)
                try:
                    zeile["aufteilbar"] = bool(gt.aufteilbar(con, g))
                    if geteilt.get(g["id"]):
                        zeile["teile"] = geteilt[g["id"]]      # (Text bleibt unverändert: Löschen/Datum prüfen ihn)
                except Exception:
                    pass
            rohzeilen.append((d.isoformat(), 0, g["id"], zeile))
    return rohzeilen


def _vorschau_zeilen(con, heute):
    """Serien, erwartete Zahlungen und Gegenbuchungen der Tagesvorschau (mit eigenem, längerem Horizont)."""
    rohzeilen = []
    try:
        tag = _lade("finanzen_tag.py", "finanzen_tag_umsaetze")
        tag.TAGE_VOR = HORIZONT_TAGE        # nur diese frisch geladene Kopie; die Tagesansicht bleibt bei 120 Tagen
        v = tag.vorschau(con, heute)
        kat_ids = {r["name"]: r["id"] for r in con.execute("SELECT id, name FROM kategorien")}
    except Exception:
        return rohzeilen                    # ohne Vorschau gibt es eben nur die geplanten Einträge
    ab = heute.isoformat()
    for kid, k in v["konten"].items():
        for t in k["tage"]:
            if t["d"] < ab:
                continue
            for p in t["p"]:
                art = VORSCHAU_ARTEN.get(p["a"])
                if not art:
                    continue
                d = dt.date.fromisoformat(t["d"])
                rohzeilen.append((t["d"], 0, p.get("i") or 0, {
                    "datum": _de(d), "konto": k["name"], "text": _zweizeilig(p["t"]), "art": art, "betrag": p["b"],
                    "kat": kat_ids.get(p.get("k") or "", ""),
                    "_key": {"art": "vorschau", "id": p.get("i") or 0}, "_c": "diff"}))
    return rohzeilen


def _eur(x):
    return f"{x:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _teile(con):
    """Aufgeteilte Umsätze (finanzen_aufteilen): {Bankumsatz-ID: [Teile]}; leer, solange es die Spalten nicht gibt."""
    if not any(r[1] == "teil_von" for r in con.execute("PRAGMA table_info(buchungen)")):
        return {}, False
    namen = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM kategorien")}
    teile = {}
    for r in con.execute("""SELECT teil_von, betrag, kategorie_id, teil_art FROM buchungen
                            WHERE teil_art IN ('teil','rest')
                            ORDER BY teil_von, CASE teil_art WHEN 'teil' THEN 0 ELSE 1 END, id"""):
        teile.setdefault(r["teil_von"], []).append({"betrag": round(abs(r["betrag"]), 2), "kat": r["kategorie_id"] or "",
                                                     "name": namen.get(r["kategorie_id"], r["kategorie_id"] or ""),
                                                     "rest": r["teil_art"] == "rest"})
    return teile, True


def _alle_zeilen(con, heute):
    ab = (heute - dt.timedelta(days=TAGE)).isoformat()
    pr = _lade("finanzen_pruefen.py", "finanzen_pruefen_anzeige")
    namen = pr.konten_namen(con)
    ende = "b.gegen_ende" if pr.hat_gegenkonto(con) else "NULL"
    teile, mit_teilen = _teile(con)
    teil_von = "b.teil_von" if mit_teilen else "NULL"
    anz = "b.anzeige_id" if any(c[1] == "anzeige_id" for c in con.execute("PRAGMA table_info(buchungen)")) else "NULL"
    gruppen = {r["id"]: r["gruppe"] for r in con.execute("SELECT id, gruppe FROM kategorien")}
    rohzeilen = []
    for r in con.execute(
            f"""SELECT b.id, b.datum, k.name AS konto, b.betrag, b.gegenpartei, b.verwendungszweck,
                      b.kategorie_id, {anz} AS anzeige, b.quelle, {ende} AS ende, {teil_von} AS teil_von
               FROM buchungen b JOIN konten k ON k.id=b.konto_id
               WHERE b.datum>=? ORDER BY b.datum DESC, b.id DESC""", (ab,)):
        if r["teil_von"] is not None:
            continue                        # Hilfszeile einer Aufteilung: steht beim Bankumsatz
        gegen = pr.anzeige_name(r["gegenpartei"], r["ende"], namen).strip()
        zweck = _zweck(r["verwendungszweck"])
        if zweck and zweck.lower() in gegen.lower():
            zweck = ""                      # Text steckt schon im Namen: nicht doppelt zeigen
        t = teile.get(r["id"])
        if t:
            zweck = "aufgeteilt: " + " · ".join(f"{_eur(x['betrag'])} {x['name']}" for x in t)
        text = _zweizeilig(gegen, zweck)
        zeile = {
            "datum": _de(dt.date.fromisoformat(r["datum"])), "konto": r["konto"], "text": text,
            "art": "Bank" if r["quelle"] == "bank" else "Manuell", "betrag": r["betrag"],
            "kat": r["anzeige"] or r["kategorie_id"] or "", "haupt": r["kategorie_id"] or "",
            "_key": {"art": "buchung", "id": r["id"]}, "_c": "diff"}
        if mit_teilen and r["quelle"] == "bank":
            zeile["aufteilbar"] = bool(r["kategorie_id"]) and gruppen.get(r["kategorie_id"]) != "umbuchung"
            if t:
                zeile["teile"] = t
        rohzeilen.append((r["datum"], 1, r["id"], zeile))
    rohzeilen.extend(_geplante_zeilen(con, heute))
    rohzeilen.extend(_vorschau_zeilen(con, heute))
    rohzeilen.sort(key=lambda t: (t[0], t[1], t[2]), reverse=True)
    return [t[3] for t in rohzeilen]


def uebersicht(con, heute=None):
    heute = heute or dt.date.today()
    kategorien = con.execute(
        "SELECT id, name, gruppe FROM kategorien WHERE aktiv=1 ORDER BY gruppe, sortierung").fetchall()
    # g = Gruppe: App und Dashboard blenden damit Umbuchungs-Kategorien beim Aufteilen aus
    # w=1: steht unter „Weitere“ (kategorien.auswahl=0), die Karte zeigt sie erst nach „Weitere anzeigen …“
    weitere = {r[0] for r in con.execute("SELECT id FROM kategorien WHERE auswahl=0")} \
        if any(c[1] == "auswahl" for c in con.execute("PRAGMA table_info(kategorien)")) else set()
    opt = sorted(({"v": k["id"], "t": k["name"], "g": k["gruppe"], **({"w": 1} if k["id"] in weitere else {})}
                  for k in kategorien), key=lambda o: _sortname(o["t"]))
    zeilen = _alle_zeilen(con, heute)
    spalten = [
        {"k": "datum", "t": "Datum", "w": "name", "fmt": "text"},
        {"k": "betrag", "t": "Betrag", "w": "9%", "fmt": "eur"},
        {"k": "text", "t": "Gegenpartei / Text", "w": "30%", "fmt": "text", "txt": True, "zwei": True},
        {"k": "kat", "t": "Kategorie", "w": "21%", "select": True, "dienst": "pyscript.finanzen_umsatz_kategorie"},
        {"k": "konto", "t": "Konto", "w": "10%", "fmt": "text", "txt": True},
        {"k": "art", "t": "Art", "w": "10%", "fmt": "text", "txt": True}]
    hinweis = (f"Bank- und manuelle Umsätze der letzten {TAGE} Tage; dazu Geplantes für die nächsten {HORIZONT_TAGE} Tage "
               "(wiederkehrende Einträge bei jedem Termin, erkannte Serien, Überweisungen zwischen den eigenen Konten). "
               "Geplantes verschwindet, sobald der echte Umsatz da ist. Kategorie in der Auswahl ändern: gilt sofort "
               "(nicht bei Serien und Gegenbuchungen). Das Suchfeld filtert nach Name, Text, Konto und Art.")

    def seite(grp, tab, titel, rows, limit):
        s = {"grp": grp, "tab": f"{tab} ({len(rows)})", "titel": f"{titel}: {len(rows)} Umsätze"
             + (f" (die neuesten {limit})" if len(rows) > limit else ""),
             "hinweis": hinweis, "spalten": spalten, "zeilen": rows[:limit],
             "dienst": "pyscript.finanzen_umsatz_kategorie"}
        return s

    seiten = [seite("Alle", "Alle", "Alle Umsätze", zeilen, LIMIT_ALLE),
              seite("Alle", "Ohne Kategorie", "Ohne Kategorie", [z for z in zeilen if not z["kat"]], LIMIT_ALLE)]
    for k in kategorien:
        # aufgeteilte Umsätze stehen auch auf den Seiten ihrer Teile, dort nur mit dem Anteil dieser Kategorie
        rows = []
        for z in zeilen:
            anteil = [t["betrag"] for t in z.get("teile") or [] if t["kat"] == k["id"]]
            if anteil:
                summe = round(sum(anteil), 2)
                rows.append(dict(z, betrag=-summe if z["betrag"] < 0 else summe))
            elif z["kat"] == k["id"] or z.get("haupt") == k["id"]:   # Hauptkategorie zeigt auch ihre sichtbaren Unterkategorien
                rows.append(z)
        if rows:
            seiten.append(seite(GRUPPEN.get(k["gruppe"], k["gruppe"]), k["name"], k["name"], rows, LIMIT_KATEGORIE))
    seiten[0]["optionen"] = opt
    return {"seiten": seiten, "anzahl": len(zeilen),
            "berechnet": dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")}


def kategorie_setzen(con, art, id, kategorie):
    if art == "vorschau":
        raise UmsatzFehler("Serien, erwartete Zahlungen und Gegenbuchungen lassen sich hier nicht umkategorisieren "
                           "(die Kategorie kommt vom letzten Bankumsatz der Serie)")
    id = int(float(id))
    kategorie = (kategorie or "").strip()
    if kategorie and not con.execute("SELECT 1 FROM kategorien WHERE id=?", (kategorie,)).fetchone():
        raise UmsatzFehler(f"Kategorie {kategorie} existiert nicht")
    if art == "geplant":
        if not con.execute("SELECT 1 FROM geplant WHERE id=?", (id,)).fetchone():
            raise UmsatzFehler(f"Geplanter Eintrag {id} existiert nicht")
        try:    # sichtbare Kategorie -> Hauptkategorie (Plan und Abgleich rechnen mit der Hauptkategorie)
            kategorie = _lade("finanzen_kat_neu.py", "finanzen_kat_neu_umsaetze").haupt_von(con, kategorie)[0] or ""
        except Exception:
            pass
        con.execute("UPDATE geplant SET kategorie_id=? WHERE id=?", (kategorie or None, id))
        con.commit()
        return {"art": art, "id": id, "kategorie": kategorie}
    if art != "buchung":
        raise UmsatzFehler(f"Unbekannte Art: {art}")
    r = _lade("finanzen_pruefen.py", "finanzen_pruefen_umsaetze").zuordnen(con, id, kategorie, False)
    return {"art": art, "id": id, "kategorie": kategorie, "n": r["n"]}


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
