"""Bankanbindung über Enable Banking (nur Python-Standardbibliothek + cryptography).

Ablage: /config/finanzen/finanzen_bank.py   (wird von pyscript/finanzen_bank.py geladen)
Schlüssel: /config/.finanzen_keys/*.pem    (privater RSA-Schlüssel der Enable-Banking-App)

Ablauf:  auth_starten  ->  (Browser: Bank freigeben)  ->  sitzung_einloesen  ->  abrufen (täglich)
Gegenkonto: Bei Überweisungen liefert die Bank (nur bei Ausgängen) die Gegen-IBAN; ihre letzten 4 Stellen stehen in
buchungen.gegen_ende, der Name des eigenen Kontos in eigene_konten. Eingänge unter eigenem Namen werden über
Betrag und Datum mit dem Ausgang des anderen Kontos gepaart (paaren).

ANPASSEN: die Konstanten im Block „Persönliche Einstellungen“ (APP_ID, Bank, Konten, eigener Name).
"""
import base64
import datetime as dt
import glob
import hashlib
import json
import os
import re
import secrets
import sqlite3
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.enablebanking.com"
SCHLUESSEL_ORDNER = "/config/.finanzen_keys"
REDIRECT_URL = "https://enablebanking.com/"

# ======================= Persönliche Einstellungen (anpassen) =======================
# Application-ID deiner eigenen Enable-Banking-App (Control Panel). Der zugehörige private Schlüssel
# liegt als .pem in SCHLUESSEL_ORDNER.
APP_ID = "00000000-0000-0000-0000-000000000000"
# Name der Bank so, wie ihn Enable Banking führt (GET /aspsps?country=...), und Ländercode
BANK_NAME, BANK_LAND = "ING", "DE"

# Letzte vier IBAN-Stellen -> Konto-ID in der Finanz-Datenbank (siehe konten)
ZUORDNUNG = {"1111": "girokonto", "2222": "gemeinschaftskonto"}

# Anzeigenamen für Gegenkonten (letzte vier IBAN-Stellen -> Name), auch eigene Konten ohne Synchronisation
EIGENE_KONTEN_SEED = (("1111", "Girokonto"), ("2222", "Gemeinschaftskonto"))
# Eigene Namen auf dem Konto (Wortgrenzen, damit „Haftpflicht“ o. ä. nicht trifft); „|“ trennt Alternativen
EIGENER_NAME = re.compile(r"mustermann|\bmuster\b", re.I)
# ====================================================================================

SALDO_TYPEN = ("CLBD", "ITBD", "XPCD", "ITAV", "CLAV", "OPBD")
WARN_TAGE = 14


class BankFehler(ValueError):
    """Fachlicher Fehler mit lesbarer Meldung."""


# --------------------------------------------------------------------------- JWT
def _b64(daten):
    return base64.urlsafe_b64encode(daten).rstrip(b"=").decode()


def _schluessel_datei(ordner=None):
    dateien = sorted(glob.glob(os.path.join(ordner or SCHLUESSEL_ORDNER, "*.pem")))
    if not dateien:
        raise BankFehler(f"Kein .pem-Schlüssel in {ordner or SCHLUESSEL_ORDNER} gefunden")
    return dateien[0]


def jwt_erzeugen(pem_pfad=None, app_id=None, jetzt=None, laufzeit=3600):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding
    app_id = app_id or APP_ID
    pfad = pem_pfad or _schluessel_datei()
    with open(pfad, "rb") as f:
        key = serialization.load_pem_private_key(f.read(), password=None)
    iat = int(jetzt if jetzt is not None else dt.datetime.now(dt.timezone.utc).timestamp())
    kopf = {"typ": "JWT", "alg": "RS256", "kid": app_id}
    inhalt = {"iss": "enablebanking.com", "aud": "api.enablebanking.com",
              "iat": iat, "exp": iat + laufzeit}
    teil = _b64(json.dumps(kopf, separators=(",", ":")).encode()) + "." + \
        _b64(json.dumps(inhalt, separators=(",", ":")).encode())
    sig = key.sign(teil.encode(), padding.PKCS1v15(), hashes.SHA256())
    return teil + "." + _b64(sig)


