"""Finanzen: PayPal-Umsätze (Enable Banking), Zahlung in 30 Tagen / Ratenkauf, Folgebuchungen auf dem Girokonto.

Ablage: /config/finanzen/finanzen_paypal.py   (geladen von pyscript/finanzen_paypal.py)
Nutzt finanzen_bank.py (JWT, HTTP) mit eigener Sitzung. PayPal-Umsätze liegen in der Tabelle `paypal`,
NICHT in `buchungen` (sie sind kein echter Kontostand). Gewählte Zahlungsart erzeugt zukünftige
manuelle Buchungen auf dem Girokonto; sobald die echte Abbuchung kommt, räumt der Abgleich sie ab.
Automatik: Eine PayPal-Zahlung gilt als „bereits abgebucht“, wenn auf dem Girokonto eine PayPal-Lastschrift
mit gleichem Betrag innerhalb von 60 Tagen danach liegt. Die Sammel-Lastschriften selbst werden ignoriert.
"""
import calendar
import datetime as dt
import importlib.util
import json
import os
import re
import secrets
import sqlite3

GIRO = "giro"
MODI = {"offen": "Noch offen", "sofort": "Sofort bezahlt", "30tage": "In 30 Tagen fällig",
        "rate": "Ratenkauf", "ignoriert": "Ignorieren", "bezahlt": "Bereits abgebucht"}
MODUS_TEXT = {"Sofort bezahlt": "sofort", "In 30 Tagen": "30tage", "Ratenkauf": "rate", "Ignorieren": "ignoriert",
              "Noch offen": "offen", "Bereits abgebucht": "bezahlt"}
DEBUG_DATEI = "/config/finanzen/pp_debug.json"
FENSTER_TAGE = 60
BELASTUNG_NACH = 2   # Bankarbeitstage zwischen Auslösung der PayPal-Lastschrift und Belastung auf dem Girokonto


class PayPalFehler(ValueError):
    pass


def _bank():
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_bank.py")
    spec = importlib.util.spec_from_file_location("finanzen_bank_pp", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul


def belastungstag(termin):
    """Tag, an dem die am Termin ausgelöste PayPal-Lastschrift belastet wird: BELASTUNG_NACH Bankarbeitstage später,
    nie an Wochenende oder Bankfeiertag."""
    pfad = os.path.join(os.path.dirname(os.path.abspath(__file__)), "finanzen_bankkalender.py")
    spec = importlib.util.spec_from_file_location("finanzen_bankkalender_pp", pfad)
    modul = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modul)
    return modul.naechster_bankarbeitstag(modul.bankarbeitstage_plus(termin, BELASTUNG_NACH))


def _termin(datum, i):
    """Auslösetag der Lastschrift: 30 Tage nach der Zahlung, bei Raten je Monat weiter."""
    return _monat_plus(dt.date.fromisoformat(datum) + dt.timedelta(days=30), i)


def termine_anpassen(con, heute=None):
    """Schon angelegte Folgebuchungen auf den Belastungstag rücken (nur ab heute; mehrfach aufrufbar)."""
    _schema(con)
    heute = heute or dt.date.today()
    n = 0
    for z in con.execute("SELECT * FROM paypal WHERE modus IN ('30tage', 'rate') AND buchung_ids IS NOT NULL").fetchall():
        for i in [int(x) for x in z["buchung_ids"].split(",") if x]:
            b = con.execute("SELECT datum, verwendungszweck FROM buchungen WHERE id=? AND quelle='manuell'", (i,)).fetchone()
            if not b:
                continue
            rate = re.match(r"PayPal Rate (\d+)/", b["verwendungszweck"] or "")
            neu = belastungstag(_termin(z["datum"], int(rate.group(1)) - 1 if rate else 0))
            if neu >= heute and neu.isoformat() != b["datum"]:
                con.execute("UPDATE buchungen SET datum=? WHERE id=?", (neu.isoformat(), i))
                n += 1
    con.commit()
    return {"verschoben": n}


