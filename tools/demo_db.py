"""Erzeugt eine Demo-Datenbank mit erfundenen Konten, Kategorien, Plan und Umsätzen.

Aufruf:  python3 tools/demo_db.py [ziel.db] [--leer]      (Standard: ./demo/finanzen.db)
         --leer = nur Konten, Kategorien und Plan (ohne Umsätze, ohne Beispielkredit) als Startpunkt für die eigene Einrichtung;
         dazu KONTEN und KATEGORIEN weiter unten an die eigene Situation anpassen.
Zum Ausprobieren: Datei nach /config/finanzen/finanzen.db kopieren (HA-Neustart bzw. pyscript.reload).
Alle Namen, Beträge und Umsätze sind frei erfunden.
"""
import datetime as dt
import importlib.util
import os
import random
import sqlite3
import sys

HIER = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(HIER, "..", "config", "finanzen")


def lade(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(CFG, name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


KONTEN = [  # id, Name, Typ, Bank, sync, Startsaldo, Sortierung
    ("giro", "Girokonto", "giro", "Musterbank", 1, 2400.00, 10),
    ("gemeinschaft", "Gemeinschaftskonto", "gemeinschaft", "Musterbank", 1, 1500.00, 20),
    ("tagesgeld", "Tagesgeld", "tagesgeld", "Musterbank", 0, 8000.00, 30),
    ("ratenkredit", "Ratenkredit", "kredit", "Musterbank", 0, None, 90),
]
KATEGORIEN = [  # id, Name, Gruppe, Sortierung, Plan je Monat
    ("gehalt", "Gehalt", "einnahme", 10, 3200),
    ("miete_gk", "Miete (GK)", "gk_umlage", 20, 1000),
    ("strom", "Strom (GK)", "gk_umlage", 30, 60),
    ("versicherungen", "Versicherungen", "fixkosten", 40, 85),
    ("digitalabos", "Digitalabos", "fixkosten", 50, 30),
    ("handy", "Handy + Internet", "fixkosten", 60, 55),
    ("ratenkredit_tilgung", "Ratenkredit Tilgung", "kredit", 70, 300),
    ("rueckstellungen", "Rückstellungen sonstige Ausgaben", "rueckstellung", 80, 150),
    ("sparen_anlegen", "Sparen + Anlegen", "sparen", 90, 200),
    ("lebensmittel", "Lebensmittel", "variabel", 100, 450),
    ("freizeit", "Freizeit", "variabel", 110, 120),
    ("restaurants", "Restaurants, Lieferdienste", "variabel", 120, 80),
    ("drogerie", "Drogerie", "variabel", 130, 40),
]
UMSAETZE = [  # Tag im Monat, Konto, Betrag, Gegenpartei, Zweck, Kategorie
    (1, "giro", 3200.00, "Arbeitgeber GmbH", "Gehalt", "gehalt"),
    (2, "giro", -1000.00, "Erika Mustermann", "Miete", "miete_gk"),
    (3, "giro", -60.00, "Stadtwerke Beispielstadt", "Abschlag Strom", "strom"),
    (4, "giro", -85.00, "Versicherung AG", "Beitrag", "versicherungen"),
    (5, "giro", -12.99, "Streaming Dienst", "Abo", "digitalabos"),
    (6, "giro", -55.00, "Telefon AG", "Rechnung", "handy"),
    (7, "giro", -300.00, "Musterbank", "Rate Kredit", "ratenkredit_tilgung"),
    (8, "giro", -150.00, "Max Mustermann", "Rückstellung", "rueckstellungen"),
    (9, "giro", -200.00, "Max Mustermann", "Sparrate", "sparen_anlegen"),
]
VARIABEL = [("lebensmittel", ["EDEKA Beispielstadt", "REWE Markt", "ALDI SUED"], 15, 70),
            ("drogerie", ["Drogerie Muster"], 5, 25),
            ("restaurants", ["Pizzeria Roma", "Lieferdienst Schnell"], 12, 35),
            ("freizeit", ["Kino Beispielstadt", "Buchhandlung"], 8, 30)]


def bauen(ziel, heute=None, seed=42, mit_umsaetzen=True):
    heute = heute or dt.date.today()
    if os.path.exists(ziel):
        os.remove(ziel)
    os.makedirs(os.path.dirname(os.path.abspath(ziel)), exist_ok=True)
    con = sqlite3.connect(ziel)
    con.row_factory = sqlite3.Row
    con.executescript(open(os.path.join(CFG, "schema.sql"), encoding="utf8").read())
    jetzt = dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")
    for kid, name, typ, bank, sync, saldo, sort in KONTEN:
        con.execute("INSERT INTO konten (id,name,typ,bank,sync,startsaldo,startdatum,sortierung) VALUES (?,?,?,?,?,?,?,?)",
                    (kid, name, typ, bank, sync, saldo, f"{heute.year}-01-01" if saldo is not None else None, sort))
    for kid, name, gruppe, sort, _ in KATEGORIEN:
        con.execute("INSERT INTO kategorien (id,name,gruppe,sortierung) VALUES (?,?,?,?)", (kid, name, gruppe, sort))
    for jahr in (heute.year, heute.year + 1):
        for m in range(1, 13):
            for kid, _, _, _, betrag in KATEGORIEN:
                con.execute("INSERT INTO plan (jahr,monat,kategorie_id,betrag,quelle) VALUES (?,?,?,?, 'manuell')",
                            (jahr, m, kid, betrag))
    zufall = random.Random(seed)
    n = 0
    start = (heute.replace(day=1) - dt.timedelta(days=95)).replace(day=1)
    d = start
    while d <= heute:
        monat_ende = (d.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        for tag, konto, betrag, partei, zweck, kat in (UMSAETZE if mit_umsaetzen else []):
            datum = d.replace(day=tag)
            if datum <= heute:
                con.execute("""INSERT INTO buchungen (datum,konto_id,betrag,gegenpartei,verwendungszweck,kategorie_id,
                               kategorie_quelle,quelle,bank_tx_id,erstellt_am) VALUES (?,?,?,?,?,?, 'regel','bank',?,?)""",
                            (datum.isoformat(), konto, betrag, partei, zweck, kat, f"demo{n}", jetzt))
                n += 1
        for kat, parteien, anzahl, maxbetrag in (VARIABEL if mit_umsaetzen else []):
            for _ in range(anzahl):
                datum = d.replace(day=zufall.randint(1, 28))
                if datum <= heute:
                    b = -round(zufall.uniform(3, maxbetrag), 2)
                    # ein Teil bleibt absichtlich unkategorisiert (-> Reiter „Prüfen“)
                    offen = zufall.random() < 0.12
                    con.execute("""INSERT INTO buchungen (datum,konto_id,betrag,gegenpartei,verwendungszweck,kategorie_id,
                                   kategorie_quelle,quelle,bank_tx_id,erstellt_am) VALUES (?,?,?,?,?,?,?, 'bank',?,?)""",
                                (datum.isoformat(), "giro", b, zufall.choice(parteien), "Kartenzahlung",
                                 None if offen else kat, None if offen else "regel", f"demo{n}", jetzt))
                    n += 1
        d = monat_ende
    summe = {r[0]: r[1] for r in con.execute("SELECT konto_id, SUM(betrag) FROM buchungen GROUP BY konto_id")}
    for kid, _, _, _, _, saldo, _ in KONTEN:
        if saldo is not None:
            con.execute("INSERT OR REPLACE INTO salden VALUES (?,?,?, 'manuell')",
                        (kid, heute.isoformat(), round(saldo + summe.get(kid, 0), 2)))
    con.commit()
    # Module einrichten (legt die übrigen Tabellen an, ergänzt Kategorien/Regeln)
    lade("finanzen_migration").migrieren(con)
    v = lade("finanzen_virtuell")
    v.standard_regeln(con)
    lade("finanzen_kredit").einrichten(con)
    lade("finanzen_bank").einrichten(con)
    lade("finanzen_fach").einrichten(con, [os.path.join(CFG, "fach_seed.json")])
    if not mit_umsaetzen:      # leere Installation: Beispielkredit wieder entfernen
        con.execute("DELETE FROM kredit_ist")
        con.execute("DELETE FROM kredite")
    con.commit()
    con.close()
    return n


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    leer = "--leer" in sys.argv
    ziel = args[0] if args else os.path.join(HIER, "..", "demo", "finanzen.db")
    print(bauen(ziel, mit_umsaetzen=not leer), "Umsätze erzeugt ->", ziel)
