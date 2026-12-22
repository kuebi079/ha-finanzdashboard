# Finanzen-Dashboard für Home Assistant

Ein selbst gebautes Haushaltsbuch **komplett in Home Assistant**: Konten und Umsätze (optional per PSD2-Schnittstelle über
[Enable Banking](https://enablebanking.com)), Budgetplan, Kontostands-Prognose Tag für Tag, Wochenbudget, Kategorisierung,
Kredit-Rechner – alles lokal in einer SQLite-Datei, ohne Cloud-Abo.

> **Status: Vorlage, kein Produkt.** Das Projekt ist aus dem privaten Haushalt des Autors gewachsen und wurde für die Weitergabe
> anonymisiert. Es ist ein Ausgangspunkt zum Anpassen und Mitgestalten, **keine** Fertiglösung zum Installieren-und-läuft.
> Es gibt keinen Support und keine Gewähr. Es geht um Finanzdaten: Backups machen, Zugangsdaten schützen, Code vor dem Einsatz lesen.

Kein kommerzielles Interesse. Die Idee soll geteilt und gemeinsam weiterentwickelt werden – Issues, Pull Requests und
Ideen sind willkommen.

## So sieht es aus

Alle Bilder zeigen Demo-Daten (erfundene Namen und Beträge).

**Übersicht** – Kontostände, 36-Monats-Prognose, Monatsblick:

![Übersicht](docs/screenshots/01-uebersicht.jpg)

**Konto-Kacheln** – ein Tipp zeigt nur die passenden Aktionen; „Alle Buchungen“ trennt Geplantes und Gebuchtes:

![Konto-Dialog](docs/screenshots/02-konto-dialog.jpg)
![Geplant als Monatsliste](docs/screenshots/03-konto-geplant-monatsliste.jpg)

**Tage** und **Wochenbudget**:

![Tagesvorschau](docs/screenshots/04-tagesvorschau.jpg)
![Wochenbudget](docs/screenshots/05-wochenbudget.jpg)

**Prüfen** und **Umsätze**:

![Prüfen](docs/screenshots/06-pruefen.jpg)
![Umsätze](docs/screenshots/07-umsaetze.jpg)

**Einnahmen & Ausgaben**, **Tabellen** und **Kredit**:

![Einnahmen und Ausgaben](docs/screenshots/08-einnahmen-ausgaben.jpg)
![Tabellen](docs/screenshots/09-tabellen.jpg)
![Kredit](docs/screenshots/10-kredit.jpg)

**Simulator:** Planspiel auf den Tabellen und Kontostand-Simulation:

![Planspiel](docs/screenshots/11-planspiel.jpg)
![Kontostand-Simulation](docs/screenshots/12-kontostand-simulation.jpg)

**Statistik:** Durchschnitte pro Woche/Monat/Quartal/Jahr für eine Auswahl von Gegenparteien, darunter die Einzelumsätze:

![Statistik](docs/screenshots/13-statistik.jpg)

## Was es kann

| Reiter | Inhalt |
|:--|:--|
| **Übersicht** | Kontostände als Kacheln (Tipp öffnet einen Aktionsdialog je Konto: Tagesvorschau, Prüfen, „Alle Buchungen“ als Geplant/Ist, Umsatz erfassen/vormerken, Kontostand/Kassensturz), Liquidität, Monatsblick (Plan/Ist), Aufteilung nach Gruppen, 36-Monats-Prognose, Notizen fürs nächste Budget, Datensicherung |
| **Tage** | Kontostand Tag für Tag (30 Tage zurück, 120 voraus), erkannte wiederkehrende Zahlungen, geplante/vorgemerkte Umsätze (Datum nachträglich änderbar 📅, einzelner Termin: Betrag € oder erledigt ✓) |
| **Erfassen** | eine Maske für alles (Girokonto/Gemeinschaftskonto: Vormerkung, Bargeld/Karten: direkte Buchung, auf Wunsch wiederkehrend), Planwert korrigieren, Kontostand setzen, Kassensturz (Bargeld), Kategorien anlegen/ändern |
| **Wochen** | Wochenbudget der variablen Ausgaben gegen das Ist |
| **Prüfen** | Umsätze ohne Kategorie (Auswahl direkt in der Zeile), „Gleiche Gegenpartei mit zuordnen“, lernende Regeln |
| **Umsätze** | durchsuchbare Umsatzliste mit Bank- und manuellen Umsätzen (150 Tage zurück) **und** allem Geplanten bis Ende des Planungshorizonts (wiederkehrende Einträge bei jedem Termin, erkannte Serien, Gegenbuchungen); Sortierung nach Datum, Kategorie nachträglich ändern; Überweisungen zwischen eigenen Konten werden als „→ Konto“ erkannt |
| **Statistik** | Auswertung echter Umsätze nach Gegenpartei: Auswahl per Suche (Mehrfachauswahl, mit Schalter „kombinieren“) und Stichwort, Konten wählbar (Standard: Girokonto), Zeitraum Von–Bis, Summe und Durchschnitt pro Woche, Monat, Quartal und Jahr; dazu laufendes Jahr und 12 Monate rollierend. Die Einzelumsätze der Auswahl stehen darunter (Desktop ausgeklappt, Handy eingeklappt), mit Notiz und – bei Amazon – Link zur Bestellung. Auswahlen lassen sich unter einem Namen speichern und rechnen beim Laden mit den neuesten Umsätzen. Umbuchungen zählen nie mit, Rückzahlungen mindern die Ausgaben |
| **E&A** | Einnahmen-/Ausgaben-Plan je Jahr (Tabelle Monat × Kategorie); Planwerte antippen und ändern, Zeilen entfernen und hinzufügen (`finanzen-ea-card.js`) |
| **Tabellen** | Rückstellungs- und Sammeltabellen, aus denen der Plan entsteht; Positionen per Dropdown hinzufügen/entfernen (jahresgenau: „ab Jahr X“, frühere Jahre behalten sie samt Werten) |
| **Simulator** | Planspiel auf den Fach-Tabellen: Tabelle → Position → Aktion (Betrag ändern/erhöhen, Position hinzufügen/entfernen, Ø setzen) → Monat → Gilt (nur dieser Monat / bis Jahresende / dauerhaft) → Betrag. Ergebnis: frei verfügbar je Monat (auch pro Woche und zum Vormonat), Gesamtausgaben (umgekehrter Blick), betroffene Tabellen, Liste der Änderungen; einzeln oder komplett rückgängig. Verändert keine echten Daten. Darunter die **Kontostand-Simulation**: simulierte Umsätze und Umbuchungen (einmalig oder wiederkehrend) in ein- und ausschaltbaren Szenarien, Stand je Konto ohne und mit Simulation, tiefster Stand mit Datum. Die noch nicht verplanten variablen Budgets aus E&A gehen dabei vom Girokonto ab; ein Regler stellt ein, mit wie viel Prozent des Plans gerechnet wird |
| **Kredit** | Restschuld, Zinsen/Tilgung je Monat, Laufzeitende, Sondertilgung, „Was wäre, wenn ich X mehr tilge?“ |
| **Zahlungsdienste** | PayPal-Umsätze (Zahlung in 30 Tagen/Ratenkauf), Klarna-Raten → Vorschau auf dem Girokonto |
| **Bank** | Status und Erneuerung der Bankfreigabe |

Auch am Handy nutzbar: In den Tabellen und in E&A bleibt die erste Spalte stehen, nur die Monate scrollen (`finanzen-ea-sticky.js`, weil der Markdown-Renderer von HA Inline-Styles entfernt).

### Mobiles Dashboard (`finanzen-mobil`)

Zusätzlich gibt es ein rein mobiles Dashboard für Handy und Tablet (`dashboard/finanzen-mobil.yaml`, URL `finanzen-mobil`) mit denselben Funktionen. Es ist einspaltig, die Reiter sind so gebaut, dass man nur nach oben und unten scrollt: Übersicht, Erfassen, Prüfen, Umsätze, Wochen, Tage und „Mehr“. Von „Mehr“ aus erreichst du Simulator, E&A, Tabellen, Kredit, Zahlungsdienste, Bank und Statistik als Unterseiten mit Zurück-Pfeil. Breite Tabellen (E&A, Tagesvorschau) bleiben breit und scrollen seitlich. Die Konto-Kacheln führen über `finanzen-mobil-nav.js` auf das mobile Dashboard statt auf das Desktop-Dashboard.

<p>
<img src="docs/screenshots/m1-uebersicht.png" width="240" alt="Übersicht am Handy" title="Übersicht">
<img src="docs/screenshots/m2-erfassen.png" width="240" alt="Erfassen am Handy" title="Erfassen">
<img src="docs/screenshots/m3-pruefen.png" width="240" alt="Prüfen am Handy" title="Prüfen">
<img src="docs/screenshots/m4-wochenbudget.png" width="240" alt="Wochenbudget am Handy" title="Wochenbudget">
<img src="docs/screenshots/m5-tagesvorschau.png" width="240" alt="Tagesvorschau am Handy" title="Tagesvorschau">
<img src="docs/screenshots/m6-simulator.png" width="240" alt="Simulator am Handy" title="Simulator">
<img src="docs/screenshots/m7-einnahmen-ausgaben.png" width="240" alt="Einnahmen und Ausgaben am Handy" title="Einnahmen und Ausgaben">
</p>

### Schnittstelle für Handy und spätere App

`pyscript/finanzen_app.py` stellt Dienste **mit Rückgabewert** bereit (`pyscript.finanzen_app_uebersicht`, `…_katalog`, `…_lesen`, `…_buchen`). Antwort immer `{"ok": true, …}` oder `{"ok": false, "fehler": "…"}`. `finanzen_app_buchen` ist idempotent über eine vom Gerät erzeugte `eingabe_id` (Tabelle `app_eingaben`): ein doppelt gesendeter Umsatz wird nur einmal gebucht. Aufruf per REST (`POST /api/services/pyscript/<dienst>?return_response`) oder WebSocket (`call_service` mit `return_response: true`). Die großen Listen (Umsätze, Prüfen, Tabellen) liegen nicht mehr als Sensor-Attribut im Zustandsspeicher, sondern als JSON-Cache unter `/config/finanzen/cache/`; die Karte `finanzen-grid-card-q` holt sie über `finanzen_app_lesen`. Das spart rund 850 KB im Zustandsspeicher.

Grundidee: **Plan** (Budget) und **Ist** (echte Buchungen) werden getrennt geführt und gegeneinander gelegt. Geplantes ist nur
Vorschau und verschwindet von selbst, sobald der echte Bankumsatz da ist. Details: [`docs/`](docs).

## Aufbau

```
config/
  finanzen/        reine Python-Module (Logik, SQLite) – kennen Home Assistant nicht, lassen sich außerhalb testen
  pyscript/        verbinden die Logik mit HA: Dienste, Sensoren, Zeitpläne
  packages/        Hilfsfelder (input_*) für die Eingabemasken
  custom_templates/ Jinja-Makros (Euro-Format, E&A-Tabelle)
  www/             eigene Dashboard-Karte finanzen-grid-card.js (editierbare Tabellen mit Reitern) plus kleine Erweiterungen
                   (finanzen-umsatz-sort.js, finanzen-geplant-datum.js, finanzen-fach-sync.js, finanzen-konto-card.js, finanzen-ea-sticky.js, finanzen-notiz.js), finanzen-grid-card-q.js (Karte mit Daten per Dienst),
                   finanzen-mobil-nav.js (Navigation im mobilen Dashboard), finanzen-statistik-card.js (Statistik), finanzen-ea-card.js (E&A bearbeiten), finanzen-haendler-card.js (Händler-Vorschläge im Reiter Erfassen)
dashboard/         Desktop-Dashboard als YAML (erzeugt von tools/dashboard_bauen.py) und mobiles Dashboard (finanzen-mobil.yaml)
tools/             Demo-/Leer-Datenbank erzeugen, Dashboard erzeugen
docs/              Architektur, Datenmodell, Abhängigkeiten zwischen den Reitern
```

## Voraussetzungen

- Home Assistant (entwickelt auf HAOS 2026.10)
- [Pyscript](https://github.com/custom-components/pyscript) (HACS), mit aktivierter Option *Allow All Imports*
- HACS-Karten: [apexcharts-card](https://github.com/RomRider/apexcharts-card), [flex-table-card](https://github.com/custom-cards/flex-table-card)
- Für die Bankanbindung zusätzlich: ein **eigenes** Konto bei Enable Banking (siehe unten)
- Zum Erzeugen der Datenbank/des Dashboards: Python 3 mit `pyyaml` auf einem beliebigen Rechner

## Wichtig zur Bankanbindung (bitte vor allem anderen lesen)

Die Bankanbindung ist optional – Umsätze lassen sich auch von Hand erfassen. Wer sie nutzen will:

1. **Prüfe zuerst, ob deine Bank bei Enable Banking unterstützt wird.** Die Liste steht in der Enable-Banking-Dokumentation bzw.
   im Control Panel (oder per `GET /aspsps?country=DE`). Ohne Unterstützung deiner Bank funktioniert der Abruf nicht.
   Getestet ist **ING Deutschland**; andere Banken sind ungetestet und brauchen eventuell Anpassungen
   (Name in `BANK_NAME`, andere Felder in den Antworten).
2. **Die Länge der Freigabe („Consent“) bestimmt die Bank**, nicht dieses Projekt. PSD2 erlaubt bis zu **180 Tage**, die
   Banken vergeben aber oft weniger – **die ING z. B. 90 Tage**. Danach musst du die Freigabe im Reiter *Bank* erneuern
   (Link öffnen, bei der Bank bestätigen, Adresse einfügen; dauert eine Minute). Das Dashboard liest den Maximalwert der
   Bank aus und erinnert 14 Tage vor Ablauf per Benachrichtigung.
3. **Jeder braucht seinen eigenen Enable-Banking-Zugang** (Registrierung, App mit eigenem RSA-Schlüssel). Die Produktivnutzung ist
   nach unserem Stand auf die private Nutzung des eigenen Kontos beschränkt – es gibt keinen gemeinsamen Zugang und keine
   Weitergabe von Schlüsseln. Lies die aktuellen Bedingungen von Enable Banking selbst.
4. Im „Restricted Mode“ musst du deine Konten zuerst im Control Panel verknüpfen, sonst ist die Kontoliste leer.
5. Abruf: 2× täglich (PSD2 erlaubt höchstens 4 automatische Abrufe pro Tag und Konto). Die Bank liefert höchstens
   die letzten 90 Tage Umsätze; ältere Umsätze müssen manuell nachgetragen werden.
6. Die **Gegen-IBAN** liefert die ING nur bei ausgehenden Überweisungen. Eingänge unter eigenem Namen werden deshalb über
   Betrag und Datum mit dem Ausgang des anderen Kontos gepaart (nur, wenn genau ein Konto passt).

Der private Schlüssel gehört nach `/config/.finanzen_keys/` und **niemals** in ein Repository oder eine Sicherung, die du teilst.

## Installation (Kurzfassung)

1. Dateien kopieren:
   - `config/finanzen/*` → `/config/finanzen/`
   - `config/pyscript/*` → `/config/pyscript/`
   - `config/packages/finanzen_helpers.yaml` → `/config/packages/`
   - `config/custom_templates/*` → `/config/custom_templates/`
   - `config/www/*.js` → `/config/www/`
2. `configuration.example.yaml` lesen: Packages aktivieren, Recorder-Ausschlüsse ergänzen, Pyscript einrichten,
   die Ressourcen `/local/finanzen-grid-card.js?v=1`, `finanzen-grid-card-q.js`, `finanzen-umsatz-sort.js`, `finanzen-geplant-datum.js`, `finanzen-fach-sync.js`, `finanzen-konto-card.js`, `finanzen-ea-sticky.js`, `finanzen-notiz.js`, `finanzen-klapp-card.js`, `finanzen-statistik-card.js`, `finanzen-ea-card.js` und `finanzen-haendler-card.js` (für das mobile Dashboard zusätzlich `finanzen-mobil-nav.js`)
   (alle als JavaScript-Modul) eintragen. Home Assistant neu starten. Nach Änderungen an einer JS-Datei die Versionsnummer erhöhen und hart neu laden (Strg+F5).
3. **Konten und Kategorien festlegen:** `tools/demo_db.py` öffnen und die Listen `KONTEN` und `KATEGORIEN` an dein Budget anpassen,
   dann `python3 tools/demo_db.py finanzen.db --leer` ausführen. (Zum Ausprobieren ohne `--leer`: erzeugt erfundene Umsätze.)
   Die Datei danach nach `/config/finanzen/finanzen.db` legen.
4. **Persönliche Werte eintragen** (alle mit `ANPASSEN` markiert):
   - `finanzen/finanzen_bank.py`: `APP_ID`, `BANK_NAME`, `ZUORDNUNG` (letzte 4 IBAN-Stellen → Konto-ID), `EIGENE_KONTEN_SEED`, `EIGENER_NAME`
   - `finanzen/finanzen_pruefen.py` und `finanzen/finanzen_tag.py`: `EIGENER_NAME` (gleiches Muster)
   - `finanzen/finanzen_zuordnung.py`: `EIGENE`, `PARTNER`, `REGELN`
   - `finanzen/finanzen_virtuell.py`: `STANDARD_REGELN` (Kategorisierung nach Gegenpartei)
   - `pyscript/finanzen_sicherung.py`, `pyscript/finanzen_budget.py`: `NOTIFY` (dein `notify`-Dienst)
5. Dashboard anlegen: Dashboards → Dashboard hinzufügen (URL `finanzen-dashboard`) → Rohkonfigurationseditor → Inhalt von
   `dashboard/finanzen-dashboard.yaml` einfügen. Konten-IDs/Namen vorher in `tools/dashboard_bauen.py` anpassen und neu erzeugen.
   Optional das mobile Dashboard: zweites Dashboard mit URL `finanzen-mobil`, Inhalt von `dashboard/finanzen-mobil.yaml` (Konten-IDs/Namen dort direkt anpassen).
6. In Home Assistant `pyscript.reload` ausführen, dann den Dienst `pyscript.finanzen_aktualisieren`.
7. Bank (optional): Enable-Banking-App anlegen, `.pem` nach `/config/.finanzen_keys/`, im Reiter *Bank* die Freigabe starten.

## Bekannte Grenzen

- Sehr „handgemacht“: viele Annahmen des Autors (Gemeinschaftskonto, Rückstellungs-Konten, Umlagen) stecken noch im Code.
  Die Anonymisierung hat die Namen entfernt, nicht die Denkweise. Anpassungen an eigene Verhältnisse sind nötig.
- Texte und Oberfläche sind deutsch, Beträge in Euro.
- Aktien/Depot-Reiter des Autors sind bewusst **nicht** enthalten.
- Fach-Tabellen werden über `finanzen/fach_seed.json` angelegt (Beispiel liegt bei); eine Oberfläche zum Anlegen **neuer Tabellen** fehlt. Positionen innerhalb einer Tabelle lassen sich dagegen im Reiter *Tabellen* hinzufügen und entfernen.
- Die Auswahl „Tabelle“ (`input_select.finanzen_fach_tabelle`) wird von Pyscript aus den vorhandenen Fach-Tabellen gefüllt.
- Handy: Dafür gibt es das mobile Dashboard `finanzen-mobil`. Es wird nicht von `tools/dashboard_bauen.py` erzeugt, sondern liegt als fertige YAML-Datei bei und muss bei Konten-Änderungen von Hand angepasst werden. Breite Tabellen (E&A, Tagesvorschau) bleiben auch dort breit.
- Die Sensoren `tage`, `konto_plan`, `kredit`, `wochen`, `ea_*` u. a. tragen weiterhin große Attribute (zusammen rund 0,3 MB); sie sind per Recorder-Ausschluss vom Verlauf ausgenommen. Nur Umsätze, Prüfen und Tabellen liegen im JSON-Cache.
- Wiederherstellung aus Backup ist nicht automatisiert getestet.
- Kein Mehrbenutzerbetrieb, keine Rechteverwaltung: Wer das Dashboard sieht, sieht alle Daten.

## Datenschutz und Sicherheit

- Alle Daten bleiben in `/config/finanzen/finanzen.db` auf deinem Home Assistant. Die Datenbank und der Schlüsselordner gehören **nicht** in öffentliche Repos (`.gitignore` ist vorbereitet).
- Sensor-Attribute (Umsatzlisten) liegen im HA-Zustandsspeicher und sind für jeden mit Dashboard-Zugriff lesbar. Die Recorder-Ausschlüsse verhindern, dass sie in der HA-Historie landen.
- Die nächtliche Sicherung (`finanzen_sicherung.py`) legt Kopien an den in `ZIELE` genannten Orten ab – bitte prüfen und anpassen.

## Ähnliche Projekte

Dieses Projekt ist kein Ersatz für alles davon, die Ansätze sind verschieden – ein Blick lohnt sich:

- [Patafoin/ha-my-bank](https://github.com/Patafoin/ha-my-bank) („My Bank“) – HA-Integration mit selbst gehostetem Finanz-Backend, [Patafoin/my-bank-api](https://github.com/Patafoin/my-bank-api)
- [lumeou/enablebanking](https://github.com/lumeou/enablebanking) – Enable Banking als HA-Integration mit lokaler SQLite und Kategorien-Regeln ([Forenthread](https://community.home-assistant.io/t/enable-banking-integration-local-first-bank-balances-transactions-categorization-auditing/1028161))
- [koch-r-de/ha-finanzverwaltung](https://github.com/koch-r-de/ha-finanzverwaltung) („Private Finanzverwaltung“) – deutsches HA-Add-on mit Konten, Budgets, Darlehen und Tilgungsplan, ohne Bankanbindung
- [SurfHost/ha-enablebanking](https://github.com/SurfHost/ha-enablebanking) und [rogierlommers/ha-enable-banking](https://github.com/rogierlommers/ha-enable-banking) – weitere Enable-Banking-Integrationen für Kontostände
- [Actual Budget](https://actualbudget.org) und [Firefly III](https://www.firefly-iii.org) – eigenständige, selbst gehostete Haushaltsbuch-Anwendungen mit größerem Funktionsumfang

## Mitmachen

Ideen, Fehler, Anpassungen für andere Banken, weniger hartkodierte Annahmen, Übersetzungen, bessere Demo-Daten und
Screenshots: gern als Issue oder Pull Request. Bitte **nie echte Finanzdaten** in Issues oder Pull Requests posten.

Lizenz: [MIT](LICENSE)
