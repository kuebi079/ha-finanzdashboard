# Abhängigkeiten zwischen den Reitern

Diese Seite beantwortet: **Wenn ich in Reiter A etwas ändere, wo ändert sich dadurch noch etwas?**

## Datenfluss in einem Bild

```
 Bank (Enable Banking)  ─┐
 PayPal      ─┤                         ┌─► Übersicht (Salden, Monatsblick, Prognose, Gruppen)
 Klarna      ─┼─► buchungen / salden ───┼─► Tage (Rückrechnung, Anker-Saldo)
 Erfassen    ─┘        ▲   │             ├─► Wochen (Ist der variablen Kategorien)
 (manuelle Buchung)    │   │             ├─► Umsätze, Prüfen (Listen)
                       │   └─ Kategorie ─┴─► E&A bleibt Plan (Ist nur im Monatsblick/Wochen)
 Prüfen / Umsätze ─────┘ (Kategorie ändern)

 Erfassen (Planwert) ─► plan ─► E&A, Übersicht (Monatsblick, Prognose), Wochen (Wochenplan)
 Tabellen (Fach)  ───► plan ─► E&A, Übersicht, Wochen
 Tage (Geplant)   ───► geplant ─► Tage (Vorschau), Umsätze (Liste) – nicht E&A
 Tage (Serien)    ───► serien  ─► Tage (Vorschau)
 Erfassen (Kontostand) ─► salden ─► Übersicht, Tage (Anker), Prognose
 Girokonto: Rate in Kategorie „Ratenkredit Tilgung“ ─► Kredit (Ist, Zinsen berechnet)
 Kredit (Monat nachtragen, Sondertilgung) ─► kredit_ist ─► Kredit
```

## Matrix: Aktion → Auswirkung

| Aktion (Reiter) | Beeinflusst | Wie |
|:--|:--|:--|
| **Simulator**: Änderung eintragen / rückgängig | nur Simulator | liest Fach-Tabellen und Plan, schreibt ausschließlich `planspiel_eintrag`; neu gerechnet nach jeder Änderung und wenn sich `sensor.finanzen_fach` / `sensor.finanzen_gesamt` ändern |
| **Simulator**: Kontostand simulieren / Szenario ein- oder ausschalten | nur Simulator | liest Kontostände, Serien und geplante Umsätze (Tagesvorschau), schreibt ausschließlich `sim_*`; neu gerechnet nach jeder Änderung, nachts und wenn sich `sensor.finanzen_gesamt` ändert |
| **Bank**: Abruf / Freigabe | alle | neue Buchungen und Salden → Kette (siehe *Automatik und Zeitpläne*) |
| **Erfassen**: Umsatz (Girokonto, Gemeinschaftskonto, Extra-Konten mit Gegenkonto) | Tage, Umsätze | wird **vorgemerkt** (Tabelle `geplant`): mindert den Stand der Tagesvorschau sofort, verschwindet bei Bankumsatz, zählt **nie** in E&A |
| **Erfassen**: Umsatz (Bargeld, Karten ohne Bankanbindung) | Übersicht, Tage, Wochen, Umsätze | echte manuelle Buchung; zählt im Monats-Ist und, wenn die Kategorie *variabel* ist, im Wochen-Ist. Zukunftsbuchungen erscheinen in Tage und verschwinden bei Bankumsatz. Wiederholung nicht möglich |
| **Erfassen**: Planwert korrigieren | E&A, Übersicht, Wochen | `plan` ändert sich; Wochenplan = Monatsplan / 4,33; Prognose rechnet neu |
| **Erfassen**: Kontostand setzen | Übersicht, Tage | Startwert für Prognose und Rückrechnung; nach Bank-Sync kommen die Stände automatisch |
| **Erfassen**: Kassensturz | Übersicht, Wochen | Differenz wird als Buchung auf Bargeld/Firmenkarte gebucht |
| **Erfassen**: Kategorie ändern / anlegen | Prüfen, Umsätze, Wochen, Übersicht (Gruppen); „Regel merken“ wirkt auf künftige Bankumsätze | neue Kategorien erscheinen in allen Auswahlfeldern und in E&A |
| **Prüfen**: Kategorie setzen | Wochen, Übersicht (Ist je Gruppe), Umsätze, Tage (Kategoriename) | Umsatz verlässt „Zu prüfen“; Haken „Gleiche Gegenpartei“ setzt alle offenen gleichen |
| **Umsätze**: Kategorie ändern | wie *Prüfen*; bei geplanten Einträgen nur Tage und Umsätze | geplante Einträge zählen nie in E&A |
| **Tage**: Datum eines geplanten/vorgemerkten Eintrags ändern (📅) | Tage, Umsätze | bei wiederkehrenden Einträgen wandert der Starttermin, alle Folgetermine ziehen mit |
| **Tage**: Eintrag löschen (✕) | Tage, Umsätze | Neue Einträge entstehen im Reiter *Erfassen* (Knopf in Tage führt dorthin) |
| **Tage**: Serie sperren / „Endet ab“ | Tage | nur Vorschau; Bankumsätze bleiben unverändert |
| **Wochen**: Ist überschreiben | Wochen | verteilt Rest/Überzug auf die restlichen Wochen des Monats; Buchungen bleiben unverändert |
| **Tabellen**: Position hinzufügen / entfernen (ab Jahr) | Tabellen, E&A, Übersicht, Wochen (über `plan`) | Entfernen blendet ab dem gewählten Jahr aus, frühere Jahre behalten Position und Werte; Hinzufügen mit gleichem Namen stellt sie wieder her; Plan der Monate bis heute bleibt |
| **Tabellen**: Wert/Durchschnitt ändern | E&A, Übersicht, Wochen (über `plan`) | wirkt erst ab dem Folgemonat; frühere Monate bleiben |
| **Zahlungsdienste**: Zahlungsart / Klarna | Tage, Umsätze | erzeugt manuelle Zukunftsbuchungen auf dem Girokonto |
| **Bank / Prüfen / Umsätze**: Rate des Kredits wird gebucht oder ihre Kategorie geändert | Kredit | Eine Buchung in der Kategorie „Ratenkredit Tilgung“ in Höhe der Rate zählt automatisch als Ist (Zinsen berechnet). Andere Beträge in dieser Kategorie zeigt der Reiter als Hinweis |
| **Kredit**: Monat nachtragen / Sondertilgung / Was wäre, wenn | Kredit | nur der Reiter selbst; keine Wirkung auf Übersicht, E&A, Wochen oder Konten |
| **Übersicht**: Notiz / Sicherung | – (Notizen am 15.10. aufs Handy) | Sicherung legt Kopie an |

