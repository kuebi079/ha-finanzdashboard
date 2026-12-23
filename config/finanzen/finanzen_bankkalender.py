"""Finanzen: Bankkalender Deutschland (Bankarbeitstage).

Ablage in HA: /config/finanzen/finanzen_bankkalender.py

Buchungen, die auf ein Wochenende oder einen Bankfeiertag fallen, führt die Bank am nächsten Bankarbeitstag aus.
Maßgeblich ist der TARGET-Kalender der EZB (gilt für SEPA-Überweisungen und -Lastschriften, auch bei der Bundesbank):
Samstag, Sonntag sowie Neujahr (1.1.), Karfreitag, Ostermontag, Tag der Arbeit (1.5.), 1. und 2. Weihnachtstag
(25./26.12.). Heiligabend ist Bankarbeitstag. Silvester ist in TARGET offen, bei Banken wie der ING laut
Preisverzeichnis aber kein Geschäftstag und zählt deshalb nicht. Landesfeiertage (3.10., Himmelfahrt, Pfingstmontag,
Fronleichnam, Weihnachtsfeiertage ausgenommen) sind für den Zahlungsverkehr normale Bankarbeitstage.
Reine Rechenfunktionen ohne Datenbank, nur Standardbibliothek.
"""
import datetime as dt

AUS = False   # True = Automatik abschalten (jedes Datum bleibt, wie es ist)


def ostersonntag(jahr):
    """Gaußsche Osterformel (gregorianisch)."""
    a, b, c = jahr % 19, jahr // 100, jahr % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    monat = (h + l - 7 * m + 114) // 31
    tag = (h + l - 7 * m + 114) % 31 + 1
    return dt.date(jahr, monat, tag)


def bankfeiertage(jahr):
    """Bankfeiertage (TARGET) eines Jahres als {Datum: Name}."""
    ostern = ostersonntag(jahr)
    return {
        dt.date(jahr, 1, 1): "Neujahr",
        ostern - dt.timedelta(days=2): "Karfreitag",
        ostern + dt.timedelta(days=1): "Ostermontag",
        dt.date(jahr, 5, 1): "Tag der Arbeit",
        dt.date(jahr, 12, 25): "1. Weihnachtstag",
        dt.date(jahr, 12, 26): "2. Weihnachtstag",
        dt.date(jahr, 12, 31): "Silvester",
    }


def ist_bankarbeitstag(d):
    if AUS:
        return True
    return d.weekday() < 5 and d not in bankfeiertage(d.year)


def naechster_bankarbeitstag(d):
    """d selbst, wenn Bankarbeitstag, sonst der nächste."""
    while not ist_bankarbeitstag(d):
        d += dt.timedelta(days=1)
    return d


def bankarbeitstage_plus(d, n):
    """d plus n Bankarbeitstage (n >= 0)."""
    while n > 0:
        d += dt.timedelta(days=1)
        if ist_bankarbeitstag(d):
            n -= 1
    return d


def grund(d):
    """Warum d kein Bankarbeitstag ist ('Samstag', 'Karfreitag', …), sonst ''."""
    if ist_bankarbeitstag(d):
        return ""
    return bankfeiertage(d.year).get(d) or ("Samstag" if d.weekday() == 5 else "Sonntag")
