# Datenmodell (SQLite)

Datei: `/config/finanzen/finanzen.db`. Das ursprüngliche Schema (Version 1) steht in `schema.sql`; später kamen Tabellen und Werte hinzu (Konto-Typen *bargeld* und *karte*, Gruppe *umbuchung*, Tabellen `serien`, `geplant`, `woche_ist`, `zuordnung`, `paypal`, `klarna` und die Tabellen der Fach-Tabellen und Notizen). Spalten werden bei Bedarf automatisch ergänzt (`ALTER TABLE`), zuletzt `serien.ende_ab`.

## Kerntabellen

| Tabelle | Inhalt | Wichtige Spalten |
|:--|:--|:--|
| `konten` | alles mit einem Kontostand | `id`, `name`, `typ` (giro, tagesgeld, gemeinschaft, kreditkarte, kredit, depot, bargeld, karte), `sync`, `startsaldo`, `sortierung`, `aktiv` |
| `kategorien` | Zeilen der E&A-Tabelle | `id`, `name`, `gruppe`, `ziel_konto` (bei Umbuchungen), `sortierung`, `aktiv`; optional `haupt_id` (sichtbare Kategorie → Hauptkategorie) und `auswahl` (1 = in der Auswahlliste, 0 = unter „Weitere“) |
| `plan` | Planwerte je Jahr, Monat, Kategorie | `jahr`, `monat`, `kategorie_id`, `betrag`, `quelle` (excel, manuell, fortschreibung) |
| `buchungen` | alle echten und manuellen Umsätze | `datum`, `konto_id`, `betrag` (negativ = Ausgabe), `gegenpartei`, `verwendungszweck`, `kategorie_id` (Hauptkategorie), optional `anzeige_id` (sichtbare Kategorie, leer = es gilt `kategorie_id`), `kategorie_quelle` (regel, manuell, leer), `quelle` (bank, manuell), `bank_tx_id` (Dublettenschutz) |
| `salden` | Kontostände | `konto_id`, `datum`, `saldo`, `quelle` (excel, bank, manuell) |
| `regeln` | Kategorisierung beim Bankimport | `muster` (Teilstring), `feld`, `kategorie_id`, `konto_id`, `prioritaet` (aufsteigend, die erste passende Regel gewinnt); optional `betrag` (nur bei diesem Betrag ± 0,005) und `anzeige_id` (eigene sichtbare Kategorie) |
| `protokoll` | Änderungsprotokoll | Aktion, Tabelle, alt, neu |
| `detail`, `tabellen` | Excel-Untertabellen (Fach-Tabellen) und Reiter ohne Monatsstruktur |  |
| `fach_zeilen` | Positionen der Fach-Tabellen | `tabelle_id`, `name`, `art`, `aktiv`, `bis_jahr` (leer = in allen Jahren sichtbar; Wert X = letzte Anzeige im Jahr X, ausgeblendet ab X+1; die Spalte wird beim ersten Start automatisch ergänzt) |

### Gruppen der Kategorien

`einnahme`, `fixkosten`, `gk_umlage` (Umlagen an Gemeinschafts-/Hauskonto), `rueckstellung`, `sparen`, `kredit`, `erstattung`, `variabel`, `umbuchung`.

- **variabel** bestimmt, was im Reiter *Wochen* als Wochenbudget und Ist gezählt wird.
- **umbuchung** (z. B. Ausgleich, Kreditkartenabrechnung) taucht in E&A in den Fixkosten nicht auf und wird in der Tabelle ausgeblendet.

## Tabellen für Vorschau und Zusatzfunktionen

| Tabelle | Inhalt |
|:--|:--|
| `serien` | erkannte wiederkehrende Umsätze: Konto, Schlüssel (Gegenpartei), Betrag, Rhythmus (Monate, negativ = Tage), Tag, letzte Buchung, Anzahl, `gesperrt`, `ende_ab` (Datum, ab dem die Serie nicht mehr erwartet wird) |
| `geplant` | geplante/vorgemerkte Umsätze: Konto, Datum, Betrag, Text, Kategorie, Wiederholung (0 = einmalig, 1, 3, 6, 12 Monate) |
| `termin_ausnahme` | Ausnahme für genau einen Termin: Art (`geplant`/`serie`), Nummer, Termin, abweichender Betrag, `weg`, Bankumsatz |
| `geplant_verbraucht` | Bankumsätze, die schon einen Termin erledigt haben |
| `woche_ist` | von Hand überschriebene Wochen-Ist-Werte je Kategorie und Wochenstart |
| `zuordnung` | Regeln für durchlaufende Umbuchungen (Konto, Namensmuster, Betrag/Betragsliste, Vorzeichen, Kategorie, Ziel) |
| `paypal` | PayPal-Umsätze (**nicht** in `buchungen`, da kein echter Kontostand), Zahlungsart, Fälligkeit |
| `klarna` | Klarna-Historie, geplante Raten |
| `planspiel_eintrag` | Änderungen des Planspiels (Reiter Simulator): `tabelle_id` (oder `kategorie`), `ziel` (Zeilen-ID, Kategorie-ID oder `n:<name>` für eine im Planspiel neue Position), `name`, `aktion` (set, delta, neu, entfernen, avg), `ab`/`bis` (Monatsindex Jahr·12+Monat−1), `betrag`, `notiz`. Wird automatisch angelegt, berührt keine echten Daten |
| `sim_szenarien` / `sim_posten` | Kontostand-Simulation (Reiter Simulator): Szenarien (Name, `aktiv`) und simulierte Umsätze (Konto, optional `gegen_id` für Umbuchungen, Datum, Betrag, Rhythmus in Monaten, Anzahl Wiederholungen). Beide werden automatisch angelegt und fließen nirgends in echte Auswertungen ein |
| `sim_einstellungen` | Einstellungen der Kontostand-Simulation: `name`, `wert` (derzeit `alltag_prozent` = Prozent der Alltagsausgaben, Standard 100). Wird automatisch angelegt |
| `sim_plan` | optional: Text-Muster → Extra-Konto für das Modul `finanzen_extra.py` (nicht Teil der Vorlage); ohne das Modul ungenutzt |
| `kredite` | Vertragsdaten je Kredit: Name, Startdatum, Sollzins, Effektivzins, Rate, Kategorie der Rate auf dem Konto |
| `kredit_ist` | Auszahlungen, Raten mit Zinsanteil und Sondertilgungen (`art` = auszahlung, rate, sonder; `quelle` = import, manuell) |