## Gemeinsame Stellen (hier wirkt eine Änderung überall)

- **Kategorien** (`kategorien`): Name, Gruppe, Reihenfolge wirken auf E&A, Prüfen, Umsätze, Wochen, Übersicht.
  - Reihenfolge ändern: Dienst `pyscript.finanzen_kategorie_nach` (Kategorie-ID, Ziel-ID). Die Reihenfolge gilt für alle Jahre.
  - Gruppe ändern: Dienst `pyscript.finanzen_kategorie_gruppe`.
- **Tabellenkarte** `finanzen-grid-card`**:** Änderungen an der Karte betreffen Tage, Wochen, Prüfen, Umsätze, Tabellen und Übersicht.
- `sensor.finanzen_gesamt.berechnet`**:** löst die gesamte Folgekette aus.
- **Jinja-Vorlagen** `finanzen.jinja` (Euro-Format), `finanzen_ea.jinja` (Tabellenzeile), `finanzen_tab.jinja` (E&A-Tabelle): Änderungen wirken auf Übersicht, Wochen, Tage, Zahlungsdienste (Formatierung) bzw. E&A beider Jahre.
- **Helfer** `input_select.finanzen_buchung_konto` / `…_kategorie` / `input_text.finanzen_buchung_text` / `input_number.finanzen_buchung_betrag` / `input_datetime.finanzen_buchung_datum`: werden **gemeinsam** von *Erfassen* (Vormerken und Buchen) und *Kassensturz* genutzt. Eine Eingabe in einem Bereich steht danach auch im anderen Formular.
  - Im Reiter *Kredit* teilen sich *Monat nachtragen* und *Sondertilgung* das Datumsfeld `input_datetime.finanzen_kredit_datum`.
  - Das Vormerken liest die Kategorie aus diesem Helfer nur, wenn sie ausgewählt ist; „(keine)“ bedeutet automatisch zuordnen. Nach dem Erfassen wird der Helfer auf „(keine)“ zurückgesetzt.

## Was bewusst *nicht* verknüpft ist

- **Kredit ↔ E&A/Übersicht:** Die Rate zählt weiterhin als Ausgabe der Kategorie „Ratenkredit Tilgung“ (Plan wie Ist). Die Aufteilung in Zinsen und Tilgung sowie die Restschuld stehen nur im Reiter *Kredit* und gehen nicht in „Liquidität gesamt“ ein.

- **Geplant/Vorgemerkt ↔ E&A:** getrennt, damit nichts doppelt zählt.
- **PayPal ↔ `buchungen`:** PayPal-Umsätze sind kein Kontostand; erst die echte Abbuchung auf dem Girokonto zählt.