# --------------------------------------------------------------------------- HTTP
def _http(methode, pfad, body=None, params=None, pem_pfad=None):
    url = API + pfad
    if params:
        url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    daten = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=daten, method=methode, headers={
        "Authorization": "Bearer " + jwt_erzeugen(pem_pfad),
        "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            text = r.read().decode()
            return json.loads(text) if text else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:300]
        raise BankFehler(f"Enable Banking {methode} {pfad}: HTTP {e.code} {detail}")
    except urllib.error.URLError as e:
        raise BankFehler(f"Enable Banking nicht erreichbar: {e.reason}")


# Für Tests austauschbar
http = _http


# --------------------------------------------------------------------------- Meta
def _meta_lesen(con, schluessel, standard=None):
    r = con.execute("SELECT wert FROM meta WHERE schluessel=?", (schluessel,)).fetchone()
    return r[0] if r else standard


def _meta_setzen(con, schluessel, wert):
    con.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (schluessel, None if wert is None else str(wert)))


def _jetzt():
    return dt.datetime.now().replace(microsecond=0).isoformat(sep=" ")


# --------------------------------------------------------------------------- Autorisierung
def _max_gueltigkeit_sekunden():
    """Die Länge des Consents bestimmt die Bank (maximum_consent_validity); PSD2 erlaubt bis zu 180 Tage.
    Liefert die Bank keinen Wert, wird mit 90 Tagen gerechnet."""
    try:
        antwort = http("GET", "/aspsps", params={"country": BANK_LAND})
        for a in antwort.get("aspsps", []):
            if a.get("name") == BANK_NAME and a.get("maximum_consent_validity"):
                return int(a["maximum_consent_validity"])
    except BankFehler:
        pass
    return 90 * 86400


def auth_starten(con):
    """Startet die Freigabe bei der Bank und liefert den Link für den Browser."""
    sek = _max_gueltigkeit_sekunden()
    bis = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=sek - 3600)).replace(microsecond=0)
    state = secrets.token_urlsafe(16)
    antwort = http("POST", "/auth", {
        "access": {"valid_until": bis.isoformat().replace("+00:00", "Z")},
        "aspsp": {"name": BANK_NAME, "country": BANK_LAND},
        "state": state, "redirect_url": REDIRECT_URL, "psu_type": "personal",
        "language": "de"})
    url = antwort.get("url")
    if not url:
        raise BankFehler("Enable Banking hat keinen Freigabe-Link geliefert")
    _meta_setzen(con, "bank_auth_state", state)
    _meta_setzen(con, "bank_auth_gestartet", _jetzt())
    con.commit()
    return {"url": url, "gueltig_bis_angefragt": bis.date().isoformat()}


def _code_aus_eingabe(text, erwarteter_state=None):
    text = (text or "").strip()
    if not text:
        raise BankFehler("Bitte die komplette Adresse aus der Browser-Adresszeile einfügen")
    if "code=" not in text and "?" not in text:
        return text
    q = urllib.parse.parse_qs(urllib.parse.urlparse(text).query)
    if q.get("error"):
        raise BankFehler(f"Freigabe abgebrochen: {q['error'][0]} {q.get('error_description', [''])[0]}")
    if "code" not in q:
        raise BankFehler("In der Adresse steht kein Parameter „code“")
    if erwarteter_state and q.get("state") and q["state"][0] != erwarteter_state:
        raise BankFehler("Die Adresse gehört nicht zur zuletzt gestarteten Freigabe (state passt nicht)")
    return q["code"][0]


def _konto_fuer(account):
    iban = ((account.get("account_id") or {}).get("iban") or account.get("iban") or "").replace(" ", "")
    return ZUORDNUNG.get(iban[-4:]) if iban else None


