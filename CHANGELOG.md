# Änderungen

## Januar 2027 (Gehalt am vorletzten Arbeitstag)

- Die Gehaltsserie wird am vorletzten Arbeitstag des Monats erwartet statt am letzten Bankarbeitstag: lieber einen Tag zu früh als zu spät. Silvester zählt dabei als Arbeitstag. Bleibt der Eingang aus, steht er bis zu drei Tage lang als heute erwartet in der Vorschau.

## Dezember 2026 (Gehalt am letzten Bankarbeitstag)

- Die Gehaltsserie (Kategorie „Gehalt“, monatlich, ab dem 20.) wird immer am letzten Bankarbeitstag des Monats erwartet, nicht mehr am mittleren Zahltag mit Vorrücken aufs Wochenende.

## Dezember 2026 (PayPal: Belastung nach der Lastschrift)

- Folgebuchungen aus „In 30 Tagen“ und „Ratenkauf“ liegen nicht mehr auf dem Auslösetag der Lastschrift, sondern 2 Bankarbeitstage danach (`BELASTUNG_NACH` in `finanzen_paypal.py`), also nie an Wochenende oder Bankfeiertag. Schon angelegte Folgebuchungen ab heute rückt der nächste PayPal-Abruf nach.

**Beim Update beachten:** `finanzen/finanzen_paypal.py` kopieren (braucht `finanzen_bankkalender.py`), `pyscript/finanzen_paypal.py` einmal ändern (z. B. Kommentar), `pyscript.reload`, danach `pyscript.finanzen_paypal_abrufen`.

## Unveröffentlicht

- Simulator: Die App-Schnittstelle liefert je simuliertem Umsatz die Termine, damit die Kontovorschau sie einzeln zeigen kann.

## Dezember 2026 (Vorschau folgt E&A und Fachtabellen)

- **Verknüpfte Einträge:** `pyscript.finanzen_geplant_plan` koppelt einen geplanten Eintrag an den Plan einer Kategorie (abzüglich der anderen Einträge derselben Kategorie und desselben Kontos), an den Rest nach Einträgen und Serien (`rest:Kategorie`) oder an eine Zeile einer Fachtabelle (`zeile:Nummer`, auch jährlich). Planwert 0: der Termin erscheint nicht.

**Beim Update beachten:** Vorher Datenbank sichern. Neu `finanzen/finanzen_geplant_plan.py`, geändert `finanzen/finanzen_geplant.py`, `finanzen/finanzen_termin.py` und `pyscript/finanzen_geplant.py`, danach `pyscript.reload` mit `global_ctx: "*"`. Test: `tests/test_plan.py`.
- Wer in einer Fachtabelle einen Wert ändert, überschreibt damit auch von Hand gesetzte E&A-Zellen der betroffenen Monate.
- Eine Vorschau-Zeile kann der Summe mehrerer Tabellenzeilen, einer ganzen Tabelle oder einer Zeile abzüglich eines festen Anteils folgen.
- Regelmäßige Abbuchungen zum Monatsletzten (Ultimo) werden erkannt und auf den letzten Bankarbeitstag zurückgelegt statt vorwärts.
- **Silvester:** Der 31.12. zählt nicht mehr als Bankarbeitstag (laut ING-Preisverzeichnis kein Geschäftstag). Das ersetzt die frühere Angabe im Eintrag zum Bankkalender.
- **Frei verfügbar und Planspiel:** Die Kachel „Frei verfügbar (Monat)“ und das Planspiel rechnen ebenfalls ab dem Spielraum.
- **Dashboard-YAML:** Zeile „Spielraum“ im Monatsblick; zwei Texte mit Doppelpunkt machten die Datei ungültig und sind korrigiert.
- **Rest nach variablen Ausgaben:** Wochenbudget und Rest rechnen ab dem Spielraum (inkl. persönliches Budget), nicht mehr ab „frei verfügbar“.
- E&A zeigt je Monat den Spielraum nach Fixkosten (das persönliche Budget zählt dazu, variable Ausgaben sind noch nicht abgezogen).

## Dezember 2026 (Einzelne Termine korrigieren)

- **Nur diesen Termin ändern:** In „Geplant & vorgemerkt“ setzt **€** den Betrag einmalig anders (leer = wieder wie geplant), **✓** (zweimal tippen) markiert den Termin als erledigt. Ein späteres 📅 mit dem alten Datum holt ihn zurück. Neue Dienste `finanzen_termin_aktion` (`erledigt`, `betrag`, `auslassen`, auch für erkannte Serien) und `finanzen_termin_buchungen`.
- **Ein Bankumsatz zählt nur einmal:** Bisher galt das nur innerhalb eines Abgleichlaufs. Zwei Einträge mit demselben Empfänger-Stichwort konnten nacheinander denselben Umsatz verbrauchen.
- **Keine doppelte Serie:** Eine erkannte Serie wird ausgeblendet, wenn ein wiederkehrender geplanter Eintrag sie abdeckt (gleiches Konto, gleiche Kategorie, Betrag höchstens 15 % auseinander).
- **3-%-Toleranz:** Sie nimmt keine Buchung mehr, die eine andere Kategorie als der Eintrag trägt.
- **Datum sichtbar:** Die Tabelle zeigt die Datumsspalte wieder; auf schmalen Bildschirmen stehen die Knöpfe darunter.

**Beim Update beachten:** Vorher Datenbank sichern. Neu `finanzen/finanzen_termin.py` und `pyscript/finanzen_termin.py`, geändert `finanzen/finanzen_geplant.py`, `finanzen/finanzen_tag.py` und `www/finanzen-geplant-datum.js` kopieren, `?v=` der Ressource erhöhen, `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_aktualisieren`, hart neu laden. Die neuen Tabellen legt das Modul selbst an. Test: `tests/test_termin.py`.

## Dezember 2026 (Bankkalender: Buchungen am nächsten Bankarbeitstag)

- **Automatik:** Fällt eine Vormerkung, eine Serie, ein Simulator-Posten oder das Freitagssparen auf ein Wochenende oder einen Bankfeiertag, rechnen Tagesvorschau, Kontoverlauf, Simulator und der Abgleich mit dem nächsten Bankarbeitstag. Das eingegebene Wunschdatum bleibt gespeichert (Folgetermine einer Serie laufen weiter vom Wunschtag); nur das wirksame Datum rückt.
- **Bankkalender Deutschland:** Neues Modul `finanzen_bankkalender.py` nach dem TARGET-Kalender der EZB, der für SEPA-Zahlungen in Deutschland gilt: Samstag, Sonntag, Neujahr, Karfreitag, Ostermontag, 1. Mai, 25. und 26. Dezember. Heiligabend, Silvester und Landesfeiertage (3.10., Himmelfahrt, Pfingstmontag, Fronleichnam) sind Bankarbeitstage. `AUS = True` schaltet die Automatik ab.
- **Anzeige:** In „Geplant & vorgemerkt“ steht bei verschobenen Einträgen z. B. „Sa 26.12. → Mo 28.12.“. Das 📅-Datum bleibt das Wunschdatum.
- **Weiteres:** „Bargeld einbuchen“ merkt die Abhebung 2 Bankarbeitstage später vor (bisher 2 Werktage, Feiertage zählten mit). Der Abgleich sucht den Umsatz bis 3 Tage nach dem Bankarbeitstag. Bargeld-Posten im Simulator werden nicht verschoben.
- **Gilt für beide Dashboards und die App:** Die Rechnung steckt im Backend (`finanzen_geplant.py`, `finanzen_tag.py`, `finanzen_sim.py`, `finanzen_gegenkonto.py`); App und Dashboards lesen nur die Ergebnisse. Test: `tests/test_bankkalender.py`.

**Beim Update beachten:** Vorher Datenbank sichern. Neu `finanzen/finanzen_bankkalender.py` sowie die geänderten `finanzen_geplant.py`, `finanzen_tag.py`, `finanzen_sim.py`, `finanzen_gegenkonto.py` nach `/config/finanzen/` kopieren, die Pyscript-Dateien `finanzen_geplant.py`, `finanzen_tag.py`, `finanzen_sim.py` und `finanzen_gegenkonto.py` einmal ändern (z. B. Kommentar), `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_aktualisieren`.

## Dezember 2026 (Kategorien: sichtbare Kategorien, „Weitere“, Wochen-Zeile)

