# Architektur und Dateien

## Bausteine im Überblick

| Baustein | Aufgabe | Ort |
|:--|:--|:--|
| **SQLite-Datenbank** | alle Finanzdaten | `/config/finanzen/finanzen.db` |
| **Logik-Module** (reines Python) | Rechnen, Datenbankzugriff, keine HA-Abhängigkeit | `/config/finanzen/*.py` |
| **Pyscript-Dateien** | verbinden Logik mit HA: Dienste, Sensoren, Zeitpläne | `/config/pyscript/finanzen*.py` |
| **Helfer** (`input_*`) | Eingabefelder im Dashboard | HA-Helfer, Namen beginnen mit `finanzen_` |
| **Sensoren** (`sensor.finanzen_*`) | Ergebnisse für das Dashboard | von Pyscript gesetzt (`state.set`) |
| **Dashboard** `finanzen-dashboard` | Oberfläche mit 12 Reitern | HA Dashboards (Storage-Modus) |
| **Eigene Karte** `custom:finanzen-grid-card` | editierbare Tabellen mit Reitern, Filter, Auswahlfeldern | `/config/www/finanzen-grid-card.js` (Ressource `/local/finanzen-grid-card.js?v=1`) |
| **Jinja-Vorlagen** | Darstellung von E&A und Euro-Formatierung | `/config/custom_templates/finanzen*.jinja` |
| **Schlüssel Bankzugang** | RSA-Schlüssel der Enable-Banking-App | `/config/.finanzen_keys/` |

## Warum diese Trennung?

- **Logik getrennt von HA:** Die Module in `/config/finanzen/` kennen Home Assistant nicht. Sie bekommen den Datenbankpfad und liefern Ergebnisse. So lässt sich vieles außerhalb von HA testen.
- **Pyscript ruft nur auf:** Jeder Datenbankzugriff läuft über `task.executor` in einem Hintergrund-Thread, damit HA nicht blockiert. Die Pyscript-Dateien laden das jeweilige Modul per `importlib`.
- **Nach Dateiänderungen:** `pyscript.reload` mit `{"global_ctx": "*"}` ausführen; bei Jinja-Vorlagen zusätzlich `homeassistant.reload_custom_templates`; bei der Karte die Ressourcen-URL (`?v=`) hochzählen und das Browser-Cache leeren.

## Logik-Module (`/config/finanzen/`)