## Wichtige Regeln im Datenmodell

- **Vorzeichen:** Ausgaben negativ, Einnahmen positiv. Im Reiter *Wochen* wird das Ist als positiver Verbrauch gezeigt.
- `kategorie_quelle = manuell` schützt eine von Hand gesetzte Kategorie: Regeln und Zuordnungen fassen solche Umsätze nicht mehr an.
- **Dublettenschutz:** `bank_tx_id` ist eindeutig; derselbe Bankumsatz wird nie zweimal importiert.
- **Kredit:** Die Zinsen eines Monats werden aus Restschuld x Sollzins / 12 berechnet (bei üblichen Ratenkrediten stimmt das auf den Cent mit dem Kontoauszug). Raten auf dem Konto in der Kategorie des Kredits zählen automatisch als Ist; von Hand eingetragene Monate haben Vorrang. Das Kreditkonto selbst (`konten`, Typ kredit) hat keinen Saldo, die Restschuld steht nur im Reiter *Kredit*.
- **Zukunft nur im Speicher:** Zukünftige Salden sind nie in `salden` gespeichert, sondern werden in der Vorschau berechnet.
- **Planwerte werden überschrieben, nicht gelöscht** (Quelle `manuell`). Vergangene Monate werden von automatischen Fortschreibungen nicht angetastet.

- **Sichtbare Kategorien (optional, `finanzen_kat_neu.py`):** `buchungen.kategorie_id` bleibt immer die **Hauptkategorie**. Plan, E&A, Fachtabellen, Wochen, Simulator und Statistik rechnen nur damit. Wählt man in der Auswahl eine sichtbare Kategorie (z. B. „Abos“), speichern Kern, Prüfen, Umsätze und Regeln die Hauptkategorie in `kategorie_id` und die gewählte in `anzeige_id`; die Listen zeigen `anzeige_id`, falls gesetzt. Eine Zuordnungsregel (`finanzen_zuordnung`) setzt `anzeige_id` zurück, weil sie für die Hauptkategorie gilt. Ohne die Spalten verhalten sich alle Module wie vorher.
- **Auswahlliste:** Kategorien mit `auswahl = 0` bekommen im Select das Flag `w: 1` und erscheinen erst nach „Weitere anzeigen …“ (oder wenn sie die aktuelle Wahl sind).

## Sicherung

Die Datenbank wird nachts konsistent kopiert (SQLite-Backup-Schnittstelle), siehe *Betrieb und Wartung*.

## Tabelle `statistiken` (gespeicherte Auswertungen)

Wird von `finanzen/finanzen_statistik.py` bei Bedarf angelegt (`CREATE TABLE IF NOT EXISTS`), nicht in `schema.sql`. Gespeichert wird die Auswahlregel, nie das Ergebnis; beim Laden wird mit den aktuellen Umsätzen neu gerechnet.

| Spalte | Bedeutung |
|:--|:--|
| `schluessel` | normalisierter Name (klein, Umlaute vereinfacht, Leerraum zusammengefasst); Primärschlüssel, damit „Bäcker“ und „bäcker“ derselbe Eintrag sind |
| `name` | Anzeigename wie eingegeben |
| `regel` | JSON: `gegenparteien`, `stichwoerter`, `ausschluesse`, `verwendungszweck` (Stichwortsuche auch im Verwendungszweck), `konten` (Konto-IDs; fehlt oder leer = Standardkonto) |
| `von`, `bis` | optionaler Zeitraum (leer = erste Buchung der Auswahl bzw. heute) |
| `geaendert` | Zeitpunkt der letzten Änderung |

**Welche Umsätze die Statistik zählt:** nur Konten vom Typ `giro`, `gemeinschaft`, `kreditkarte` und `bargeld` sind wählbar (Standard: Typ `giro`, sonst alle ohne Bargeld). Ausgeschlossen sind immer vorgemerkte Umsätze, Umbuchungen (Kategorie-Gruppe `umbuchung`, `gegenkonto_id` gesetzt oder Gegen-IBAN-Endung eines eigenen Kontos) und Umsätze ohne Gegenpartei.

## Tabelle `app_eingaben` (Schnittstelle für Handy und App)

Wird von `finanzen/finanzen_app.py` bei Bedarf angelegt (`CREATE TABLE IF NOT EXISTS`), nicht in `schema.sql`.

| Spalte | Bedeutung |
|:--|:--|
| `eingabe_id` | vom Gerät erzeugte ID (Primärschlüssel); dieselbe ID wirkt nur einmal |
| `art` | derzeit `buchung` |
| `zeit` | Zeitpunkt der Eingabe |
| `buchung_id` | angelegte Buchung (leer, solange die Buchung noch läuft; bei einem Fehler wird die Zeile wieder gelöscht) |