def sitzung_einloesen(con, eingabe):
    """Tauscht den Code aus der Rückleitungs-Adresse gegen eine Sitzung und ordnet die Konten zu."""
    code = _code_aus_eingabe(eingabe, _meta_lesen(con, "bank_auth_state"))
    antwort = http("POST", "/sessions", {"code": code})
    sid = antwort.get("session_id")
    if not sid:
        raise BankFehler("Enable Banking hat keine Sitzung geliefert")
    zugeordnet, ohne = [], []
    for acc in antwort.get("accounts", []):
        uid = acc.get("uid")
        konto = _konto_fuer(acc)
        if uid and konto:
            con.execute("UPDATE konten SET eb_account_uid=?, sync=1 WHERE id=?", (uid, konto))
            zugeordnet.append(konto)
        else:
            ohne.append(((acc.get("account_id") or {}).get("iban") or "?")[-4:])
    bis = (antwort.get("access") or {}).get("valid_until")
    _meta_setzen(con, "bank_session_id", sid)
    _meta_setzen(con, "bank_gueltig_bis", bis)
    _meta_setzen(con, "bank_letzter_fehler", None)
    _meta_setzen(con, "bank_auth_state", None)
    con.commit()
    if not zugeordnet:
        raise BankFehler("Sitzung ok, aber kein Konto konnte zugeordnet werden (IBAN-Endungen: "
                         + ", ".join(ohne) + ")")
    return {"konten": zugeordnet, "nicht_zugeordnet": ohne, "gueltig_bis": bis}


# --------------------------------------------------------------------------- Abruf
def _betrag_aus(tx):
    betrag = abs(float(tx["transaction_amount"]["amount"]))
    return -betrag if tx.get("credit_debit_indicator") == "DBIT" else betrag


def _gegenpartei(tx, betrag):
    teil = tx.get("creditor") if betrag < 0 else tx.get("debtor")
    name = (teil or {}).get("name")
    return name or ((tx.get("creditor") or {}).get("name")) or ((tx.get("debtor") or {}).get("name"))


def _regel_kategorie(con, konto_id, gegenpartei, zweck):
    for r in con.execute("""SELECT muster, feld, kategorie_id FROM regeln
                            WHERE konto_id IS NULL OR konto_id=? ORDER BY prioritaet, id""", (konto_id,)):
        m = r["muster"].lower()
        if r["feld"] in ("gegenpartei", "beide") and gegenpartei and m in gegenpartei.lower():
            return r["kategorie_id"]
        if r["feld"] in ("verwendungszweck", "beide") and zweck and m in zweck.lower():
            return r["kategorie_id"]
    return None


def einrichten(con):
    """Spalte buchungen.gegen_ende (letzte 4 Stellen der Gegen-IBAN) und Tabelle eigene_konten anlegen."""
    spalten = [r[1] for r in con.execute("PRAGMA table_info(buchungen)")]
    if "gegen_ende" not in spalten:
        con.execute("ALTER TABLE buchungen ADD COLUMN gegen_ende TEXT")
    con.execute("CREATE TABLE IF NOT EXISTS eigene_konten (ende TEXT PRIMARY KEY, name TEXT NOT NULL)")
    for ende, name in EIGENE_KONTEN_SEED:
        con.execute("INSERT OR IGNORE INTO eigene_konten VALUES (?,?)", (ende, name))
    con.commit()


def _gegen_ende(tx, betrag):
    teil = tx.get("creditor_account") if betrag < 0 else tx.get("debtor_account")
    iban = ((teil or {}).get("iban") or "").replace(" ", "")
    return iban[-4:] if len(iban) >= 4 else None


def _eigener_name(name):
    return bool(name) and EIGENER_NAME.search(name) is not None


def paaren(con, tage=120):
    """Eingehende Überweisungen unter eigenem Namen (ohne Gegen-IBAN) dem anderen verbundenen Konto zuordnen,
    wenn dort ein Ausgang mit gleichem Betrag (±3 Tage) steht."""
    inverse = {v: k for k, v in ZUORDNUNG.items()}
    ab = (dt.date.today() - dt.timedelta(days=tage)).isoformat()
    n = 0
    for e in con.execute("""SELECT id, datum, konto_id, betrag, gegenpartei FROM buchungen
                            WHERE quelle='bank' AND betrag>0 AND gegen_ende IS NULL AND datum>=?""", (ab,)).fetchall():
        if not _eigener_name(e["gegenpartei"]):
            continue
        treffer = con.execute(
            """SELECT konto_id FROM buchungen WHERE quelle='bank' AND konto_id<>? AND ROUND(betrag+?,2)=0
               AND ABS(julianday(datum)-julianday(?))<=3""", (e["konto_id"], e["betrag"], e["datum"])).fetchall()
        konten = {t[0] for t in treffer}
        if len(konten) == 1 and next(iter(konten)) in inverse:
            con.execute("UPDATE buchungen SET gegen_ende=? WHERE id=?", (inverse[next(iter(konten))], e["id"]))
            n += 1
    con.commit()
    return n