| Datei | Inhalt |
|:--|:--|
| `finanzen_kern.py` | Datenzugriff, Buchungen anlegen/ändern, Planwerte, Salden, Kontostands-Prognose, E&A-Berechnung |
| `finanzen_tag.py` | Tagesvorschau: Serien erkennen, Tagessalden, Freitagssparen, Abgleich manueller Zukunftsbuchungen |
| `finanzen_geplant.py` | geplante/vorgemerkte Umsätze (Tabelle `geplant`, Wiederholungen, Abgleich, Datum ändern) |
| `finanzen_termin.py` | Korrekturen je Termin (Betrag nur diesmal, erledigt, auslassen), verbrauchte Bankumsätze, Ausblenden abgedeckter Serien |
| `finanzen_geplant_kat.py` | automatische Kategorie für geplante Einträge (Regeln, Stichworte) |
| `finanzen_wochen.py` | Wochenbudget und Ist-Abgleich der variablen Ausgaben; dazu die Zeile „persönliches Budget“ (nur Anzeige, nicht im Wochenbudget) |
| `finanzen_kat_neu.py` | sichtbare Kategorien auf Hauptkategorien abbilden (`anzeige_id`, `haupt_id`), Auswahlliste „Weitere“, Händlerregeln |
| `finanzen_pruefen.py` | Umsätze ohne Kategorie, „Geprüft“, „Automatisch“, Kategorie zuordnen |
| `finanzen_umsaetze.py` | Umsatzliste nach Kategorien: Bank- und manuelle Umsätze der letzten 150 Tage plus alles Geplante bis zum Horizont (335 Tage): wiederkehrende Einträge bei jedem Termin, erkannte Serien, Gegenbuchungen; Kategorie ändern (Bank, manuell, geplant) |
| `finanzen_regeln.py` | Kategorisierungsregeln für den Bankimport |
| `finanzen_zuordnung.py` | durchlaufende Umbuchungen (Giro → GK, Hauskonto, Rückstellungen, Sparen) den Plankategorien zuordnen |
| `finanzen_fach.py` | Fach-Tabellen (Rückstellungen, Sammelpositionen) als Ersatz für Untertabellen einer Budget-Tabellenkalkulation; Positionen jahresgenau ausblenden (`bis_jahr`), Auswahlliste der Positionen |
| `finanzen_planspiel.py` | Planspiel (Was wäre, wenn?) auf den Fach-Tabellen: rechnet Änderungen im Speicher mit denselben Regeln wie `finanzen_fach.berechnen` (Wirkung ab Folgemonat, manuelle Planwerte unberührt), Ergebnis als Seiten für die Tabellenkarte; Selbsttest gegen `finanzen_fach` |
| `finanzen_sim.py` | Kontostand-Simulation: Szenarien mit simulierten Umsätzen und Umbuchungen auf aktuelle Stände plus bestehende Planung (nutzt `finanzen_tag.vorschau`, auf 12 Monate verlängert); optionaler Haken für ein eigenes Modul `finanzen_extra.py` |
| `finanzen_automatik.py` | Positionen der Fach-Tabellen, die sich aus Bankumsätzen füllen |
| `finanzen_budget.py` | Jahresbudget zum 15. Oktober, Notizen fürs Budget |
| `finanzen_bank.py` | Bankanbindung über Enable Banking |
| `finanzen_paypal.py` | PayPal-Umsätze, Zahlungsart, Folgebuchungen |
| `finanzen_klarna.py` | Klarna-Historie und neue Käufe/Raten |
| `finanzen_kredit.py` | Kredite: Tilgungsplan, Zinsen und Tilgung je Monat, Restschuld, Prognose, Sondertilgung, Was-wäre-wenn |
| `finanzen_virtuell.py` | virtuelle Konten (Bargeld, Firmenkarte), Kassensturz, manuelle Kategorie-Änderung |
| `finanzen_sicherung.py` | tägliche Sicherung der Datenbank |
| `finanzen_wartung.py` | Kategorien in der Reihenfolge verschieben |
| `finanzen_migration.py` | einmalige Datenbank-Migration (historisch) |

## Pyscript-Dateien (`/config/pyscript/`)

Zu fast jedem Logik-Modul gibt es eine gleichnamige Pyscript-Datei (`finanzen.py`, `finanzen_tag.py`, `finanzen_geplant.py`, `finanzen_wochen.py`, …). Sie enthalten:

- die **Dienste** (`pyscript.finanzen_…`), die das Dashboard aufruft,
- die **Sensoren** (`sensor.finanzen_…`) mit den Ergebnissen,
- die **Auslöser** (Zeitpläne und Reaktion auf `sensor.finanzen_gesamt.berechnet`).

Weitere Dateien: `finanzen_umsaetze.py` (Umsatzliste), `finanzen_wartung.py` (Kategorie-Reihenfolge), `finanzen_sicherung.py`.

## Die wichtigsten Sensoren