- **Sichtbare Kategorien auf Hauptkategorien:** Zur Auswahl stehen verständliche Kategorien (z. B. „Abos“, „Shopping“), im Hintergrund rechnen Plan, E&A, Fachtabellen, Wochen, Simulator und Statistik weiter mit der Hauptkategorie. `buchungen.kategorie_id` bleibt die Hauptkategorie, neu ist `buchungen.anzeige_id` (die gewählte Kategorie); `kategorien.haupt_id` ordnet zu. Die Listen *Prüfen* und *Umsätze* zeigen die gewählte Kategorie, die Seite einer Hauptkategorie zeigt auch ihre sichtbaren Unterkategorien. Neues Modul `finanzen_kat_neu.py` mit Dienst `finanzen_kat_einrichten` (Standard nur prüfen, idempotent, Umstellung bestehender Buchungen erst ab `AB_DATUM`).
- **Auswahlliste kürzen („Weitere anzeigen …“):** `kategorien.auswahl = 0` schiebt Kategorien in eine zweite Stufe. Die Karte `finanzen-grid-card.js` zeigt sie erst nach „Weitere anzeigen …“ (oder wenn sie die aktuelle Wahl sind). Welche Kategorien hinten stehen, steht in `HINTEN`; Dienst `finanzen_kat_auswahl_kuerzen`.
- **Regeln mit Betrag und eigener Anzeige:** `regeln` bekommt optional `betrag` (nur dieser Betrag ± 0,005) und `anzeige_id`. So lassen sich zwei Verträge desselben Anbieters verschiedenen Personen zuordnen. `finanzen_regeln.regeln_anwenden` setzt Haupt- und Anzeige-Kategorie.
- **Händlerregeln statt Pauschalregeln:** Die Zuordnungsregeln für PayPal, Amex und Klarna („Ausgleich“) sind entfernt, weil diese Dienste nur der Zahlungsweg sind: Kategorisiert wird nach dem Kauf. Stattdessen Stichwortregeln (`HAENDLER_REGELN`, Priorität 500, Dienst `finanzen_kat_haendlerregeln`, Standard nur prüfen). In bestehenden Installationen die drei Zeilen aus `zuordnung` löschen (macht der Dienst).
- **Wochen:** Unter der Monatssumme steht eine Zeile „persönliches Budget (nicht im Wochenbudget)“ mit Plan, Ist und Rest für Woche und Monat. Sie zählt nicht ins Wochenbudget; Sensor `sensor.finanzen_wochen` hat dafür das Attribut `extra`. Dashboard und Mobil-Dashboard: Markdown-Karte „Monat“ ergänzt (Kategorie-id `persoenliches_budget`, fehlt sie, bleibt die Zeile weg).
- **Hinweis:** Die Module unter `/config/finanzen/` werden beim Laden der gleichnamigen Pyscript-Datei gelesen. `pyscript.reload` lädt nur geänderte Pyscript-Dateien neu: Nach dem Kopieren der Module die Pyscript-Dateien `finanzen_pruefen.py`, `finanzen_umsaetze.py` und `finanzen_regeln.py` einmal ändern (z. B. Kommentar), sonst läuft der alte Code weiter.
- Tests: `tests/test_kategorien_neu.py`.

**Beim Update beachten:** Vorher Datenbank sichern. Geänderte und neue Dateien nach `/config/finanzen/` (`finanzen_kern.py`, `_pruefen`, `_umsaetze`, `_regeln`, `_zuordnung`, `_wochen`, neu `finanzen_kat_neu.py`), `/config/pyscript/` (`finanzen_wochen.py`, neu `finanzen_kat_neu.py`) und `/config/www/finanzen-grid-card.js` kopieren (`?v=` der Ressource erhöhen), `pyscript.reload` mit `global_ctx: "*"`. In `finanzen_kat_neu.py` die eigenen `UNTERKATEGORIEN`, `HINTEN` und `HAENDLER_REGELN` eintragen, dann `pyscript.finanzen_kat_einrichten` (erst mit `nur_pruefen: true`, dann `false`) und `pyscript.finanzen_aktualisieren`. Ohne Einrichtung ändert sich nichts. Hart neu laden.

## Dezember 2026 (Aufteilen bei Vormerkungen)

- **Vormerkungen aufteilen:** Wie bei gebuchten Umsätzen lässt sich bei einer einmaligen Vormerkung auf Giro- oder Gemeinschaftskonto ein Teil mit eigener Kategorie abtrennen (z. B. Einkauf 83,60 € = 33,60 € Lebensmittel + 50,00 € Bargeld an der Kasse). Die Vormerkung bleibt ganz stehen, damit der Abgleich später den einen Bankumsatz findet.
- **Bargeld-Teil:** Ein Teil der Kategorie Bargeld entfernt eine doppelte Vormerkung „Bargeldauszahlung“ gleichen Betrags. Wird das Bargeld erst danach eingebucht, legt `bargeld_einbuchen` keine zweite Vormerkung an.
- **Bankumsatz automatisch teilen:** Sobald der Bankumsatz da ist, teilt der Durchlauf `finanzen_tag.alles` ihn genauso auf (er braucht dafür eine Kategorie, sonst wartet es; ohne Umsatz verfällt die Aufteilung nach 21 Tagen).
- **Anzeige:** Tabelle „Geplant & vorgemerkt“ mit Spalte „Aufgeteilt“; in der Umsatzliste öffnet ein Tipp auf eine Vormerkung den Dialog nur mit dem Abschnitt „Aufteilen“.
- **Technik:** neue Dateien `finanzen/finanzen_geplant_teile.py` (Logik) und `pyscript/finanzen_geplant_teile.py` (Dienste `finanzen_geplant_teil`, `finanzen_geplant_teil_aufheben` sowie `finanzen_app_geplant_teil*` mit Prüfung von Text und Betrag). Geändert: `finanzen_tag.py`, `finanzen_gegenkonto.py`, `finanzen_geplant.py`, `finanzen_umsaetze.py`, `www/finanzen-notiz.js`, `www/finanzen-aufteilen.js`. Tests: `tests/test_geplant_teile.py`.

**Beim Update beachten:** Vorher Datenbank sichern. Die geänderten und neuen Dateien nach `/config/finanzen/`, `/config/pyscript/` und `/config/www/` kopieren (bei den JS-Dateien `?v=` erhöhen), `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_aktualisieren`, hart neu laden. Die Tabellen legt das Modul selbst an.

## Dezember 2026 (Simulator: Reiter „Verlauf“ erklärt den Tiefstand; Gehalt am Monatsende)

- **Neuer Reiter „Verlauf“ im Simulator:** Zum Konto der „Ansicht“ stehen alle Bewegungen von heute bis zum Tiefstandstag, je Tag mit Text, Betrag, Herkunft (Bank, Serie, geplant, Vormerkung, manuell, Budget, Umbuchung, Simulation) und Tagesendstand mit und ohne Simulation. Der Tiefstandstag ist markiert. Eine Zeile „Sonstiges (Rest zur Linie)“ gleicht Differenzen aus, die nicht einzeln benannt werden konnten – die Liste geht immer auf. Der Kern führt die Einzelbewegungen mit (`_vermerk`, `_verlauf_bauen`); die App holt sie über `verlauf_app`.
- **Tiefstand über mehrere Tage:** Bleibt der Stand nach dem Tiefstand mehrere Tage gleich (z. B. bis zum nächsten Gehalt), zeigt die Ergebnis-Tabelle „26.12.2026 bis 28.12.2026“ statt nur des ersten Tages.
- **Gehalt am Monatsende:** Eine Serie der Kategorie „Gehalt“ (Konstante `GEHALT_KATEGORIE` in `finanzen_tag.py`) nimmt ab dem 20. eines Monats den E&A-Planbetrag des **Folgemonats** statt des Serienbetrags, weil E&A das Gehalt vom Monatsende dem Folgemonat zurechnet. Fehlt der Planbetrag, bleibt der Serienbetrag. Abschalten: `GEHALT_AB_TAG = 32`. Wirkt in Tagesvorschau, App und Simulator.
- **Budgets im Simulator abschaltbar:** `BUDGET_AUS_PLAN = False` in `finanzen_sim.py` rechnet nur mit Buchungen, Vormerkungen, Serien und geplanten Posten (ohne die E&A-Richtwerte der variablen Ausgaben). Standard bleibt `True`.
- Tests: `tests/test_verlauf.py`.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_sim.py` und `finanzen/finanzen_tag.py` nach `/config/finanzen/`, `pyscript/finanzen_sim.py` nach `/config/pyscript/`, danach `pyscript.reload` mit `global_ctx: "*"` (die Module werden beim Laden von pyscript zwischengespeichert).

## Dezember 2026 (Simulator: Einnahme mit Gegenkonto kehrt die Richtung um)

- **Fehler behoben:** Ein simulierter Umsatz mit Gegenkonto wurde immer als „Konto → Gegenkonto“ gebucht, auch wenn die Art „Einnahme“ gewählt war. Eine Einnahme von 184,68 € auf dem Girokonto mit Gegenkonto „Anschaffungen & Hobby“ senkte deshalb das Girokonto. Jetzt gilt: **Ausgabe** = Betrag geht vom Konto zum Gegenkonto, **Einnahme** = Betrag kommt vom Gegenkonto aufs Konto. Ohne Gegenkonto ändert sich nichts.
- Hilfetexte im Reiter Simulator und in der Umsätze-Tabelle angepasst.
- **Alte Posten:** Bereits angelegte Posten mit Art Einnahme und Gegenkonto sind mit dem falschen Vorzeichen gespeichert und rechnen weiter falsch. Löschen und neu anlegen.
- Tests: `tests/test_sim.py`.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_sim.py` nach `/config/finanzen/`, danach `pyscript.reload` mit `global_ctx: "*"` (das Modul wird beim Laden von pyscript zwischengespeichert). Dashboard neu bauen bzw. `dashboard/finanzen-dashboard.yaml` einspielen, damit der Hinweistext stimmt.

