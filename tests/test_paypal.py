"""Tests für finanzen_paypal.py: Folgebuchungen liegen auf dem Belastungstag (Bankkalender).
Aufruf: python3 tests/test_paypal.py config/finanzen"""
import datetime as dt
import sqlite3
import sys

sys.path.insert(0, sys.argv[1] if len(sys.argv) > 1 else "config/finanzen")
import finanzen_paypal as pp  # noqa: E402


class _Bank:
    def _regel_kategorie(self, *a):
        return None


pp._bank = lambda: _Bank()
FEHLER = 0
D = dt.date.fromisoformat


def pruefe(name, ok, info=""):
    global FEHLER
    print(("OK    " if ok else "FEHLER ") + name + (f"  {info}" if not ok else ""))
    FEHLER += 0 if ok else 1


con = sqlite3.connect(":memory:")
con.row_factory = sqlite3.Row
con.executescript("""
CREATE TABLE meta (schluessel TEXT PRIMARY KEY, wert TEXT);
CREATE TABLE buchungen (id INTEGER PRIMARY KEY AUTOINCREMENT, datum TEXT, valuta TEXT, konto_id TEXT, betrag REAL,
    gegenpartei TEXT, verwendungszweck TEXT, kategorie_id TEXT, kategorie_quelle TEXT, quelle TEXT, bank_tx_id TEXT,
    erstellt_am TEXT);
""")
pp._schema(con)


def zahlung(pid, datum, betrag):
    con.execute("INSERT INTO paypal (id, tx_id, datum, betrag, gegenpartei) VALUES (?,?,?,?, 'Beispielshop')",
                (pid, f"t{pid}", datum, betrag))


def daten(pid):
    ids = con.execute("SELECT buchung_ids FROM paypal WHERE id=?", (pid,)).fetchone()[0].split(",")
    return [con.execute("SELECT datum FROM buchungen WHERE id=?", (int(i),)).fetchone()[0] for i in ids]


pruefe("Auslösung 25.12. (Feiertag) -> Belastung 29.12.", pp.belastungstag(D("2026-12-25")) == D("2026-12-29"))
pruefe("Auslösung Mo -> Mi", pp.belastungstag(D("2027-01-04")) == D("2027-01-06"))
pruefe("Auslösung Do -> Mo", pp.belastungstag(D("2027-01-07")) == D("2027-01-11"))
pruefe("Auslösung Sa -> Di", pp.belastungstag(D("2027-01-23")) == D("2027-01-26"))

heute = D("2026-12-01")
zahlung(1, "2026-11-25", -40.0)                         # Termin 25.12.
pp.zahlungsart_setzen(con, 1, "30tage", heute=heute)
pruefe("30 Tage: Buchung am Belastungstag", daten(1) == ["2026-12-29"], str(daten(1)))
zahlung(2, "2026-12-17", -90.0)                         # Termine 16.01., 16.02., 16.03.
pp.zahlungsart_setzen(con, 2, "rate", 3, heute=heute)
pruefe("Raten: jede am Belastungstag", daten(2) == ["2027-01-19", "2027-02-18", "2027-03-18"], str(daten(2)))

# Altbestand auf dem Auslösetag nachziehen
for pid, alt in ((1, ["2026-12-25"]), (2, ["2027-01-16", "2027-02-16", "2027-03-16"])):
    for i, d in zip(con.execute("SELECT buchung_ids FROM paypal WHERE id=?", (pid,)).fetchone()[0].split(","), alt):
        con.execute("UPDATE buchungen SET datum=? WHERE id=?", (d, int(i)))
r = pp.termine_anpassen(con, heute=D("2026-12-26"))
pruefe("Altbestand verschoben, auch Termin von gestern", r == {"verschoben": 4} and daten(1) == ["2026-12-29"]
       and daten(2) == ["2027-01-19", "2027-02-18", "2027-03-18"], f"{r} {daten(1)} {daten(2)}")
pruefe("zweiter Lauf ändert nichts", pp.termine_anpassen(con, heute=D("2026-12-26")) == {"verschoben": 0})
con.execute("UPDATE buchungen SET datum='2026-12-25' WHERE id=1")
pruefe("längst vergangene Belastung bleibt", pp.termine_anpassen(con, heute=D("2027-01-10")) == {"verschoben": 0})

sys.exit(1 if FEHLER else 0)