| Sensor | Inhalt | Genutzt in |
|:--|:--|:--|
| `sensor.finanzen_gesamt` | Liquidität gesamt; **Attribut `berechnet` ist der zentrale Auslöser** | Übersicht, alle Folge-Sensoren |
| `sensor.finanzen_saldo_<konto>` | Stand je Konto | Übersicht |
| `sensor.finanzen_prognose`, `…_prognose_reihen` | Kontostände 36 Monate voraus | Übersicht (Diagramm) |
| `sensor.finanzen_monat` | Monatsblick (Plan, Ist, Gruppen, Salden) | Übersicht |
| `sensor.finanzen_frei_verfuegbar` | frei verfügbarer Betrag im Monat | Übersicht |
| `sensor.finanzen_ea_2026`, `…_2027` | Zeilen und Kennzahlen der E&A-Tabelle | E&A |
| `sensor.finanzen_buchungen` | letzte Buchungen | Erfassen |
| `sensor.finanzen_tage` | Tagesvorschau je Konto, erkannte Serien | Tage |
| `sensor.finanzen_geplant` | geplante/vorgemerkte Einträge | Tage |
| `sensor.finanzen_wochen` | Wochenbudget und Ist | Wochen |
| `sensor.finanzen_pruefen` | offene Umsätze (Zahl = Anzahl ohne Kategorie) | Prüfen, Übersicht, Bank, Erfassen |
| `sensor.finanzen_umsaetze` | Umsatzliste nach Kategorien | Umsätze |
| `sensor.finanzen_fach` | Fach-Tabellen | Tabellen |
| `sensor.finanzen_planspiel` | Anzahl der Planspiel-Änderungen, Ergebnisseiten (frei verfügbar, Gesamtausgaben, betroffene Tabellen, Änderungen) | Simulator |
| `sensor.finanzen_planspiel_status` | Klartext, was der letzte Befehl bewirkt hat (angelegt, abgelehnt, rückgängig) | Simulator |
| `sensor.finanzen_sim` | Anzahl eingeschalteter Szenarien, Ergebnisseiten (Kontostände, Umsätze, Szenarien) | Simulator |
| `sensor.finanzen_kredit` | Restschuld (Zustand), Kreditdaten, Tilgungspläne, Hinweise | Kredit |
| `sensor.finanzen_notizen` | Notizen fürs Budget | Übersicht |
| `sensor.finanzen_sicherung` | letzte Datensicherung | Übersicht |
| `sensor.finanzen_bank_status` | Status der Bankfreigabe | Bank, Übersicht |
| `sensor.finanzen_paypal`, `sensor.finanzen_klarna` | Zahlungsdienste | Zahlungsdienste |

## Die eigene Tabellenkarte

`custom:finanzen-grid-card` liest eine Liste von **Seiten** aus einem Sensor-Attribut (Attribut `seiten`). Eine Seite hat Titel, Spalten und Zeilen. Fähigkeiten:

- Reiter oder Blätter-Pfeile, optional **Gruppenreiter** (Attribut `grp` der Seite),
- Suchfeld (`filter: true`) über alle Textspalten,
- **Auswahlfelder** in Zellen (z. B. Kategorie ändern), die einen Dienst aufrufen,
- **editierbare Zahlenfelder** (z. B. Wochen-Ist, Plan-Durchschnitte),
- Haken („Gleiche Gegenpartei mit zuordnen“), Aktionsknöpfe mit Bestätigung durch zweimaliges Tippen,
- Vorzeichenfarben, Hinweise, Summenzeile,
- **einheitliche Zahlendarstellung:** Geldbeträge (`eur`, `eur0`, `eurk`) und Prozent (`pct`) immer mit zwei Nachkommastellen; `num` (Anzahlen) ohne erzwungene Nachkommastellen.

### Karte mit Daten per Dienst (`finanzen-grid-card-q`)

Home Assistant speichert Attribute über 16 KB nicht im Verlauf und hält sie trotzdem im Zustandsspeicher. Die drei größten Listen (`sensor.finanzen_umsaetze`, `sensor.finanzen_pruefen`, `sensor.finanzen_fach`; zusammen rund 850 KB) liegen deshalb als JSON in `/config/finanzen/cache/<quelle>.json`. Die Pyscript-Dateien schreiben erst die Cache-Datei (Temp-Datei, dann `os.replace`) und setzen danach den Sensor; sein Attribut `berechnet` ist das Signal „neue Daten“. `custom:finanzen-grid-card-q` (erbt von `finanzen-grid-card`, Option `quelle`) reagiert darauf, ruft `pyscript.finanzen_app_lesen` per WebSocket (`return_response: true`) auf und rendert die Seiten wie die Basiskarte. Laufende Eingaben in Feldern werden nicht überschrieben. Welche Attribute aus dem Cache kommen, steht in `CACHE_FELDER` in `pyscript/finanzen_app.py`.

### Schnittstelle für Handy und App (`finanzen_app.py`)

