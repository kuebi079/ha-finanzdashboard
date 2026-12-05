# Forenbeitrag (simon42 community → „Share your Projects“)

**Titel:** Finanzen-Dashboard in Home Assistant – Haushaltsbuch mit Bankanbindung, Prognose und Wochenbudget (Vorlage zum Mitgestalten)

---

Hallo zusammen,

ich habe mir in den letzten Monaten ein Haushaltsbuch komplett in Home Assistant gebaut, weil ich eine kostenpflichtige Finanz-App ersetzen wollte – und möchte die Idee gern mit euch teilen. Ich habe **kein kommerzielles Interesse** (das macht in der Open-Source-Welt auch wenig Sinn). Mir geht es darum, dass wir die Idee gemeinsam weiterdenken und verbessern können.

## Was ist das?

Ein Dashboard mit SQLite-Datenbank und Pyscript, alles lokal, keine Cloud, kein Abo:

- **Konten & Umsätze** – optional automatisch per PSD2 über [Enable Banking](https://enablebanking.com), sonst von Hand
- **Budgetplan vs. echte Umsätze** (Einnahmen & Ausgaben je Monat und Kategorie)
- **Kontostand Tag für Tag in die Zukunft**: wiederkehrende Zahlungen werden aus den Umsätzen erkannt, dazu geplante/vorgemerkte Überweisungen
- **Wochenbudget** für die variablen Ausgaben (Lebensmittel, Drogerie, Freizeit …)
- **Kategorisierung**: Regeln, „Gleiche Gegenpartei mit zuordnen“, Überweisungen zwischen den eigenen Konten werden als „→ Konto“ erkannt
- **Kredit-Reiter**: Restschuld, Zinsen/Tilgung, Laufzeitende, Sondertilgung und „Was wäre, wenn ich 50 € mehr tilge?“
- PayPal- und Klarna-Käufe als Vorschau auf dem Girokonto
- eigene Tabellenkarte (`finanzen-grid-card`) mit Reitern, Suche und editierbaren Zellen
- **Umsatzliste mit Blick nach vorn:** auch alles Geplante (Serien, Vormerkungen, Gegenbuchungen) bis rund ein Jahr voraus, nach Datum sortierbar
- fast alles nachträglich **über das Dashboard änderbar** (Datum geplanter Umsätze, Positionen der Rückstellungs-Tabellen mit Dropdown und jahresgenauem Entfernen) – ohne YAML und ohne KI
- **Planspiel „Was wäre, wenn?“** (neuer Reiter Simulator): in den Fach-Tabellen Positionen ändern, hinzufügen oder entfernen (einen Monat, bis Jahresende oder dauerhaft) und sofort sehen, wie viel pro Monat und pro Woche frei bleibt und wie sich die Gesamtausgaben ändern. Verändert keine echten Daten, jede Änderung ist einzeln oder komplett rückgängig. Die variablen Budgets aus dem Plan werden dabei vom Girokonto abgezogen; weil Planwerte nur Richtwerte sind, gibt es den Regler „Alltagsausgaben in %“. Dazu eine **Kontostand-Simulation** („Was passiert mit meinen Konten, wenn ich im März 2.000 € für ein Auto umbuche?“) mit Szenarien zum Ein- und Ausschalten
- **Eine Erfassungsmaske für alles:** je nach Konto wird vorgemerkt (z. B. Girokonto) oder direkt gebucht (Bargeld, Karte ohne Bankanbindung); das Feld „Händler / Notiz“ schlägt bekannte Händler aus den Bankumsätzen vor
- **Umsätze aufteilen:** einen Bankumsatz nachträglich in Teile mit eigener Kategorie zerlegen (80,00 € Supermarkt = 20,00 € Lebensmittel + 60,00 € Bargeld), der Bankumsatz selbst bleibt unverändert
- **E&A direkt bearbeiten:** Planwert antippen und ändern (ein Monat oder bis Dezember), Zeilen anlegen und entfernen; Ist-Werte und vergangene Monate sind gesperrt
- **Bargeld und Kreditkarte:** Bei „Bargeld vom Girokonto“ wird die Abhebung gleich mit vorgemerkt; den von Hand gepflegten Kartenstand kann das Dashboard bei der Abrechnung automatisch ausgleichen (muss in einer Python-Datei eingerichtet werden)
- **Notiz je Buchung:** Tipp auf eine Zeile in Umsätze oder Prüfen öffnet einen Dialog (z. B. was gekauft wurde, bei Amazon-Buchungen mit Link zur Bestellung); das Suchfeld findet auch Notizen
- **Abgleich mit Empfänger-Stichwort:** Für Zahlungen mit schwankendem Betrag (Strom, Handy …) setzt du an der Vormerkung ein Stichwort; dann gilt der Bankumsatz dieses Empfängers als Gegenstück, der Planbetrag bleibt fest
- **Konto-Kacheln mit Aktionsdialog:** Tipp auf ein Konto öffnet nur die Aktionen, die dort möglich sind (Tagesvorschau, zu prüfende Buchungen, „Alle Buchungen“ als Geplant | Ist, Umsatz erfassen/vormerken, Kontostand/Kassensturz)
- **Eigenes mobiles Dashboard** (`finanzen-mobil`) für Handy und Tablet mit allen Funktionen: einspaltig, nur nach oben/unten scrollen, Unterseiten über „Mehr“. Breite Tabellen (E&A, Tagesvorschau) bleiben breit und scrollen seitlich
- **Statistik-Reiter:** echte Umsätze nach Gegenpartei auswerten – Auswahl per Suche (Mehrfachauswahl) oder Stichwort (Umlaute egal: „bäcker“ findet „BAECKER“), Konten wählbar (Standard: Girokonto). Ergebnis: Summe und Durchschnitt pro Woche/Monat/Quartal/Jahr über einen frei wählbaren Zeitraum, dazu laufendes Jahr und 12 Monate rollierend. Darunter stehen die **Einzelumsätze** der Auswahl (Desktop ausgeklappt, Handy eingeklappt, mit Notiz und Link zur Amazon-Bestellung), und ein Hinweis „Daten erst ab …“ warnt, wenn die Historie später beginnt als der Zeitraum (dann wäre der Durchschnitt zu niedrig). Auswahlen lassen sich unter einem Namen speichern („Bäcker“, „Amazon“) und rechnen beim Öffnen mit den neuesten Umsätzen. Umbuchungen zählen nie mit, Rückzahlungen mindern die Ausgaben
- **Schnittstelle für eine spätere App:** Dienste mit Rückgabewert (Übersicht, Katalog, Daten lesen, Umsatz buchen – idempotent über eine Geräte-ID, damit nichts doppelt gebucht wird); die großen Listen liegen als JSON-Cache statt in Sensor-Attributen (rund 850 KB weniger im Zustandsspeicher)
- Beträge überall einheitlich mit zwei Nachkommastellen (auch in den Diagrammen, deutsches Zahlenformat)
- nächtliche Datensicherung

Das Grundprinzip: Plan und Ist getrennt führen; Geplantes ist reine Vorschau und verschwindet von selbst, sobald der echte Bankumsatz da ist.

## So sieht es aus

Alle Bilder zeigen Demo-Daten (erfundene Namen und Beträge, keine echten Daten).

**Übersicht:** Kontostände, Prognose über 36 Monate und der Monatsblick mit Plan und Ist.

[Screenshot 01-uebersicht.jpg]

**Konto-Kacheln:** Ein Tipp auf die Kachel zeigt nur die passenden Aktionen. „Alle Buchungen“ trennt Geplantes (Monatsliste mit Kontostand je Monatsende) und Gebuchtes.

[Screenshot 02-konto-dialog.jpg]

[Screenshot 03-konto-geplant-monatsliste.jpg]

**Tage:** Kontostand Tag für Tag, dazu erkannte wiederkehrende Zahlungen.

[Screenshot 04-tagesvorschau.jpg]

**Wochenbudget** für die variablen Ausgaben (Lebensmittel, Freizeit, Restaurants, Drogerie):

[Screenshot 05-wochenbudget.jpg]

**Prüfen und Umsätze:** Kategorie direkt in der Zeile wählen, optional für alle Umsätze derselben Gegenpartei. Die Umsatzliste zeigt auch Geplantes bis rund ein Jahr voraus und lässt sich nach Datum sortieren.

[Screenshot 06-pruefen.jpg]

[Screenshot 07-umsaetze.jpg]

**Einnahmen & Ausgaben** je Monat und Kategorie sowie die Rückstellungstabellen, aus denen der Plan entsteht (Positionen per Dropdown hinzufügen/entfernen, jahresgenau):

[Screenshot 08-einnahmen-ausgaben.jpg]

[Screenshot 09-tabellen.jpg]

**Planspiel:** Tabelle, Position, Aktion, Monat, Betrag – das Ergebnis (frei verfügbar je Monat, Gesamtausgaben) steht sofort daneben; ohne Spuren in den echten Daten.

[Screenshot 11-planspiel.jpg]

**Kontostand-Simulation:** Szenario „Urlaub“ mit einer Ausgabe und einer Umbuchung – die Tabelle zeigt je Konto den Stand ohne und mit Simulation und den tiefsten Stand mit Datum:

[Screenshot 12-kontostand-simulation.jpg]

**Statistik:** Summe und Durchschnitte pro Woche, Monat, Quartal und Jahr für eine Auswahl von Gegenparteien (hier „Drogerie Muster“). Darunter stehen die Einzelumsätze, und der orange Hinweis warnt, wenn die Historie später beginnt als das Fenster:

[Screenshot 13-statistik.jpg]

**Kredit:** Restschuld, Zinsen und Tilgung je Monat, Laufzeitende, Sondertilgung:

[Screenshot 10-kredit.jpg]

**Am Handy** (eigenes mobiles Dashboard): Übersicht, Erfassen, Prüfen, Wochenbudget, Tagesvorschau, Simulator und E&A:

[Handy-Screenshots m1-uebersicht.png bis m7-einnahmen-ausgaben.png]

## Wichtig zur Bankanbindung

Bitte vorher lesen, bevor ihr loslegt:

1. **Zuerst prüfen, ob eure Bank bei Enable Banking teilnimmt/unterstützt wird.** Ohne das funktioniert der Abruf nicht. Getestet ist **ING Deutschland**; andere Banken sind ungetestet.
2. **Wie lange eine Freigabe („Consent“) gilt, bestimmt die Bank.** PSD2 erlaubt bis zu 180 Tage, die ING vergibt 90 Tage. Das Dashboard liest den Wert der Bank aus und erinnert vor Ablauf; erneuern dauert etwa eine Minute.
3. **Jeder braucht seinen eigenen Enable-Banking-Zugang** mit eigenem Schlüssel (nach meinem Stand ist die Produktivnutzung auf die private Nutzung der eigenen Konten beschränkt – bitte die aktuellen Bedingungen selbst lesen).
4. Abruf 2× täglich (PSD2: max. 4 pro Tag), die Bank liefert höchstens 90 Tage Historie.

## Ehrlicher Stand

Das ist **eine Vorlage, kein fertiges Produkt**. Es ist aus meinem privaten Haushalt gewachsen und wurde für die Weitergabe anonymisiert. Einiges ist noch sehr auf meine Situation zugeschnitten (Gemeinschaftskonto, Rückstellungs-Konten, Umlagen), die Einrichtung ist Handarbeit (Konten/Kategorien in einer Python-Liste, Dashboard als YAML). Es gibt keinen Support und keine Gewähr – es geht um Finanzdaten, bitte Backups machen und den Code vor dem Einsatz lesen. Aktien/Depot habe ich bewusst weggelassen.

## Wo gibt es das?

GitHub: https://github.com/kuebi079/ha-finanzdashboard – MIT-Lizenz, mit README, Architektur-Doku, Skript für eine Demo-Datenbank und Dashboard-YAML.

## Was ich mir von euch wünsche

- Ideen und Kritik: Was fehlt, was würdet ihr anders lösen?
- Erfahrungen mit **anderen Banken** bei Enable Banking
- Hilfe, die hartkodierten Annahmen in konfigurierbare Einstellungen zu verwandeln (Konfigurations-Assistent statt Python-Listen)
- Verbesserungen an Kategorisierung, Prognose, Oberfläche und Demo-Daten
- Hinweise auf ähnliche Projekte (ich kenne u. a. *My Bank* (Patafoin/ha-my-bank), *lumeou/enablebanking*, *koch-r-de/ha-finanzverwaltung*, *SurfHost/ha-enablebanking*, *rogierlommers/ha-enable-banking* sowie Actual Budget und Firefly III als eigenständige Haushaltsbuch-Apps) – vielleicht lässt sich zusammenlegen, was schon gut ist

Danke fürs Lesen – und wenn ihr es ausprobiert: **bitte niemals echte Finanzdaten in Issues oder Posts zeigen**.