## Dezember 2026 (Abgleich: Vormerkung mit Cent-Abweichung und Händler-Präfix)

- **Doppelzählung behoben:** Eine einmalige Vormerkung („Philips Hue Webstore“ −24,50 €) blieb stehen, obwohl die Bankbuchung („VISA PHILIPS HUE WEBSTORE“ −24,49 €) schon da war, weil der Abgleich bei Einmaligen den exakt gleichen Betrag verlangte. Die Vormerkung minderte den Stand in Tagesvorschau und Simulator ein zweites Mal.
- **Neuer 4. Durchgang im Abgleich** (nur einmalige Einträge ohne Empfänger-Stichwort, nach den drei bisherigen): Der Text der Vormerkung muss in der Gegenpartei der Buchung stehen (Präfixe wie „VISA“ stören nicht, mindestens 5 Zeichen) und der Betrag höchstens um 0,50 € oder 2 % abweichen. Das Fenster reicht bis 3 Tage vor dem Anlegen der Vormerkung zurück. Kleingeld-Plus-Einträge sind ausgenommen.
- **Anpassen** (oben in `finanzen/finanzen_geplant.py`): `TEXT_MIN_ZEICHEN`, `TEXT_TOLERANZ_EUR`, `TEXT_TOLERANZ_PROZENT`, `TEXT_RUECKWAERTS`.
- Tests: `tests/test_abgleich.py`.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_geplant.py` nach `/config/finanzen/`, danach `pyscript.reload` (das Modul wird beim Laden von pyscript zwischengespeichert).

## Dezember 2026 (Statistik: Ausblick mit vorgemerkten und geplanten Umsätzen)

- **Schalter „inkl. vorgemerkt & geplant (Ausblick)“** in der Statistikkarte (Standard aus). Die Ist-Kennzahlen (Summe, Ø, laufendes Jahr, 12 Monate) bleiben reine Bankbuchungen; Vormerkungen mischen sich nie hinein.
- **Block „Ausblick“** unter dem Ergebnis: *Vorgemerkt, noch nicht gebucht* (Datum bis heute), *Geplant* (ab morgen bis zum Bis-Datum, wenn es in der Zukunft liegt, sonst bis Jahresende) und *Laufendes Jahr hochgerechnet* (Ist seit 01.01. + vorgemerkt + geplant bis 31.12.).
- **Einzelumsätze:** Vorgemerkte und geplante Einträge stehen blau abgesetzt oben, mit Marke „vorgemerkt“ bzw. „geplant“. Vormerkungen, die seit mehr als 7 Tagen offen sind, tragen den Hinweis „evtl. veraltet“.
- **Zuordnung:** Wiederkehrende Einträge werden in einzelne Termine aufgeteilt. Ein Stichwort sucht im Text und im Empfänger-Stichwort der Vormerkung; eine exakt gewählte Gegenpartei greift nur bei gleichem Text, weil Vormerkungen keine Bank-Gegenpartei haben. Kleingeld-Plus-Vormerkungen und Umbuchungen zählen nicht. Doppelt gezählt wird nichts: Der Abgleich löscht die Vormerkung, sobald die echte Buchung da ist.
- Eine gespeicherte Statistik merkt sich den Schalter. Dienste unverändert (`regel.planung`; Antwort von `finanzen_stat_berechnen` mit `ausblick`, von `finanzen_stat_umsaetze` mit `plan`).
- **Statistik: Buchungen ohne Gegenpartei:** Die ING bucht Zins und Dividende ohne Gegenpartei. Solche Buchungen erscheinen jetzt als „(ohne Gegenpartei)“, wenn man per Stichwort im Verwendungszweck sucht (Schalter „auch im Verwendungszweck suchen“). Gegenpartei-Liste und Händler-Vorschläge bleiben unverändert.
- Tests: `tests/test_statistik.py`.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_statistik.py` nach `/config/finanzen/`, `www/finanzen-statistik-card.js` nach `/config/www/` (Version der Ressource hochzählen, Seite hart neu laden). Kein Neustart nötig, das Modul wird je Aufruf neu geladen.

## Dezember 2026 (Taschengeld nicht doppelt im Plan)

- **Taschengeld zählt nicht mehr im Plan:** Positionen der Art „faktor“ (Taschengeld je Sonntag) in Summen-Tabellen wie „Weitere Ausgaben“ bleiben sichtbar, zählen aber nicht mehr in „Ergebnis“ und „Plan in E&A“. Das Taschengeld wird bar gezahlt und steckt schon im Bargeld-Budget (Kategorie Bargeld); bisher stand es im Plan doppelt, einmal bei den Fixkosten und einmal im Bargeld. Fixkosten, frei verfügbar, Wochenbudget und Simulator waren dadurch zu knapp gerechnet.
- Die Ergebniszeile unter der Position heißt jetzt „= Taschengeld (Faktor × Sonntage), bar – nicht im Plan“. Das Planspiel rechnet nach derselben Regel.
- Wie immer wirkt die Änderung erst ab dem Folgemonat; vergangene Monate und der laufende bleiben im Plan unverändert.
- **Anpassen** (oben in `finanzen/finanzen_fach.py`): `FAKTOR_IM_PLAN = True`, wenn das Taschengeld überwiesen wird und in den Plan der Tabelle gehört.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_fach.py` und `finanzen/finanzen_planspiel.py` nach `/config/finanzen/`, `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_fach_einrichten` (rechnet den Plan der Folgemonate neu).

## Dezember 2026 (Wochen: Monatsübersicht variabel tagesgenau)

- **Ist im laufenden Monat:** Die „Monatsübersicht variabel“ im Reiter Wochen zählt das Ist jetzt tagesgenau im Kalendermonat, genau wie E&A. Bisher zählten nur Wochen, deren Montag im Monat liegt; Anfang Dezember stand das Ist deshalb auf 0, obwohl KW 49 (30.11.–06.12.) schon Buchungen hatte. Wochen über die Monatsgrenze gehen jetzt nur mit ihren Tagen im Monat ein.
- **Eigene Wochen-Einträge:** Ein überschriebenes Wochen-Ist geht mit seiner Abweichung zu den Buchungen anteilig nach Tagen in den Monat ein.
- **Ohne Planwert ausgeblendet:** Kategorien ohne Planwert im Monat (z. B. Geschenke) erscheinen nicht mehr in der Monatsübersicht. Im Wochenraster bleiben sie sichtbar.
- Wochenbudget und Übertrag (Woche gehört zum Monat ihres Montags) bleiben unverändert.
- Tests: `tests/test_wochen.py`.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_wochen.py` nach `/config/finanzen/`, `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_wochen_aktualisieren`. Optional den Erklärtext im Reiter Wochen aus `dashboard/finanzen-dashboard.yaml` übernehmen.

## Dezember 2026 (Kleingeld Plus bei Kartenzahlung)