| Dienst | Zweck |
|:--|:--|
| `pyscript.finanzen_app_uebersicht` | Kontostände, frei verfügbar, offene Umsätze, Bankstatus, letzte Sicherung |
| `pyscript.finanzen_app_katalog` | Konten und Kategorien für Auswahllisten (ohne IBAN) |
| `pyscript.finanzen_app_lesen` | Daten einer freigegebenen Quelle (`monat`, `tage`, `umsaetze`, `fach`, `ea_<Jahr>`, `saldo_<Konto>` …), optional `pfad` oder `schluessel` |
| `pyscript.finanzen_app_buchen` | Umsatz anlegen; idempotent über `eingabe_id` (8 bis 64 Zeichen), Plausibilitätsprüfung von Betrag (bis 100 000 €) und Datum (400 Tage zurück, 31 Tage voraus) |

Alle Dienste liefern `{"ok": true, …}` oder `{"ok": false, "fehler": "…"}`. Fehler kommen bewusst als Antwort und nicht als Ausnahme, weil Pyscript aus einer Ausnahme in einem Dienst mit Rückgabewert nur ein unverständliches HTTP 500 macht. Die Logik steht in `finanzen/finanzen_app.py` (kein Home-Assistant-Bezug); neu angelegt wird nur die Tabelle `app_eingaben`. Über `QUELLEN` in `pyscript/finanzen_app.py` ist festgelegt, welche Sensoren gelesen werden dürfen.

### Statistik (`finanzen_statistik.py`)