def nachtragen(con, tage=90):
    """Gegen-IBAN-Endungen für bereits importierte Umsätze nachholen (Bank liefert höchstens 90 Tage)."""
    einrichten(con)
    ab = (dt.date.today() - dt.timedelta(days=min(int(tage), 90))).isoformat()
    ergebnis = {}
    for k in con.execute("SELECT id, eb_account_uid FROM konten WHERE sync=1 AND eb_account_uid IS NOT NULL").fetchall():
        ergebnis[k["id"]] = _importieren(con, k["id"], _transaktionen_laden(k["eb_account_uid"], ab))
    con.commit()
    gepaart = paaren(con)
    offen = con.execute("""SELECT COUNT(*) FROM buchungen WHERE quelle='bank' AND gegen_ende IS NOT NULL""").fetchone()[0]
    return {"neu": ergebnis, "gepaart": gepaart, "mit_gegenkonto": offen}


def _transaktionen_laden(uid, ab):
    alle, schluessel, seiten = [], None, 0
    while seiten < 50:
        a = http("GET", f"/accounts/{uid}/transactions",
                 params={"date_from": ab, "transaction_status": "BOOK", "continuation_key": schluessel})
        alle.extend(a.get("transactions", []))
        schluessel = a.get("continuation_key")
        seiten += 1
        if not schluessel:
            break
    return alle


def _importieren(con, konto_id, transaktionen):
    neu = 0
    zaehler = {}
    for tx in transaktionen:
        try:
            betrag = _betrag_aus(tx)
        except (KeyError, TypeError, ValueError):
            continue
        datum = tx.get("booking_date") or tx.get("value_date") or tx.get("transaction_date")
        if not datum:
            continue
        zweck = " ".join(tx.get("remittance_information") or []) or None
        partei = _gegenpartei(tx, betrag)
        ref = tx.get("entry_reference") or tx.get("transaction_id")
        if ref:
            tx_id = f"{konto_id}:{ref}"
        else:
            basis = f"{datum}|{betrag}|{partei}|{zweck}"
            zaehler[basis] = zaehler.get(basis, 0) + 1
            tx_id = f"{konto_id}:h{hashlib.sha1(basis.encode()).hexdigest()[:16]}#{zaehler[basis]}"
        kat = _regel_kategorie(con, konto_id, partei, zweck)
        gegen = _gegen_ende(tx, betrag)
        cur = con.execute(
            """INSERT OR IGNORE INTO buchungen (datum, valuta, konto_id, betrag, gegenpartei, verwendungszweck,
                   kategorie_id, kategorie_quelle, quelle, bank_tx_id, erstellt_am, gegen_ende)
               VALUES (?,?,?,?,?,?,?,?, 'bank', ?, ?, ?)""",
            (datum, tx.get("value_date"), konto_id, betrag, partei, zweck,
             kat, "regel" if kat else None, tx_id, _jetzt(), gegen))
        neu += cur.rowcount
        if gegen and not cur.rowcount:
            con.execute("UPDATE buchungen SET gegen_ende=? WHERE bank_tx_id=? AND gegen_ende IS NULL", (gegen, tx_id))
    return neu


def _saldo_laden(uid):
    antwort = http("GET", f"/accounts/{uid}/balances")
    nach_typ = {b.get("balance_type"): b for b in antwort.get("balances", [])}
    for typ in SALDO_TYPEN:
        if typ in nach_typ:
            b = nach_typ[typ]
            return round(float(b["balance_amount"]["amount"]), 2)
    return None