- **Zahlart beim Erfassen:** Im Reiter Erfassen erscheint bei Konto Girokonto und Art Ausgabe die Zeile **Zahlart** (`Keine Karte` / `Visa` / `Girocard`). Die Wahl bleibt stehen.
- **Aufrundung wird mit vorgemerkt:** Bei einer Kartenzahlung wird am selben Tag eine zweite Vormerkung „Kleingeld Plus - Sparen“ über die Differenz zu den nächsten vollen 5 € angelegt (12,34 € ergibt 2,66 €, glatte 5er ergeben nichts). Sie gleicht nur gegen eine echte Kleingeld-Buchung ab und verschwindet damit; das Sparkonto steigt erst mit der echten Buchung. Löschen oder Datum ändern der Kartenzahlung nimmt die Aufrundung mit.
- **Unter 20 €:** Liegt der voraussichtliche Girokonto-Stand am Tag der Zahlung (aus der Tagesvorschau) danach unter 20 €, wird keine Aufrundung vorgemerkt. Geprüft wird beim Anlegen. Eine Aufrundung ohne Buchung verfällt 7 Tage nach ihrem Termin.
- **Anpassen** (oben in `finanzen/finanzen_geplant.py`): `KLEINGELD_TEXT`, `KLEINGELD_STICHWORT`, `KLEINGELD_SCHRITT`, `KLEINGELD_MINDESTSTAND`, `KLEINGELD_VERFALL`.
- Tests: `tests/test_kleingeld.py`.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_geplant.py` nach `/config/finanzen/`, `pyscript/finanzen_geplant.py` (die andere Datei gleichen Namens) nach `/config/pyscript/`, Helfer `input_select.finanzen_buchung_zahlart` aus `packages/finanzen_helpers.yaml` übernehmen (Helfer neu laden), `pyscript.reload` mit `global_ctx: "*"`, die bedingte Zeile „Zahlart“ im Reiter Erfassen ergänzen oder Dashboards neu einfügen. Die neue Spalte `kleingeld_zu` legt der Dienst selbst an.

## Dezember 2026 (Simulator: Budgets aus E&A und Regler „Alltagsausgaben“)

- **Budgets gehen vom Girokonto ab:** Die Kontostand-Simulation zieht die noch nicht verplanten variablen E&A-Budgets wöchentlich vom Girokonto ab (im laufenden Monat Plan minus Ist). Was schon geplant oder vorgemerkt ist, zählt nicht doppelt. Bisher wuchs das Girokonto in der Simulation, weil Alltagsausgaben fehlten.
- **Regler „Alltagsausgaben (% vom Plan)“** (0 bis 150 %, Standard 100) im Reiter Simulator: Planwerte sind Richtwerte, mit dem Regler siehst du, wie sich weniger oder mehr Alltagsausgaben auswirken.
- **Anpassen** (oben in `finanzen/finanzen_sim.py`): `GIRO`, `BUDGET_ZUSATZ` (weitere Kategorien), `BUDGET_NAMEN`, `BUDGET_AUS_PLAN = False` schaltet den Abzug aus.
- Tests: `tests/test_sim.py`.

**Beim Update beachten:** Vorher Datenbank sichern. `finanzen/finanzen_sim.py` nach `/config/finanzen/`, `pyscript/finanzen_sim.py` (die andere Datei gleichen Namens) nach `/config/pyscript/`, den Helfer `input_number.finanzen_sim_alltag` aus `packages/finanzen_helpers.yaml` übernehmen (Helfer neu laden), `pyscript.reload` mit `global_ctx: "*"`, Zeile „Alltagsausgaben“ im Reiter Simulator ergänzen oder Dashboards neu einfügen.

## November 2026 (Nacharbeit Aufteilen)

- **Aufteilen strenger:** Beträge nur positiv mit höchstens zwei Nachkommastellen; Mehrdeutiges wie „1.234“ wird abgelehnt (deutsches Tausenderformat nur mit Komma, z. B. „1.234,56“). Buchungs-IDs müssen ganzzahlig sein. Die Kategorie wird zuerst über ihre ID gesucht, erst dann über den Namen. Eine Ausgabe lässt sich nicht in eine Einnahme-Kategorie aufteilen.
- **Umsatzliste:** Aufgeteilte Umsätze stehen auch auf den Kategorieseiten ihrer Teile, dort nur mit dem Anteil dieser Kategorie. Die Kategorie-Optionen tragen die Gruppe (`g`); der Aufteilen-Dialog blendet Umbuchungs-Kategorien aus.
- **Aufteilen-Dialog (`www/finanzen-aufteilen.js`):** Nach einem Verbindungsabbruch wird „Teil abtrennen“ nicht erneut angeboten (der Teil kann schon gespeichert sein). Scheitert „Aufteilung aufheben“, fragt der nächste Versuch wieder nach.

**Beim Update beachten:** `finanzen_aufteilen.py` und `finanzen_umsaetze.py` nach `/config/finanzen/`, `finanzen-aufteilen.js` nach `/config/www/` (`?v=` erhöhen), `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_aktualisieren`, hart neu laden.

## November 2026 (Aufteilen)

- **Bankumsatz nachträglich aufteilen:** Ein Umsatz lässt sich in Teile mit eigener Kategorie zerlegen, z. B. 80,00 € beim Supermarkt = 20,00 € Lebensmittel + 60,00 € Bargeld, oder ein Einkauf mit zwei Kategorien. Im Dashboard: Zeile in der Umsatzliste antippen; im Notiz-Dialog steht der Abschnitt „Aufteilen“ (Betrag und Kategorie des Teils, „Teil abtrennen“, „Aufteilung aufheben“ mit zwei Tipps). Der Rest bleibt in der Kategorie des Umsatzes.
- **So wird gerechnet:** Der Bankumsatz bleibt unverändert (Import, Abgleich und Kontostand merken nichts). Daneben stehen Hilfszeilen (Spalten `teil_von`, `teil_art`): eine Gegenbuchung, je Teil eine Zeile und der Rest; ihre Summe ist 0. E&A rechnet damit ohne Umbau richtig. Statistik, Umsatzliste, Tagesvorschau und „Letzte Buchungen“ blenden Ursprung bzw. Hilfszeilen passend aus; die Umsatzliste zeigt beim Umsatz „aufgeteilt: …“.
- **Bargeld-Teil:** Die Kategorie-ID steht in `BARGELD_KAT` (Standard `bargeld`). Der Teil wird **nicht** auf ein Bargeldkonto gebucht (das Bargeld trägt man selbst ein). Eine offene Vormerkung „Bargeldauszahlung“ mit gleichem Betrag in höchstens 7 Tagen Abstand gilt als erledigt und wird entfernt. In der Händler-Statistik ist der Bargeld-Teil ausgeschlossen (`HAENDLER_AUSSCHLUSS`).
- **Schutz:** Trigger sperren Betrag, Datum und Konto der Hilfszeilen und deren einzelnes Löschen. Ändert sich die Kategorie des Ursprungs (Prüfen, Zuordnung, Kategorien zusammenführen), ziehen Gegenbuchung und Rest mit. Wird der Bankumsatz gelöscht, verschwinden seine Hilfszeilen. Abtrennen läuft in einer Transaktion (zwei Geräte gleichzeitig verlieren keinen Teil), Beträge werden in Cent geprüft.
- **Technik:** neue Dateien `finanzen/finanzen_aufteilen.py` (Logik), `pyscript/finanzen_aufteilen.py` (Dienste `pyscript.finanzen_aufteilen_teil`, `_aufheben`, `_teile` mit Rückgabewert `{ok, fehler}`), `www/finanzen-aufteilen.js` (Zusatz zum Notiz-Dialog). Geändert: `finanzen/finanzen_statistik.py`, `finanzen/finanzen_tag.py`, `finanzen/finanzen_kern.py`, `finanzen/finanzen_umsaetze.py`, `www/finanzen-notiz.js`. Tests: `tests/test_aufteilen.py`.

**Beim Update beachten:** Vorher Datenbank sichern. Die vier geänderten Dateien und `finanzen_aufteilen.py` nach `/config/finanzen/`, `finanzen_aufteilen.py` (die andere Datei gleichen Namens) nach `/config/pyscript/`, `finanzen-aufteilen.js` und `finanzen-notiz.js` nach `/config/www/`, `finanzen-aufteilen.js` als Ressource eintragen (`/local/finanzen-aufteilen.js?v=1`, JavaScript-Modul), bei `finanzen-notiz.js` `?v=` erhöhen, `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_aktualisieren`, hart neu laden. Die Spalten und Trigger legt der Dienst beim Start selbst an. Wer `BARGELD_KAT` anders nennt, passt die Konstante an.

## November 2026 (Bargeld-Herkunft, Kreditkarte ausgleichen)

- **Bargeld vom Girokonto:** Im Reiter Erfassen erscheint bei Konto Bargeld und Art Einnahme die Zeile **Herkunft** (`Girokonto` / `Extern`). Bei „Girokonto“ wird der Zugang aufs Bargeldkonto als Umbuchung gebucht und die Abhebung („Bargeldauszahlung“) 2 Werktage später auf dem Girokonto vorgemerkt. Steht die Abhebung schon auf dem Girokonto (bis 3 Tage vor bis 10 Tage nach dem Einbuchungstag), wird nichts vorgemerkt. Bei „Extern“ bleibt alles wie bisher.
- **Kreditkarte ohne Bankanbindung:** Wird die Kartenabrechnung vom Girokonto abgebucht, steigt der von Hand gepflegte Kartenstand automatisch um genau diesen Betrag (nach jedem Bankabruf; jede Abbuchung nur einmal; wurde der Stand ab dem Abbuchungstag schon selbst gesetzt, bleibt er). Standard: aus (`KARTEN = {}`).
- **Technik:** neue Dateien `finanzen/finanzen_gegenkonto.py` (Logik, Tabelle `gegenkonto_erledigt`) und `pyscript/finanzen_gegenkonto.py` (Trigger auf `sensor.finanzen_bank_status.letzter_abruf`, Dienst `pyscript.finanzen_karte_abrechnen`). Geändert: `pyscript/finanzen_geplant.py` (Weiche in `finanzen_erfassen`), `packages/finanzen_helpers.yaml` (Helfer `input_select.finanzen_buchung_herkunft`), `tools/dashboard_bauen.py` und beide Dashboards (bedingte Zeile im Reiter Erfassen). Tests: `tests/test_gegenkonto.py`.

**Beim Update beachten:** Vorher Datenbank sichern. In `finanzen/finanzen_gegenkonto.py` anpassen: `GIRO` (ID des Girokontos; fehlt sie, gilt das erste Konto vom Typ `giro`), `KARTEN` (Kartenkonto → Stichworte, die alle in Gegenpartei und Verwendungszweck der Abrechnung stehen) und `KARTE_AB` (ältere Abrechnungen bleiben unberührt). Datei nach `/config/finanzen/`, die beiden Pyscript-Dateien nach `/config/pyscript/`, Helfer-Paket neu laden (oder Helfer `finanzen_buchung_herkunft` mit den Optionen „Girokonto“ und „Extern“ von Hand anlegen), `pyscript.reload` mit `global_ctx: "*"`, Dashboards neu einfügen bzw. die bedingte Zeile ergänzen, hart neu laden.

## November 2026 (E&A bearbeiten)

- **E&A-Tabelle direkt ändern:** Die Ansicht E&A nutzt jetzt die eigene Karte `custom:finanzen-ea-card` (Parameter `jahr`, mobil zusätzlich `tabellen_pfad` für den Link zur Tabellen-Ansicht) statt Markdown mit `ea_tabelle(Jahr)`. Wert antippen ändert den Planwert (ab diesem Monat bis Dezember oder nur dieser Monat; das Kästchen „Auch Folgejahr überschreiben“ ist standardmäßig aus), Namen einer freien Zeile antippen entfernt sie ab einem wählbaren Monat (Name zur Bestätigung abtippen), „+ Zeile“ legt eine neue Kategorie an. Gesperrt sind Zeilen mit Fach-Tabelle (Name verlinkt zur Tabelle) und vergangene Monate; bearbeitet werden nur Planwerte, nie Ist-Werte. Variable Zeilen erscheinen pro Woche, der Dialog ändert den Monatsbetrag.
- **Entfernen löscht Plan-Zeilen** (auch in allen späteren Planjahren) statt 0,00 zu setzen; die Kategorie selbst bleibt als leerer Eintrag in der Datenbank.
- **Technik:** neue Funktionen `ea_planwert_setzen` und `ea_zeile_loeschen` in `finanzen/finanzen_kern.py`, neue Dienste `pyscript.finanzen_ea_planwert` und `pyscript.finanzen_ea_loeschen` in `pyscript/finanzen.py`, neue Karte `www/finanzen-ea-card.js` (Ressource `/local/finanzen-ea-card.js?v=2`, JavaScript-Modul). Tests: `tests/test_ea_kern.py` (12). `tools/dashboard_bauen.py` und beide Dashboard-Dateien setzen die Karte ein. Die Jinja-Makros `ea_tabelle` bleiben als Rückfall erhalten.

**Beim Update beachten:** `finanzen_kern.py` nach `/config/finanzen/`, `finanzen.py` nach `/config/pyscript/` (zwei verschiedene Dateien gleichen Namens), `finanzen-ea-card.js` nach `/config/www/` und als Ressource eintragen (`?v=` bei Änderung erhöhen), `pyscript.reload` mit `global_ctx: "*"`, beide Dashboards neu einfügen (`dashboard/finanzen-dashboard.yaml`, `dashboard/finanzen-mobil.yaml`) bzw. nur die E&A-Karten ersetzen, hart neu laden. Vorher Datenbank sichern.

## November 2026 (Händler-Vorschläge, Automatik mit Zeitraum)

- **Erfassen: Feld „Händler / Notiz“ mit Vorschlagsliste.** Das Feld nimmt weiter Freitext, zeigt beim Antippen und Tippen aber bis zu 8 bekannte Händler aus den echten Bankumsätzen der letzten 12 Monate (häufigste zuerst, mit Anzahl; „bäcker“ findet „BAECKER“). Ein Tipp übernimmt den Eintrag. Nach „Erfassen“ ist das Feld leer, auch nach Freitext und nach Auswahl aus der Liste. Neue Karte `www/finanzen-haendler-card.js` (`custom:finanzen-haendler-card`, als Zeile in der entities-Karte), neuer Dienst `pyscript.finanzen_stat_haendler` (Wrapper `pyscript/finanzen_statistik.py`) und Funktion `haendler()` in `finanzen/finanzen_statistik.py`. Gegenparteien, die keine Händler sind (eigene Überweisungen, Sparbuchungen), blendet die Liste über `HAENDLER_AUSSCHLUSS` am Anfang der Funktion aus (Standard: leer, Teilstrings in Kleinbuchstaben eintragen, z. B. `("kleingeld plus",)`). Tests in `tests/test_statistik.py`.
- **Fach-Tabellen: Automatik mit Zeitraum.** Positionen in `finanzen/finanzen_automatik.py` können jetzt statt eines Musters ein Dict `{"muster": …, "ab": "JJJJ-MM-TT", "bis": "JJJJ-MM-TT"}` haben. So endet eine Position am Tag vor einem Wechsel und die neue beginnt am Wechseltag, ohne dass eine Buchung doppelt zählt. Monate außerhalb des Zeitraums bleiben unberührt. Außerdem rechnet die Automatik im Januar den Dezember des Vorjahres nach, damit Nachzügler nicht fehlen. Die einfache Schreibweise (nur ein Muster) gilt weiter. Tests in `tests/test_automatik.py`.

**Beim Update beachten:** `finanzen_statistik.py` nach `/config/finanzen/` **und** `/config/pyscript/` (zwei verschiedene Dateien gleichen Namens), `finanzen_automatik.py` nach `/config/finanzen/` (**Vorsicht: dort steht deine eigene `AUTOMATIK`-Liste, sie vorher sichern und wieder eintragen**), `finanzen-haendler-card.js` nach `/config/www/` und als Ressource eintragen (`/local/finanzen-haendler-card.js?v=1`, JavaScript-Modul), `pyscript.reload` mit `global_ctx: "*"`, in den Dashboards die Zeile „Händler / Notiz“ im Reiter Erfassen durch `type: custom:finanzen-haendler-card` mit `entity: input_text.finanzen_buchung_text` ersetzen (oder die Dashboards neu einfügen), hart neu laden. Vorher Datenbank sichern.

## November 2026 (Tabellenschrift adaptiv)

- **Tabellenkarte (`finanzen-grid-card.js`):** Die Eingabefelder hatten im Handy-Layout fest 16 px, Beschriftungen, Summen und Posten dagegen rund 11 px; die Beträge in den Feldern wirkten deutlich zu groß. Jetzt erben die Felder die Tabellenschrift. Die Schrift passt sich der Breite der Karte an: bis 1000 px 10,8 px, ab 1000 px 11,5 px. Im Handy-Layout sind Zellabstand (8 → 5 px), Feldbreite (5,2 → 4,6 em) und Namensspalte (8,5 → 8 em) enger, sodass mehr Monate ins Bild passen. Auf dem Desktop haben die Felder jetzt eine feste Breite (7 em); vorher bestimmte die Standardbreite der Felder die Spalten, die Tabelle wurde breiter als die Karte und scrollte seitlich.

**Beim Update beachten:** `finanzen-grid-card.js` nach `/config/www/` kopieren, `?v=` in der Ressource erhöhen, hart neu laden.

## November 2026 (Eine Eingabemaske für alles)

- **Reiter Erfassen ist der einzige Einstieg für neue Einträge.** Bisher gab es zwei Wege: „Erfassen“ legte eine echte Buchung an (zählt in E&A, aber nicht im bankverankerten Stand der Tagesvorschau), „Tage → Vormerken“ eine Vormerkung. Das führte zu abweichenden Ständen. Jetzt gibt es eine Maske (Konto, Art, Datum, Betrag, Händler/Notiz, Wiederholung, optional Kategorie) und den Knopf **Erfassen** (`pyscript.finanzen_erfassen`), der nach Kontotyp entscheidet: Girokonto, Gemeinschaftskonto und Extra-Konten mit Gegenkonto (`GEGENKONTO`) werden **vorgemerkt** (zählen sofort im Stand, verschwinden bei Bankumsatz, zählen nie in E&A), Bargeld und Karten ohne Bankanbindung werden **direkt gebucht**. Eine Wiederholung gibt es nur bei vorgemerkten Konten, sonst meldet der Dienst einen Fehler (steht im Home-Assistant-Log).
- **Reiter Tage:** Die Vormerk-Maske entfällt; stattdessen ein Hinweis und ein Knopf „Neuer Eintrag (Reiter Erfassen)“ (Desktop und mobil). Löschen (✕) und Datum ändern (📅) bleiben in der Liste „Geplant & vorgemerkt“.
- **Konto-Dialog:** Die Aktion „Serie / Buchung vormerken“ entfällt (sie führte in die entfallene Maske); „Umsatz erfassen“ heißt jetzt „Umsatz erfassen / vormerken“.
- **Technik:** neue Funktion `vormerkbar(con, konto)` in `finanzen/finanzen_geplant.py` (Test `test_vormerkbar_nach_kontotyp`); `finanzen_geplant_neu` hat den Parameter `kategorie` (leer = automatisch); neuer Dienst `finanzen_erfassen` in `pyscript/finanzen_geplant.py`; `tools/dashboard_bauen.py` und `dashboard/finanzen-mobil.yaml` angepasst.

**Beim Update beachten:** `finanzen_geplant.py` nach `/config/finanzen/` **und** `/config/pyscript/` (zwei verschiedene Dateien gleichen Namens), `finanzen-konto-card.js` nach `/config/www/` (`?v=` in der Ressource erhöhen), `pyscript.reload` mit `global_ctx: "*"`, beide Dashboards neu einfügen (`dashboard/finanzen-dashboard.yaml`, `dashboard/finanzen-mobil.yaml`), hart neu laden. Vorher Datenbank sichern. Wer eigene Karten auf `pyscript.finanzen_formular_buchen` oder `pyscript.finanzen_geplant_neu` verdrahtet hat, stellt sie auf `pyscript.finanzen_erfassen` um.

## November 2026 (Statistik)

- **Neuer Reiter Statistik:** Echte Umsätze nach Gegenpartei auswerten. Gegenparteien per Suche wählen (neue Wahl ersetzt die bisherige, mit dem Schalter „kombinieren“ lässt sich ergänzen) oder per Stichwort suchen (auf Wunsch auch im Verwendungszweck). Konten sind wählbar, Standard ist das Girokonto. Ergebnis: Summe und Durchschnitt pro Woche, Monat, Quartal und Jahr für einen frei wählbaren Zeitraum, dazu „laufendes Jahr“ und „12 Monate rollierend“. Einzelne Gegenparteien lassen sich aus der Auswahl aussortieren. Auswahlen können unter einem Namen gespeichert, umbenannt und gelöscht werden und rechnen beim Laden mit den neuesten Umsätzen. Umbuchungen und Vormerkungen zählen nie mit, Rückzahlungen mindern die Ausgaben.
- **Neue Dateien:** `finanzen/finanzen_statistik.py` (Logik), `pyscript/finanzen_statistik.py` (zehn Dienste mit Rückgabewert, `pyscript.finanzen_stat_*`), `www/finanzen-statistik-card.js` (Karte `custom:finanzen-statistik-card`, Ressource `/local/finanzen-statistik-card.js?v=5`, JavaScript-Modul). Neue Tabelle `statistiken` (wird automatisch angelegt). Das Dashboard hat den Reiter Statistik hinter Umsätze, das mobile Dashboard eine Unterseite über „Mehr“. Tests: `tests/test_statistik.py`.

**Beim Update beachten:** `finanzen_statistik.py` nach `/config/finanzen/` **und** `/config/pyscript/` (zwei verschiedene Dateien gleichen Namens), `finanzen-statistik-card.js` nach `/config/www/` und als Ressource eintragen, `pyscript.reload` mit `global_ctx: "*"`, Dashboards neu einfügen (`dashboard/finanzen-dashboard.yaml`, `dashboard/finanzen-mobil.yaml`) bzw. den Reiter ergänzen, hart neu laden. Die Statistik zählt nur Umsätze, die in der Datenbank stehen: Reicht die Historie weniger weit zurück als ein Fenster, fällt dessen Durchschnitt entsprechend niedrig aus; die Karte zeigt dann den Hinweis „Daten erst ab TT.MM.JJJJ“. Unter dem Ergebnis listet die Karte die **Einzelumsätze** der Auswahl (neueste zuerst, Datum, Betrag, Gegenpartei, Verwendungszweck, Notiz der Buchung, Konto und – wie in der Umsatzliste – ein 🛒-Link zur Amazon-Bestellung, wenn Amazon/AMZN und eine Bestellnummer vorkommen; Dienst `finanzen_stat_umsaetze`, höchstens 300 Zeilen): auf breiter Karte ausgeklappt, schmal (Handy) eingeklappt. Die Stichwortsuche findet Umlaute auch in der Schreibweise der Banken („bäcker“ findet „BAECKER“).

## November 2026 (mobiles Dashboard, Schnittstelle, Zustandsspeicher)

- **Mobiles Dashboard `finanzen-mobil`:** Neue Datei `dashboard/finanzen-mobil.yaml` (13 Ansichten, einspaltig, nur Scrollen nach oben/unten). Haupt-Reiter: Übersicht, Erfassen, Prüfen, Umsätze, Wochen, Tage, Mehr; Unterseiten (mit Zurück-Pfeil) von „Mehr“: Simulator, E&A, Tabellen, Kredit, Zahlungsdienste, Bank. Neue Datei `www/finanzen-mobil-nav.js` (Ressource `/local/finanzen-mobil-nav.js?v=1`) lenkt die Links der Konto-Kachel auf das mobile Dashboard um.
- **Schnittstelle für Handy und App:** Neue Dienste mit Rückgabewert in `pyscript/finanzen_app.py` (`finanzen_app_uebersicht`, `finanzen_app_katalog`, `finanzen_app_lesen`, `finanzen_app_buchen`) mit der Logik in `finanzen/finanzen_app.py`. Buchen ist idempotent über eine `eingabe_id` (neue Tabelle `app_eingaben`, wird automatisch angelegt). Siehe `docs/ARCHITEKTUR.md`.
- **Große Attribute raus aus dem Zustandsspeicher:** Die Listen von `sensor.finanzen_umsaetze`, `sensor.finanzen_pruefen` und `sensor.finanzen_fach` (zusammen rund 850 KB) liegen als JSON in `/config/finanzen/cache/`. Neue Karte `www/finanzen-grid-card-q.js` (`custom:finanzen-grid-card-q`, Option `quelle`) holt sie per Dienst. `tools/dashboard_bauen.py` setzt die neue Karte für diese drei Tabellen automatisch ein. Geändert: `finanzen_umsaetze.py`, `finanzen_pruefen.py`, `finanzen_fach.py` (Verzeichnis `pyscript/`).

**Beim Update beachten:** `finanzen_app.py` nach `/config/finanzen/` **und** `/config/pyscript/` (zwei verschiedene Dateien gleichen Namens), die drei geänderten Pyscript-Dateien nach `/config/pyscript/`, `finanzen-grid-card-q.js` und `finanzen-mobil-nav.js` nach `/config/www/` und als Ressourcen eintragen (**`finanzen-grid-card-q.js` nach `finanzen-grid-card.js`**), `pyscript.reload` mit `global_ctx: "*"`, danach `pyscript.finanzen_aktualisieren` (schreibt die Cache-Dateien), Desktop-Dashboard neu einfügen (`dashboard/finanzen-dashboard.yaml`), hart neu laden. Wer die Karten von Hand angepasst hat: Karten für `sensor.finanzen_umsaetze`/`_pruefen`/`_fach` auf `type: custom:finanzen-grid-card-q` mit `quelle: umsaetze|pruefen|fach` umstellen. Recorder-Ausschlüsse aus `configuration.example.yaml` prüfen (Neustart nötig).

## November 2026 (Fach-Tabellen: Umbuchungen)

- **Zahlungserkennung ignoriert Umbuchungen:** In den Fach-Tabellen („Diverse Rückstellungen“, „Abos“) galt bisher auch eine Umbuchung zwischen eigenen Konten mit gleichem Betrag als bezahlte Position und färbte sie grün. Buchungen der Kategorie `umbuchung` zählen jetzt nie als Zahlung. Geändert: `finanzen/finanzen_fach.py` (Funktion `_erkennung`).

**Beim Update beachten:** `finanzen_fach.py` nach `/config/finanzen/`, danach `pyscript.reload` mit `global_ctx: "*"`.

## November 2026 (Tage: Klappblöcke, Gegenkonto)

- **Reiter Tage neu angeordnet:** Tagesvorschau und „Geplant & vorgemerkt“ stehen auf großen Bildschirmen nebeneinander (mobil untereinander), „Erkannte Serien“ darunter. Jeder Block lässt sich über den Pfeil auf- und zuklappen; der Zustand wird je Browser gemerkt. Eingabemaske und Knopf „Vormerken“ stehen jetzt vor der Tabelle. Neue Karte `www/finanzen-klapp-card.js` (Ressource `/local/finanzen-klapp-card.js?v=1`, JavaScript-Modul). In „Geplant & vorgemerkt“ steht der Betrag in Spalte 2.
- **Abgänge von Extra-Konten (optional):** Wer Konten ohne Bankanbindung führt (z. B. Rücklagen), trägt sie in `finanzen_geplant.GEGENKONTO` ein (Extra-Konto → Konto, auf das das Geld fließt). Ein dort vorgemerkter Abgang erscheint dann automatisch als Zugang auf dem Gegenkonto (Tagesvorschau), der Abgleich sucht den echten Umsatz mit umgekehrtem Vorzeichen auf diesem Konto, und der Simulator rechnet den Abgang dem Extra-Konto zu. Standard ist leer, dann ändert sich nichts. Grenze: Der Abgleich läuft nur über den Betrag (bzw. Empfänger-Stichwort); gespiegelt werden nur Abgänge.

**Beim Update beachten:** `finanzen_geplant.py`, `finanzen_tag.py`, `finanzen_sim.py` nach `/config/finanzen/`, `finanzen-klapp-card.js` nach `/config/www/` und als neue Ressource eintragen, Dashboard neu einfügen (`dashboard/finanzen-dashboard.yaml`), `pyscript.reload` mit `global_ctx: "*"`, hart neu laden.

## November 2026 (E&A)

- **E&A: Positionen verlinkt:** Jede Position, deren Plan aus einer Fach-Tabelle kommt (z. B. „Rückstellungen sonstige Ausgaben“ → „Diverse Rückstellungen“, „Rückstellungen Abos“ → „Abos“), ist ein Link. Er öffnet den Reiter Tabellen im selben Jahr und mit der passenden Tabelle. Die Zuordnung kommt aus dem neuen Sensor `sensor.finanzen_fach_ziele` (`pyscript/finanzen_fach_ziele.py`, Kategorie → Tabelle).
- **E&A: Tabellen aufklappbar:** Jede Jahrestabelle ist ein Block mit Überschrift, der sich auf- und zuklappen lässt; der Zustand wird im Browser gemerkt. Die bisherigen Überschriftenkarten entfallen (die Überschrift steckt im Block); `dashboard_bauen.py` erzeugt das neu.

**Beim Update beachten:** `finanzen_tab.jinja` und `finanzen_ea.jinja` nach `/config/custom_templates/`, `finanzen_fach_ziele.py` nach `/config/pyscript/`, `finanzen-ea-sticky.js` und `finanzen-fach-sync.js` nach `/config/www/` (die `?v=…` beider Ressourcen erhöhen), `sensor.finanzen_fach_ziele` bei den Recorder-Excludes eintragen, dann `pyscript.reload` mit `global_ctx: "*"`, `homeassistant.reload_custom_templates` und das Dashboard (E&A-Reiter) neu einfügen; hart neu laden.

## November 2026 (Umsatzliste mobil)

- **Umsatzliste:** Beim Öffnen steht immer der aktuelle Monat und „neueste zuerst“ (die Sortierung wird nicht mehr im Browser gespeichert). Aus dem Konto-Dialog („Alle Buchungen“, „Ist“) kommt der aktuelle Monat zusammen mit dem Konto an. Neue Spaltenreihenfolge: Datum, Betrag, Gegenpartei / Text (zweizeilig: Zeile 1 Gegenpartei, Zeile 2 Text), Kategorie, Konto, Art. Neue Spaltenoption `zwei: true` in `finanzen-grid-card.js`; `finanzen_umsaetze.py` trennt Gegenpartei und Text mit einem Zeilenumbruch.
- **Notizen je Buchung (neu im Repo):** Spalte „Notiz“ in Umsätze und Prüfen, direkt hinter dem Text. Tipp auf eine Zeile öffnet einen Dialog zum Bearbeiten (Speichern ändert nur die Notiz); bei Amazon-Buchungen mit Bestellnummer gibt es einen Link zur Bestellung; das Suchfeld findet Notizen. Neue Dateien: `www/finanzen-notiz.js`, `pyscript/finanzen_buchung_notiz.py`; neuer Sensor `sensor.finanzen_buchung_notizen` (bei den Recorder-Excludes eintragen). Die Notiz liegt in der vorhandenen Spalte `buchungen.notiz`.
- **Konto-Dialog:** „Geplant“ klappt den aktuellen Monat auf (vorher den nächsten). Der Reiter „Ist“ zeigt direkt im Dialog die gebuchten Umsätze von heute plus die zwei davor, darunter den Knopf zur Umsatzliste.

**Beim Update beachten:** `finanzen_umsaetze.py` nach `/config/finanzen/`, `finanzen-grid-card.js`, `finanzen-konto-card.js` und `finanzen-umsatz-sort.js` und neu `finanzen-notiz.js` nach `/config/www/` kopieren, `pyscript/finanzen_buchung_notiz.py` nach `/config/pyscript/`, `finanzen-notiz.js` als neue Ressource eintragen (die `?v=…` der anderen erhöhen), `pyscript.reload` mit `global_ctx: "*"`, hart neu laden.

## November 2026 (Planspiel)

- **Neuer Reiter „Simulator“ (Planspiel):** Was wäre, wenn sich mein Plan ändert? Auf den Fach-Tabellen: Tabelle → Position → Aktion (Betrag ändern, erhöhen/senken, Position hinzufügen/entfernen, Ø p.M. setzen) → Monat → Gilt (nur dieser Monat, bis Jahresende, dauerhaft) → Betrag. Ergebnisseiten: *Frei verfügbar* je Monat (mit Pro Woche, Zum Vormonat, Rest nach Lebenshaltung), *Gesamtausgaben* (der umgekehrte Blick), *Betroffene Tabellen*, *Änderungen*. Regeln wie in den Tabellen: Wirkung erst ab dem Folgemonat, von Hand korrigierte Planwerte bleiben unberührt. Im Planspiel neue Positionen heißen „… (Planspiel)“ und lassen sich weiter ändern; „Position hinzufügen“ mit vorhandener Position wird automatisch zu „Betrag ändern“. Statuszeile (`sensor.finanzen_planspiel_status`) zeigt, ob ein Eintrag angelegt oder abgelehnt wurde. Rückgängig: einzeln, letzte Änderung oder alles. Verändert keine echten Daten. Neue Dateien: `finanzen/finanzen_planspiel.py`, `pyscript/finanzen_planspiel.py`; neue Tabelle `planspiel_eintrag` (automatisch), neue Helfer `finanzen_ps_*`, neuer Reiter in `dashboard_bauen.py`.
- **Kontostand-Simulation im Reiter Simulator:** Simulierte Umsätze und Umbuchungen (Szenarien, einmalig/monatlich/vierteljährlich/halbjährlich/jährlich, Anzahl Wiederholungen) auf die aktuellen Kontostände plus bestehende Planung; Ergebnis je Konto und gesamt ohne/mit Simulation, Zeithorizont 1 bis 12 Monate, tiefster Stand mit Datum. Verändert keine echten Daten (eigene Tabellen `sim_szenarien`, `sim_posten`, `sim_plan`). Neue Dateien: `finanzen/finanzen_sim.py`, `pyscript/finanzen_sim.py`; neue Helfer `finanzen_sim_*`; neuer Sensor `sensor.finanzen_sim` (bei den Recorder-Excludes eintragen).
- Die Zuordnung geplanter Umsätze zu Extra-Konten ohne Bankanbindung (Sparaufträge, Gegenbuchungen) braucht ein eigenes Modul `finanzen_extra.py`, das nicht Teil dieser Vorlage ist. Ohne das Modul bleibt der Stand dieser Konten auf dem aktuellen Wert, der Simulator läuft sonst unverändert.

**Beim Update beachten:** die vier Dateien (`finanzen_planspiel.py` und `finanzen_sim.py`, jeweils in `finanzen/` und `pyscript/`) kopieren, `config/packages/finanzen_helpers.yaml` um die `finanzen_ps_*`- und `finanzen_sim_*`-Helfer ergänzen, die drei neuen Sensoren bei den Recorder-Excludes eintragen, danach `pyscript.reload` mit `global_ctx: "*"` und das Dashboard neu einfügen.

## November 2026

- **Abgleich geplanter Einträge (Fehler behoben):** Wiederkehrende Einträge suchen den echten Bankumsatz mit 3 % Toleranz und nahmen bisher den *ältesten* passenden Umsatz. So belegte z. B. „Rückstellung −120 €“ den Umsatz „−118,40 €“ eines anderen Vertrags vom Vormonat, rückte nicht weiter und blieb als „Vorgemerkt“ stehen, obwohl der echte Umsatz (−120 €) da war. Jetzt gibt es zwei Durchgänge: erst überall exakter Betrag, danach Toleranz nur für Wiederkehrende (Preisänderungen); unter mehreren Treffern gewinnt der betragsnächste, bei Gleichstand der zeitlich nächste. Test: `tests/test_abgleich.py`.
- **Umsatzliste: Filter Jahr und Monat:** Eigene Zeile unter dem Suchfeld mit Jahr-Knöpfen und Monats-Knöpfen (jeweils Mehrfachauswahl, ohne Auswahl = alles), dazu „Dieser Monat“ und „Zurücksetzen“. Arbeitet zusammen mit Suche, Konto-/Ist-Auswahl und Sortierung; die Zeilenzahl zeigt alle Filter gemeinsam. Steckt in `finanzen-umsatz-sort.js` (Kartenoption `datum_sort: true`), keine neue Ressource.
- **Abgleich nach Empfänger:** Geplante Einträge mit schwankendem Betrag (Strom, Fitnessstudio, Telefon) bekommen ein Empfänger-Stichwort (✎ in der Tabelle „Geplant & vorgemerkt“, Dienst `pyscript.finanzen_geplant_empfaenger`, neue Spalte `geplant.empfaenger`, wird automatisch angelegt). Ein Bankumsatz mit diesem Stichwort in Gegenpartei oder Verwendungszweck gilt als Gegenstück, auch bei anderem Betrag; der Planbetrag bleibt unverändert. Reihenfolge: exakter Betrag, dann Stichwort, dann 3 % Toleranz. Ohne Umsatz rückt ein wiederkehrender Eintrag mit Stichwort erst nach 20 statt 10 Tagen still weiter. Neue Spalte „Empfänger“ in der Tabelle.

**Beim Update beachten:** `finanzen_geplant.py` nach `/config/finanzen/` kopieren, `pyscript/finanzen_geplant.py` nach `/config/pyscript/`, `finanzen-umsatz-sort.js` und `finanzen-geplant-datum.js` nach `/config/www/` und die Ressourcen-URLs beider Dateien (`?v=…`) um eins erhöhen; danach `pyscript.reload` mit `global_ctx: "*"` und hart neu laden (Strg+F5).

## Oktober 2026 (Update)

- **Umsätze:** Die Liste zeigt jetzt auch alles Geplante bis rund ein Jahr voraus: wiederkehrende Einträge bei jedem Termin, erkannte Serien und Überweisungen zwischen den eigenen Konten ("Geplant (Serie)", "Geplant (Gegenbuchung)" …). Sobald der echte Bankumsatz da ist, verschwindet der geplante Eintrag. Grenzen: 150 Tage Rückblick, 335 Tage Vorschau, 2500 Zeilen auf "Alle".
- **Sortierung:** Auswahl "Datum: neueste / älteste zuerst" in der Umsatzliste (`finanzen-umsatz-sort.js`, Kartenoption `datum_sort: true`).
- **Datum ändern:** Bei geplanten/vorgemerkten Umsätzen (Reiter Tage) gibt es neben ✕ einen 📅-Knopf (`finanzen-geplant-datum.js`, Dienst `pyscript.finanzen_geplant_datum`).
- **Tabellen:** Positionen entfernen ist jetzt jahresgenau ("ab Jahr X"); frühere Jahre behalten die Position samt Werten. Dazu Dropdown "Vorhandene Position" und "Entfernen ab Jahr"; beide folgen der angezeigten Tabelle und dem Jahr (`finanzen-fach-sync.js`). Neue Spalte `fach_zeilen.bis_jahr` (wird automatisch angelegt). Neue Helfer: `input_select.finanzen_fach_position_auswahl`, `input_select.finanzen_fach_jahr` (in `finanzen_helpers.yaml`).
- **Zahlen:** Beträge und Prozent überall mit zwei Nachkommastellen (Tabellenkarte, Jinja-Makros inkl. neuem `pct`, Sensor-Zustände als Text, Diagramme, flex-table-Spalten). Ganzzahlen wie Raten bleiben ohne Nachkommastellen.
- **Konto-Kacheln:** Neue Karte `custom:finanzen-konto-card` (`finanzen-konto-card.js`): Tipp auf eine Konto-Kachel der Übersicht öffnet einen Dialog mit passenden Aktionen (Tagesvorschau, zu prüfende Buchungen, Alle Buchungen als Reiter „Geplant | Ist“, Vormerken, Umsatz erfassen, Kontostand/Kassensturz, Bankverbindung erneuern). Der Dialog gibt Konto-Filter an Prüfen/Umsätze weiter; die Umsatzliste bekommt die Auswahlen „Konto“ und „Ist / geplant“. Konten im Block `KONTEN` der Datei anpassen.
- **Tabellen:** Die Auswahl „Tabelle“ (`input_select.finanzen_fach_tabelle`) wird jetzt von Pyscript aus den vorhandenen Fach-Tabellen gefüllt; vorher blieb sie bei „(noch keine)“ und „Position hinzufügen/entfernen“ war in einer frischen Installation nicht benutzbar.
- **Mobil (Hochformat):** Tabellen: Die erste Spalte ist auf dem Handy fest 8,5 em breit, Eingabefelder haben feste Breite; vorher dehnte ein Eingabefeld die erste Spalte auf die ganze Breite und die Monate waren nicht sichtbar. E&A: Das Markdown von HA entfernt `style`-Attribute, daher war die erste Spalte nicht fixiert. Neue Datei `finanzen-ea-sticky.js` setzt die Styles per Skript (erste Spalte und Kopfzeile bleiben stehen, nur die Monate scrollen).
- **Demo/Screenshots:** Der Hinweis „Bankverbindung erneuern“ in der Konto-Kachel erscheint nur noch, wenn eine Bank eingerichtet ist (nicht bei „Nicht verbunden“). Die Prognose-Grafik zeigt Achse und Tooltip mit deutschem Zahlenformat (`37.120,51`).
- **Dashboard-Generator:** `tools/dashboard_bauen.py` erzeugt die neuen Felder; `dashboard/finanzen-dashboard.yaml` neu erzeugt.

**Beim Update beachten:** Die fünf neuen JS-Dateien (inkl. `finanzen-ea-sticky.js`) als Ressourcen eintragen, bei `finanzen-grid-card.js` die Versionsnummer erhöhen, danach `pyscript.reload` mit `global_ctx: "*"` (sonst lädt Pyscript die geänderten Module nicht neu), Dashboard neu einfügen und hart neu laden (Strg+F5).