Unter dem Ergebnis listet die Karte die Einzelumsätze der Auswahl (`_umsaetze`, neueste zuerst, höchstens 300 Zeilen, Vorzeichen wie das Ergebnis; Verwendungszweck bei Bank-Rohtext auf `remittanceinformation` gekürzt; dazu `notiz` und `bestellnr`, die Nummer ###-#######-####### nur bei Amazon/AMZN im vollständigen Text). Die Stichwortsuche vergleicht Umlaute als Grundbuchstabe und als ae/oe/ue, damit „bäcker“ auch „BAECKER“ findet.

`custom:finanzen-statistik-card` ruft die Dienste `pyscript.finanzen_stat_konten`, `_gegenparteien`, `_haendler`, `_trefferliste`, `_berechnen`, `_umsaetze`, `_speichern`, `_liste`, `_laden`, `_umbenennen` und `_loeschen` per WebSocket (`return_response: true`) auf. Sie laufen wie die App-Schnittstelle mit `supports_response="only"` und antworten mit `{"ok": true, …}` oder `{"ok": false, "fehler": "…"}`. Die Logik steht in `finanzen/finanzen_statistik.py` (kein Home-Assistant-Bezug, getestet in `tests/test_statistik.py`); der Wrapper `pyscript/finanzen_statistik.py` lädt das Modul bei jedem Aufruf neu und führt es über `task.executor` aus. Es gibt keine Sensoren und keine Attribute, nichts landet im Zustandsspeicher oder im Recorder.

Definitionen: Der Durchschnitt ist die Summe geteilt durch die Zahl der Perioden des **ganzen** Zeitraums, leere Perioden zählen mit (Wochen = Tage / 7, Monate nach Tagen gewichtet, Quartale = Monate / 3, Jahre = Monate / 12, Von und Bis einschließlich). Die festen Fenster „laufendes Jahr“ und „12 Monate rollierend“ zeigen Summe sowie Durchschnitt pro Woche und Monat. **Wichtig:** Die Karte zeigt dann unter dem betroffenen Block „Daten erst ab TT.MM.JJJJ“ (Felder `daten_ab` und `daten_luecke` der Antwort von `_berechnen`). Reicht die Umsatzhistorie weniger weit zurück als der Zeitraum (zum Beispiel erst ein Vierteljahr Bankdaten), ist der Durchschnitt des rollierenden Fensters entsprechend niedrig, weil er durch volle zwölf Monate geteilt wird. Ausgaben werden positiv gezeigt, Rückzahlungen mindern sie; überwiegen die Einnahmen, steht der Netto-Betrag mit dem Hinweis „Einnahmen“ da.

### Erweiterungen der Karte

Mehrere kleine Zusatzdateien erweitern die Karte, ohne sie zu verändern. Sie hängen sich nach dem Laden an `_render` und sind jeweils gegen Fehler abgesichert (eine Störung darf die Tabelle nie leer lassen):

| Datei | Wirkung | Aktivierung |
|:--|:--|:--|
| `finanzen-umsatz-sort.js` | Auswahl „Datum: neueste / älteste zuerst“ in der Umsatzliste (Standard: neueste zuerst; die Umsatzliste öffnet mit dem aktuellen Monat) und Filter „Jahr“ / „Monat“ (Mehrfachauswahl) | Kartenoption `datum_sort: true` |
| `finanzen-geplant-datum.js` | 📅-Knopf (Datum), ✎-Knopf (Empfänger-Stichwort), € (Betrag nur diesmal) und ✓ (Termin erledigt) neben ✕ bei geplanten/vorgemerkten Umsätzen, ruft `pyscript.finanzen_geplant_datum` bzw. `pyscript.finanzen_geplant_empfaenger` bzw. `pyscript.finanzen_termin_aktion` auf | Seiten mit Dienst `pyscript.finanzen_geplant_loeschen` und Zeilen mit `datum_iso` |
| `finanzen-fach-sync.js` | Auswahl „Tabelle“ und „Entfernen ab Jahr“ folgen der angezeigten Fach-Tabelle | Karte mit `entity: sensor.finanzen_fach` |
| `finanzen-konto-card.js` | eigene Karte `custom:finanzen-konto-card`: Konto-Kachel mit Aktionsdialog; reicht den Kontofilter an Prüfen/Umsätze weiter und ergänzt die Umsatzliste um die Auswahlen „Konto“ und „Ist / geplant“ | Karte `konto: <Schlüssel>` plus `card:` (Tile-Konfiguration); Konten im Block `KONTEN` der Datei anpassen; Karte mit `konto_filter: true` |
| `finanzen-notiz.js` | Spalte „Notiz“ in Umsätze und Prüfen (hinter dem zweizeiligen Text), Tipp auf eine Zeile öffnet den Notiz-Dialog, Amazon-Link bei Bestellnummern; Suchfeld findet Notizen | Karten mit `entity: sensor.finanzen_umsaetze` / `sensor.finanzen_pruefen`; Dienst `pyscript.finanzen_buchung_notiz`, Sensor `sensor.finanzen_buchung_notizen` |
| `finanzen-ea-sticky.js` / `finanzen-fach-sync.js` (E&A-Links) | Positionen in E&A mit Fach-Tabelle sind Links; sie öffnen den Reiter Tabellen mit Jahr und Tabelle; die E&A-Jahrestabellen sind aufklappbar (Zustand im Browser gemerkt) | Zuordnung aus `sensor.finanzen_fach_ziele` (`pyscript/finanzen_fach_ziele.py`), Markup in `finanzen_tab.jinja` |

Jede Erweiterung ist eine eigene Dashboard-Ressource (`/local/<datei>?v=N`).

`finanzen-mobil-nav.js` ist keine Kartenerweiterung, sondern ein kleiner Shim für das mobile Dashboard: `finanzen-konto-card.js` navigiert fest nach `/finanzen-dashboard/<Ansicht>`; der Shim schreibt solche Ziele auf `/finanzen-mobil/…` um, solange man sich auf dem mobilen Dashboard befindet. Auf dem Desktop-Dashboard bleibt alles unverändert.

### Zahlenformat im gesamten Dashboard

Beträge erscheinen überall mit zwei Nachkommastellen: in der Karte (siehe oben), in den Jinja-Makros (`eur`, `eur2`, `eur0` und `summe0` liefern alle zwei Stellen; neu: `pct` für Prozent), in den Pyscript-Sensoren (Zustand als Text wie `12.30`, damit die Null am Ende nicht verloren geht), in den ApexCharts (`float_precision: 2`, Achse `decimals: 2`) und in den flex-table-card-Spalten (`modify`). Für Template-Sensoren mit eindeutiger ID (Depot) lässt sich die Anzeige im Entity-Register auf zwei Stellen stellen (`display_precision`). Grenze: Numerische *Attribute* (z. B. ein Prozentwert in einer Kachel) formatiert Home Assistant selbst.

Wird sie in mehreren Reitern genutzt (Tage, Wochen, Prüfen, Umsätze, Tabellen, Übersicht), betrifft eine Änderung an der Karte **alle** diese Reiter.