def abrufen(con, heute=None):
    """Salden und neue Umsätze aller verbundenen Konten holen."""
    heute = heute or dt.date.today()
    if not _meta_lesen(con, "bank_session_id"):
        raise BankFehler("Noch keine Bankverbindung eingerichtet")
    bis = _meta_lesen(con, "bank_gueltig_bis")
    if bis and bis[:10] < heute.isoformat():
        raise BankFehler(f"Die Bankfreigabe ist am {bis[:10]} abgelaufen – bitte neu freigeben")
    einrichten(con)
    ergebnis = {"konten": {}, "neu_gesamt": 0}
    fehler = []
    for k in con.execute("SELECT id, eb_account_uid FROM konten WHERE sync=1 AND eb_account_uid IS NOT NULL"):
        konto_id, uid = k["id"], k["eb_account_uid"]
        try:
            letzte = con.execute("SELECT MAX(datum) FROM buchungen WHERE konto_id=? AND quelle='bank'",
                                 (konto_id,)).fetchone()[0]
            ab = (dt.date.fromisoformat(letzte) - dt.timedelta(days=10)) if letzte \
                else heute - dt.timedelta(days=90)
            saldo = _saldo_laden(uid)
            neu = _importieren(con, konto_id, _transaktionen_laden(uid, ab.isoformat()))
            if saldo is not None:
                con.execute("INSERT OR REPLACE INTO salden VALUES (?,?,?, 'bank')",
                            (konto_id, heute.isoformat(), saldo))
            con.commit()
            ergebnis["konten"][konto_id] = {"saldo": saldo, "neu": neu}
            ergebnis["neu_gesamt"] += neu
        except BankFehler as e:
            con.rollback()
            fehler.append(f"{konto_id}: {e}")
    try:
        paaren(con)
    except sqlite3.Error:
        con.rollback()
    _meta_setzen(con, "bank_letzter_abruf", _jetzt())
    _meta_setzen(con, "bank_letzter_fehler", "; ".join(fehler) if fehler else None)
    con.commit()
    if fehler and not ergebnis["konten"]:
        raise BankFehler("; ".join(fehler))
    ergebnis["fehler"] = fehler
    return ergebnis


# --------------------------------------------------------------------------- Status
def status(con, heute=None):
    heute = heute or dt.date.today()
    sid = _meta_lesen(con, "bank_session_id")
    bis = _meta_lesen(con, "bank_gueltig_bis")
    tage = None
    if bis:
        tage = (dt.date.fromisoformat(bis[:10]) - heute).days
    if not sid:
        zustand = "nicht_verbunden"
    elif tage is not None and tage < 0:
        zustand = "abgelaufen"
    elif tage is not None and tage <= WARN_TAGE:
        zustand = "laeuft_bald_ab"
    else:
        zustand = "verbunden"
    zu_pruefen = con.execute("""SELECT COUNT(*) FROM buchungen
                                WHERE quelle='bank' AND kategorie_id IS NULL""").fetchone()[0]
    return {"zustand": zustand, "gueltig_bis": bis[:10] if bis else None, "tage_rest": tage,
            "letzter_abruf": _meta_lesen(con, "bank_letzter_abruf"),
            "letzter_fehler": _meta_lesen(con, "bank_letzter_fehler"),
            "zu_pruefen": zu_pruefen}


def zu_pruefen(con, anzahl=30):
    return [dict(r) for r in con.execute(
        """SELECT b.id, b.datum, k.name AS konto, b.betrag, b.gegenpartei, b.verwendungszweck
           FROM buchungen b JOIN konten k ON k.id=b.konto_id
           WHERE b.quelle='bank' AND b.kategorie_id IS NULL
           ORDER BY b.datum DESC, b.id DESC LIMIT ?""", (anzahl,))]


def ausfuehren(db_pfad, name, *args, **kwargs):
    """Wie finanzen_kern.ausfuehren: DB öffnen, Funktion aufrufen, schließen."""
    con = sqlite3.connect(db_pfad, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        return globals()[name](con, *args, **kwargs)
    finally:
        con.close()