def _schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS paypal (
        id INTEGER PRIMARY KEY AUTOINCREMENT, tx_id TEXT UNIQUE, datum TEXT NOT NULL, betrag REAL NOT NULL,
        gegenpartei TEXT, zweck TEXT, modus TEXT NOT NULL DEFAULT 'offen', raten INTEGER NOT NULL DEFAULT 1,
        buchung_ids TEXT, erstellt_am TEXT)""")
    con.commit()


def _meta(con, k, standard=None):
    r = con.execute("SELECT wert FROM meta WHERE schluessel=?", (k,)).fetchone()
    return r[0] if r else standard


def _meta_setzen(con, k, v):
    con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, None if v is None else str(v)))


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _monat_plus(d, n):
    m = d.month - 1 + n
    j, mo = d.year + m // 12, m % 12 + 1
    return dt.date(j, mo, min(d.day, calendar.monthrange(j, mo)[1]))


def _ist_sammelbuchung(partei):
    p = (partei or "").lower()
    return p.startswith("paypal (europe)") or p.startswith("paypal europe")


# ------------------------------------------------------------------ Freigabe
def auth_starten(con):
    b = _bank()
    antwort = b.http("GET", "/aspsps", params={"country": "DE"})
    treffer = [a for a in antwort.get("aspsps", []) if "paypal" in (a.get("name") or "").lower()]
    if not treffer:
        raise PayPalFehler("PayPal steht bei Enable Banking für Deutschland nicht in der Bankliste")
    asp = treffer[0]
    sek = int(asp.get("maximum_consent_validity") or 90 * 86400)
    bis = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=sek - 3600)).replace(microsecond=0)
    state = secrets.token_urlsafe(16)
    a = b.http("POST", "/auth", {
        "access": {"valid_until": bis.isoformat().replace("+00:00", "Z")},
        "aspsp": {"name": asp["name"], "country": "DE"}, "state": state,
        "redirect_url": b.REDIRECT_URL, "psu_type": "personal", "language": "de"})
    if not a.get("url"):
        raise PayPalFehler("Enable Banking hat keinen Freigabe-Link geliefert")
    _meta_setzen(con, "pp_auth_state", state)
    _meta_setzen(con, "pp_aspsp", asp["name"])
    con.commit()
    return {"url": a["url"], "name": asp["name"]}


def _konten_uids(antwort):
    uids = []
    for a in antwort.get("accounts", []) or []:
        if isinstance(a, dict):
            u = a.get("uid") or a.get("identification_hash")
            if u:
                uids.append(u)
        elif isinstance(a, str):
            uids.append(a)
    return uids


def sitzung_einloesen(con, eingabe):
    _schema(con)
    b = _bank()
    code = b._code_aus_eingabe(eingabe, _meta(con, "pp_auth_state"))
    antwort = b.http("POST", "/sessions", {"code": code})
    sid = antwort.get("session_id")
    if sid:
        _meta_setzen(con, "pp_session_id", sid)
        con.commit()
    uids = _konten_uids(antwort)
    if sid and not uids:
        try:
            antwort2 = b.http("GET", f"/sessions/{sid}")
        except Exception as e:  # noqa
            antwort2 = {"fehler": repr(e)}
        uids = _konten_uids(antwort2)
        with open(DEBUG_DATEI, "w") as f:
            json.dump({"sessions_post": antwort, "sessions_get": antwort2}, f, indent=1, ensure_ascii=False)
    if not sid or not uids:
        raise PayPalFehler("Enable Banking hat keine PayPal-Sitzung oder kein Konto geliefert "
                           "(Antwort in /config/finanzen/pp_debug.json)")
    _meta_setzen(con, "pp_konten", ",".join(uids))
    _meta_setzen(con, "pp_gueltig_bis", (antwort.get("access") or {}).get("valid_until"))
    _meta_setzen(con, "pp_letzter_fehler", None)
    _meta_setzen(con, "pp_auth_state", None)
    con.commit()
    return {"konten": len(uids), "gueltig_bis": (antwort.get("access") or {}).get("valid_until")}


# ------------------------------------------------------------------ Abruf + Automatik
def automatisch(con):
    """Sammel-Lastschriften ignorieren; offene Zahlungen mit passender Giro-Lastschrift als abgebucht markieren."""
    _schema(con)
    ign = 0
    for z in con.execute("SELECT id, gegenpartei FROM paypal WHERE modus='offen'").fetchall():
        if _ist_sammelbuchung(z["gegenpartei"]):
            con.execute("UPDATE paypal SET modus='ignoriert' WHERE id=?", (z["id"],))
            ign += 1
    benutzt, markiert = set(), 0
    offen = con.execute("SELECT id, datum, betrag FROM paypal WHERE modus='offen' AND betrag<0 "
                        "ORDER BY datum").fetchall()
    for z in offen:
        bis = (dt.date.fromisoformat(z["datum"]) + dt.timedelta(days=FENSTER_TAGE)).isoformat()
        for g in con.execute(
                """SELECT id FROM buchungen WHERE konto_id=? AND quelle='bank' AND betrag=?
                   AND lower(gegenpartei) LIKE 'paypal%' AND datum>=? AND datum<=? ORDER BY datum""",
                (GIRO, z["betrag"], z["datum"], bis)).fetchall():
            if g["id"] not in benutzt:
                benutzt.add(g["id"])
                con.execute("UPDATE paypal SET modus='bezahlt' WHERE id=?", (z["id"],))
                markiert += 1
                break
    con.commit()
    return {"ignoriert": ign, "bezahlt": markiert, **termine_anpassen(con)}


def abrufen(con, heute=None):
    _schema(con)
    heute = heute or dt.date.today()
    uids = [u for u in (_meta(con, "pp_konten") or "").split(",") if u]
    if not uids:
        raise PayPalFehler("PayPal ist noch nicht verbunden")
    bis = _meta(con, "pp_gueltig_bis")
    if bis and bis[:10] < heute.isoformat():
        raise PayPalFehler(f"Die PayPal-Freigabe ist am {bis[:10]} abgelaufen – bitte neu freigeben")
    b = _bank()
    letzte = con.execute("SELECT MAX(datum) FROM paypal").fetchone()[0]
    ab = (dt.date.fromisoformat(letzte) - dt.timedelta(days=10)) if letzte else heute - dt.timedelta(days=90)
    neu = 0
    for uid in uids:
        for tx in b._transaktionen_laden(uid, ab.isoformat()):
            try:
                betrag = b._betrag_aus(tx)
            except (KeyError, TypeError, ValueError):
                continue
            datum = tx.get("booking_date") or tx.get("value_date") or tx.get("transaction_date")
            if not datum:
                continue
            zweck = " ".join(tx.get("remittance_information") or []) or None
            partei = b._gegenpartei(tx, betrag)
            ref = tx.get("entry_reference") or tx.get("transaction_id") or f"{datum}|{betrag}|{partei}|{zweck}"
            modus = "offen" if betrag < 0 and not _ist_sammelbuchung(partei) else "ignoriert"
            cur = con.execute(
                "INSERT OR IGNORE INTO paypal (tx_id, datum, betrag, gegenpartei, zweck, modus, erstellt_am) "
                "VALUES (?,?,?,?,?,?,?)", (f"{uid}:{ref}", datum, betrag, partei, zweck, modus, _jetzt()))
            neu += cur.rowcount
    _meta_setzen(con, "pp_letzter_abruf", _jetzt())
    _meta_setzen(con, "pp_letzter_fehler", None)
    con.commit()
    auto = automatisch(con)
    return {"neu": neu, **auto}


# ------------------------------------------------------------------ Zahlungsart
def _alte_buchungen_entfernen(con, zeile):
    ids = [int(x) for x in (zeile["buchung_ids"] or "").split(",") if x]
    for i in ids:
        con.execute("DELETE FROM buchungen WHERE id=? AND quelle='manuell' AND datum>=?",
                    (i, dt.date.today().isoformat()))


def zahlungsart_setzen(con, pid, modus, raten=1, heute=None):
    """modus: sofort | 30tage | rate | ignoriert | offen. Erzeugt/entfernt zukünftige Girokonto-Buchungen."""
    _schema(con)
    heute = heute or dt.date.today()
    modus = MODUS_TEXT.get(modus, modus)
    if modus not in MODI:
        raise PayPalFehler(f"Unbekannte Zahlungsart: {modus}")
    z = con.execute("SELECT * FROM paypal WHERE id=?", (pid,)).fetchone()
    if not z:
        raise PayPalFehler(f"PayPal-Umsatz {pid} nicht gefunden")
    raten = max(1, min(48, int(raten or 1)))
    if modus == "rate" and raten < 2:
        raise PayPalFehler("Ratenkauf: bitte mindestens 2 Raten angeben")
    _alte_buchungen_entfernen(con, z)
    ids, erste = [], None
    if modus in ("30tage", "rate") and z["betrag"] < 0:
        n = 1 if modus == "30tage" else raten
        gesamt = round(z["betrag"], 2)
        rate = round(gesamt / n, 2)
        b = _bank()
        for i in range(n):
            tag = belastungstag(_termin(z["datum"], i))
            betrag = rate if i < n - 1 else round(gesamt - rate * (n - 1), 2)
            if tag < heute:
                continue
            kat = b._regel_kategorie(con, GIRO, z["gegenpartei"], z["zweck"])
            zweck = (z["zweck"] or "")[:80]
            text = "PayPal in 30 Tagen" if modus == "30tage" else f"PayPal Rate {i + 1}/{n}"
            cur = con.execute(
                """INSERT INTO buchungen (datum, valuta, konto_id, betrag, gegenpartei, verwendungszweck,
                       kategorie_id, kategorie_quelle, quelle, bank_tx_id, erstellt_am)
                   VALUES (?,NULL,?,?,?,?,?,?, 'manuell', NULL, ?)""",
                (tag.isoformat(), GIRO, betrag, f"PayPal: {z['gegenpartei'] or '?'}",
                 f"{text} – {zweck}".strip(" –"), kat, "regel" if kat else None, _jetzt()))
            ids.append(cur.lastrowid)
            erste = erste or tag
    con.execute("UPDATE paypal SET modus=?, raten=?, buchung_ids=? WHERE id=?",
                (modus, raten if modus == "rate" else 1, ",".join(map(str, ids)) or None, pid))
    con.commit()
    return {"id": pid, "modus": modus, "buchungen": len(ids),
            "erste": erste.isoformat() if erste else None,
            "tage_bis": (erste - heute).days if erste else None}


# ------------------------------------------------------------------ Anzeige
def status(con, heute=None):
    _schema(con)
    heute = heute or dt.date.today()
    bis = _meta(con, "pp_gueltig_bis")
    tage = (dt.date.fromisoformat(bis[:10]) - heute).days if bis else None
    if not _meta(con, "pp_konten"):
        zustand = "Nicht verbunden"
    elif tage is not None and tage < 0:
        zustand = "Abgelaufen"
    else:
        zustand = "Verbunden"
    return {"zustand": zustand, "gueltig_bis": bis[:10] if bis else None, "tage_rest": tage,
            "letzter_abruf": _meta(con, "pp_letzter_abruf"), "letzter_fehler": _meta(con, "pp_letzter_fehler")}


def liste(con, heute=None, tage=120):
    _schema(con)
    heute = heute or dt.date.today()
    ab = (heute - dt.timedelta(days=tage)).isoformat()
    zeilen = []
    for z in con.execute("SELECT * FROM paypal WHERE datum>=? AND modus NOT IN ('ignoriert') "
                         "ORDER BY datum DESC, id DESC", (ab,)):
        faellig = None
        if z["buchung_ids"]:
            ids = [int(x) for x in z["buchung_ids"].split(",") if x]
            r = con.execute(f"SELECT MIN(datum) FROM buchungen WHERE id IN ({','.join('?' * len(ids))})",
                            ids).fetchone()[0] if ids else None
            faellig = r
        zeilen.append({"id": z["id"], "d": z["datum"], "t": z["gegenpartei"] or "", "b": z["betrag"],
                       "z": (z["zweck"] or "")[:60], "m": MODI.get(z["modus"], z["modus"]),
                       "r": z["raten"], "f": faellig})
    offen = sum(1 for z in zeilen if z["m"] == MODI["offen"])
    return {"zeilen": zeilen, "offen": offen}


def tage_bis(con, pid, heute=None):
    heute = heute or dt.date.today()
    z = con.execute("SELECT buchung_ids FROM paypal WHERE id=?", (pid,)).fetchone()
    if not z or not z["buchung_ids"]:
        raise PayPalFehler("Zu diesem Umsatz gibt es noch keine Folgebuchung")
    ids = [int(x) for x in z["buchung_ids"].split(",") if x]
    r = con.execute(f"SELECT MIN(datum) FROM buchungen WHERE id IN ({','.join('?' * len(ids))})", ids).fetchone()[0]
    if not r:
        raise PayPalFehler("Folgebuchung nicht mehr vorhanden (vermutlich bereits abgebucht)")
    return (dt.date.fromisoformat(r) - heute).days


def ausfuehren(db_pfad, name, *args, **kwargs):
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
