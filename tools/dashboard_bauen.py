"""Erzeugt dashboard/finanzen-dashboard.yaml (Lovelace-Dashboard im Sections-Layout) aus Bausteinen.

Aufruf:  python3 tools/dashboard_bauen.py
Voraussetzungen im HA: HACS-Karten apexcharts-card und flex-table-card sowie www/finanzen-grid-card.js, www/finanzen-grid-card-q.js, www/finanzen-konto-card.js und www/finanzen-klapp-card.js und www/finanzen-statistik-card.js und www/finanzen-haendler-card.js (siehe README).
Konten-IDs (giro, gemeinschaft, tagesgeld) und Namen oben anpassen, falls du andere Konten verwendest.
"""
import json
import os

import yaml

KONTEN = [  # Konto-ID, Anzeigename, Linienfarbe in der Prognose
    ("giro", "Girokonto", "#2196f3"),
    ("gemeinschaft", "Gemeinschaftskonto", "#795548"),
    ("tagesgeld", "Tagesgeld", "#ff9800"),
]
JAHRE = (2026, 2027)   # Jahre der E&A-Ansichten


# Zahlenformat deutsch (Tausenderpunkt, Dezimalkomma) für Achse und Tooltip von apexcharts-card
DE_ZAHL = "EVAL:function(v){return v==null?'':Number(v).toLocaleString('de-DE',{minimumFractionDigits:2,maximumFractionDigits:2})}"

def heading(text, icon, **kw):
    return {"type": "heading", "heading": text, "heading_style": "title", "icon": icon, **kw}


def md(content, **kw):
    return {"type": "markdown", "content": content, **kw}


def text(content):
    return {"type": "markdown", "text_only": True, "content": content}


def entities(*pairs, title=None):
    d = {"type": "entities", "state_color": False,
         "entities": [e if isinstance(e, dict) else {"entity": e, "name": n} for e, n in pairs]}
    if title:
        d["title"] = title
    return d


def knopf(icon, label, dienst, frage=None, data=None, tap_action=None, **kw):
    if tap_action is not None:
        return {"type": "shortcut", "icon": icon, "label": label, "tap_action": tap_action, **kw}
    a = {"action": "perform-action", "perform_action": dienst}
    if frage:
        a["confirmation"] = {"text": frage}
    if data:
        a["data"] = data
    return {"type": "shortcut", "icon": icon, "label": label, "tap_action": a, **kw}


def navigieren(pfad):
    return {"action": "navigate", "navigation_path": f"/finanzen-dashboard/{pfad}"}


# flex-table-card: Beträge immer mit zwei Nachkommastellen (deutsches Format)
EUR_MODIFY = "typeof x === 'number' ? x.toLocaleString('de-DE', {minimumFractionDigits: 2, maximumFractionDigits: 2}) : x"


def gitter(*karten, spanne=1):
    return {"type": "grid", "column_span": spanne, "cards": list(karten)}


def klapp(schluessel, kopf, *karten):
    """Auf- und zuklappbarer Block (www/finanzen-klapp-card.js): die erste Karte ist die Kopfzeile, die übrigen klappen weg."""
    return {"type": "custom:finanzen-klapp-card", "key": schluessel, "cards": [kopf, *karten], "grid_options": {"columns": "full"}}


# Große Tabellen liegen nicht als Sensor-Attribut, sondern als JSON-Cache; die Karte finanzen-grid-card-q holt sie per Dienst
CACHE_QUELLEN = {"sensor.finanzen_umsaetze": "umsaetze", "sensor.finanzen_pruefen": "pruefen", "sensor.finanzen_fach": "fach"}


def tabelle(entity, dienst=None, **kw):
    d = {"type": "custom:finanzen-grid-card", "entity": entity, "pages": "seiten", "nav": "tabs",
         "grid_options": {"columns": "full"}}
    if entity in CACHE_QUELLEN:
        d["type"] = "custom:finanzen-grid-card-q"
        d["quelle"] = CACHE_QUELLEN[entity]
    if dienst:
        d["service"] = dienst
    d.update(kw)
    return d


def offset_badges(helper):
    def b(icon, text_, aktion, daten=None):
        t = {"action": "perform-action", "perform_action": aktion, "target": {"entity_id": helper}}
        if daten:
            t["data"] = daten
        return {"type": "button", "icon": icon, "text": text_, "tap_action": t}
    return [b("mdi:chevron-left", "Zurück", "input_number.decrement"),
            b("mdi:calendar-today", "Heute", "input_number.set_value", {"value": 0}),
            b("mdi:chevron-right", "Vor", "input_number.increment")]


# ------------------------------------------------------------------ Ansichten
def uebersicht():
    kacheln = [{"type": "tile", "entity": "sensor.finanzen_pruefen", "name": "Umsätze zu prüfen", "icon": "mdi:tray-full",
                "grid_options": {"columns": 6}, "tap_action": navigieren("pruefen")},
               md("{% set fehlt = state_attr('sensor.finanzen_gesamt', 'ohne_saldo') %}**Noch ohne Kontostand:** "
                  "{{ fehlt | join(', ') }}. Diese Konten fehlen in Gesamt und Prognose. Startwert unter **Erfassen → "
                  "Kontostand setzen** hinterlegen – nach dem Bank-Sync kommen die Stände automatisch.",
                  visibility=[{"condition": "template",
                               "value_template": "{{ state_attr('sensor.finanzen_gesamt', 'ohne_saldo') | count > 0 }}"}]),
               {"type": "tile", "entity": "sensor.finanzen_gesamt", "name": "Liquidität gesamt", "icon": "mdi:wallet",
                "grid_options": {"columns": 6}},
               {"type": "tile", "entity": "sensor.finanzen_frei_verfuegbar", "name": "Frei verfügbar (Monat)",
                "icon": "mdi:cash-check", "grid_options": {"columns": 6}}]
    # Konto-Kacheln: Tipp öffnet einen Aktionsdialog (www/finanzen-konto-card.js, Konten dort im Block KONTEN anpassen)
    for kid, name, _ in KONTEN:
        kacheln.append({"type": "custom:finanzen-konto-card", "konto": kid, "grid_options": {"columns": 6},
                        "card": {"type": "tile", "entity": f"sensor.finanzen_saldo_{kid}", "name": name,
                                 "state_content": ["state", "stand"]}})
    kacheln += [{"type": "custom:finanzen-konto-card", "konto": "bargeld", "grid_options": {"columns": 6},
                 "card": {"type": "tile", "entity": "sensor.finanzen_saldo_bargeld", "name": "Bargeld", "icon": "mdi:cash",
                          "state_content": ["state", "stand"]}}]
    serien = [{"color": "#4caf50", "data_generator": "return entity.attributes.reihen.gesamt;",
               "entity": "sensor.finanzen_prognose_reihen", "name": "Gesamt (bekannte Konten)", "opacity": 0.25,
               "show": {"in_header": False, "legend_value": False}, "stroke_width": 3, "type": "area", "unit": "€"}]
    for kid, name, farbe in KONTEN:
        serien.append({"color": farbe, "data_generator": f"return entity.attributes.reihen.{kid};",
                       "entity": "sensor.finanzen_prognose_reihen", "name": name,
                       "show": {"in_header": False, "legend_value": False}, "stroke_width": 2, "unit": "€"})
    monat = ("{% from 'finanzen.jinja' import eur %}{% set s = 'sensor.finanzen_monat' %}{% set off = state_attr(s, 'offset') | int(0) %}"
             "{% set g = state_attr(s, 'gruppen') %}## {{ states(s) }}\n{{ 'Rückblick' if off < 0 else ('Prognose' if off > 0 else 'Aktueller Monat') }}"
             " · {{ state_attr(s, 'plan_quelle') }}\n\n<table><tr><th></th><th align=\"right\">Plan</th><th align=\"right\">Ist</th></tr>"
             "<tr><td>Einnahmen</td><td align=\"right\">{{ eur(state_attr(s, 'einnahmen')) }}</td><td align=\"right\">"
             "{{ eur(g.einnahme.ist) if g.einnahme is defined else '–' }}</td></tr><tr><td>Fixkosten & Umbuchungen</td>"
             "<td align=\"right\">{{ eur(state_attr(s, 'fixkosten')) }}</td><td></td></tr><tr><td><b>Frei verfügbar</b></td>"
             "<td align=\"right\"><b>{{ eur(state_attr(s, 'frei_verfuegbar')) }}</b></td><td></td></tr><tr><td><b>Spielraum (inkl. pers. Budget)</b></td><td align=\"right\"><b>{{ eur(state_attr(s, 'spielraum')) }}</b></td><td></td></tr><tr><td>Variable Ausgaben</td>"
             "<td align=\"right\">{{ eur(state_attr(s, 'variabel_plan')) }}</td><td align=\"right\">{{ eur(state_attr(s, 'variabel_ist')) }}</td></tr>"
             "<tr><td><b>Rest</b></td><td align=\"right\"><b>{{ eur(state_attr(s, 'rest_nach_variabel')) }}</b></td><td></td></tr></table>")
    salden = ("{% from 'finanzen.jinja' import eur %}{% set sal = state_attr('sensor.finanzen_monat', 'salden') %}"
              "{% set namen = state_attr('sensor.finanzen_prognose', 'konten') %}**Kontostände zum Monatsende**\n\n{% if sal %}<table>"
              "{% for kid, wert in sal.konten.items() %}<tr><td>{{ namen[kid] if kid in namen else kid }}</td><td align=\"right\">{{ eur(wert) }}</td></tr>"
              "{% endfor %}<tr><td><b>Gesamt (bekannte Konten)</b></td><td align=\"right\"><b>{{ eur(sal.gesamt) }}</b></td></tr></table>"
              "{% else %}Für diesen Monat liegen keine Kontostände vor.{% endif %}")
    gruppen = ("{% from 'finanzen.jinja' import eur %}{% set g = state_attr('sensor.finanzen_monat', 'gruppen') %}**Aufteilung nach Gruppen** · "
               "{{ states('sensor.finanzen_monat') }}\n\n<table><tr><th align=\"left\">Gruppe</th><th align=\"right\">Plan</th><th align=\"right\">Ist</th></tr>"
               "{% for key in ['einnahme', 'fixkosten', 'gk_umlage', 'rueckstellung', 'sparen', 'kredit', 'erstattung', 'variabel'] %}{% if key in g %}"
               "<tr><td>{{ g[key].name }}</td><td align=\"right\">{{ eur(g[key].plan) }}</td><td align=\"right\">{{ eur(g[key].ist) }}</td></tr>"
               "{% endif %}{% endfor %}</table>")
    return {"title": "Übersicht", "path": "uebersicht", "icon": "mdi:view-dashboard", "type": "sections", "max_columns": 3,
            "sections": [
                {"type": "grid", "column_span": 3, "cards": [heading("Kontostände", "mdi:bank")] + kacheln},
                {"type": "grid", "column_span": 2, "cards": [heading("Prognose", "mdi:chart-line"), {
                    "type": "custom:apexcharts-card", "graph_span": "37month", "span": {"start": "month"},
                    "grid_options": {"columns": "full", "rows": "auto"},
                    "header": {"show": True, "show_states": False, "title": "Kontostands-Prognose (36 Monate)"},
                    "now": {"show": True, "label": "Heute"},
                    "yaxis": [{"decimals": 2, "apex_config": {"labels": {"formatter": DE_ZAHL}}}],
                    "apex_config": {"chart": {"height": 340}, "legend": {"show": True, "position": "bottom"},
                                    "tooltip": {"x": {"format": "MMM yyyy"}, "y": {"formatter": DE_ZAHL}}}, "series": [dict(s, float_precision=2) for s in serien]}]},
                {"type": "grid", "column_span": 1, "cards": [
                    {**heading("Monatsblick", "mdi:calendar-month"), "badges": offset_badges("input_number.finanzen_monat_offset")},
                    md(monat), md(salden)]},
                {"type": "grid", "column_span": 1, "cards": [heading("Aufteilung", "mdi:chart-donut"), md(gruppen)]},
                {"type": "grid", "column_span": 3, "cards": [
                    heading("Notizen fürs neue Budget", "mdi:note-edit-outline"),
                    text("Hier sammelst du Änderungen fürs nächste Budget. Am 15. Oktober legt Home Assistant das neue Budget auf Basis "
                         "des Vorjahres an und schickt dir die offenen Notizen aufs Handy."),
                    entities(("input_text.finanzen_notiz", "Neue Notiz")),
                    knopf("mdi:content-save", "Notiz speichern", "pyscript.finanzen_notiz_neu"),
                    tabelle("sensor.finanzen_notizen", "pyscript.finanzen_notiz_erledigt")]},
                {"type": "grid", "column_span": 3, "cards": [
                    heading("Datensicherung", "mdi:database-check"),
                    {"type": "tile", "entity": "sensor.finanzen_sicherung", "name": "Letzte Sicherung", "icon": "mdi:database-check",
                     "grid_options": {"columns": 6}, "state_content": ["state", "zeit"]},
                    knopf("mdi:database-arrow-up", "Jetzt sichern", "pyscript.finanzen_sicherung", data={"zusatz": "manuell"},
                          grid_options={"columns": 6}),
                    text("Die Finanzdatenbank wird jede Nacht um 3:30 Uhr gesichert. Der Knopf legt sofort eine zusätzliche Kopie an, "
                         "zum Beispiel vor größeren Änderungen.")]}]}


def tage():
    flex = {"type": "custom:flex-table-card", "entities": {"include": "sensor.finanzen_tage"}, "grid_options": {"columns": "full"},
            "columns": [{"data": "serien.id", "name": "ID", "align": "right"}, {"data": "serien.konto", "name": "Konto"},
                        {"data": "serien.name", "name": "Name"}, {"data": "serien.betrag", "name": "Betrag", "align": "right", "modify": EUR_MODIFY},
                        {"data": "serien.alle", "name": "Rhythmus"}, {"data": "serien.naechste", "name": "Nächste"},
                        {"data": "serien.status", "name": "Status"}]}
    vorschau = ("{% from 'finanzen.jinja' import eur %}{% set s = 'sensor.finanzen_tage' %}{% set ids = state_attr(s, 'namen') %}"
                "{% set konto = states('input_select.finanzen_tag_konto') %}{% if ids and konto in ids %}{% set k = state_attr(s, 'konten')[ids[konto]] %}"
                "{% set i = (k.start + (states('input_number.finanzen_tag_offset') | int(0))) | int %}{% set heute = now().strftime('%Y-%m-%d') %}"
                "{% set t0 = k.tage[i] %}**Kontostand am {{ t0.l }}{{ t0.d[:4] }}:** {{ eur(t0.s) }}\n\n{% set ns = namespace(n=0) %}"
                "<table style=\"width:100%;border-collapse:collapse\">{% for t in k.tage[i:] %}{% if t.p and ns.n < 12 %}{% set ns.n = ns.n + 1 %}"
                "<tr style=\"background:var(--secondary-background-color)\"><td><b>{{ t.l }}{% if t.d == heute %} · Heute{% endif %}</b></td>"
                "<td align=\"right\"><b>{{ eur(t.s) }}</b></td></tr>{% for p in t.p %}<tr><td>{{ p.t[:44] }}<br><small style=\"opacity:.7\">"
                "{{ p.k or 'zu prüfen' }}{% if p.a == 'serie' %} · wiederkehrend{% elif p.a == 'erwartet' %} · erwartet"
                "{% elif p.a == 'manuell' %} · eigener Eintrag{% elif p.a == 'vorgemerkt' %} · vorgemerkt{% elif p.a == 'geplant' %} · geplant{% endif %}"
                "{% if p.i is defined %} · Serie #{{ p.i }}{% endif %}</small></td><td align=\"right\" style=\"{% if p.b > 0 %}color:var(--success-color){% endif %}\">"
                "{{ eur(p.b) }}</td></tr>{% endfor %}{% endif %}{% endfor %}</table>{% else %}Noch keine Tagesvorschau verfügbar.{% endif %}")
    vorschau = vorschau.replace('<table style=', '<table width=\"100%\" style=')
    return {"title": "Tage", "path": "tage", "icon": "mdi:calendar-clock", "type": "sections", "max_columns": 3, "sections": [
        # Tagesvorschau und „Geplant & vorgemerkt“ stehen auf großen Bildschirmen nebeneinander, mobil untereinander;
        # „Erkannte Serien“ darunter über die ganze Breite. Jeder Block ist auf- und zuklappbar (finanzen-klapp-card.js).
        gitter(klapp("tage_vorschau",
                     {**heading("Tagesvorschau", "mdi:calendar-clock"), "badges": offset_badges("input_number.finanzen_tag_offset")},
                     entities(("input_select.finanzen_tag_konto", "Konto"), ("input_number.finanzen_tag_offset", "Tage ab heute (negativ = zurück)")),
                     md(vorschau))),
        gitter(klapp("tage_geplant",
                     heading("Geplant & vorgemerkt", "mdi:calendar-plus"),
                     text("Vorgemerkte Umsätze (Datum heute oder früher) mindern den Stand sofort, geplante Überweisungen und Einnahmen wirken ab ihrem Datum. "
                          "Sobald der echte Umsatz mit gleichem Betrag auf dem Konto erscheint, verschwindet der Eintrag von selbst. In E&A zählt weiter nur der echte Umsatz. Neue Einträge legst du im Reiter **Erfassen** an."),
                     knopf("mdi:calendar-plus", "Neuer Eintrag (Reiter Erfassen)", None, tap_action=navigieren("erfassen")),
                     tabelle("sensor.finanzen_geplant", "pyscript.finanzen_geplant_loeschen")), spanne=2),
        gitter(klapp("tage_serien",
                     heading("Erkannte Serien", "mdi:repeat"),
                     text("Wiederkehrende Umsätze, aus den Bankumsätzen erkannt. Ungewollte Serie: ID eintragen und sperren (zweiter Klick entsperrt)."),
                     entities(("input_number.finanzen_serie_id", "Serien-ID"), ("input_datetime.finanzen_serie_endet_ab", "Endet ab (heute/dieser Monat = sofort)")),
                     {"type": "horizontal-stack", "cards": [
                         knopf("mdi:cancel", "Serie sperren/entsperren", "pyscript.finanzen_formular_serie"),
                         knopf("mdi:refresh", "Neu erkennen", "pyscript.finanzen_tage_aktualisieren")]},
                     flex), spanne=3)]}


def erfassen():
    letzte = {"type": "custom:flex-table-card", "entities": {"include": "sensor.finanzen_buchungen"}, "grid_options": {"columns": "full"},
              "columns": [{"data": "buchungen.datum", "name": "Datum"}, {"data": "buchungen.konto", "name": "Konto"},
                          {"data": "buchungen.kategorie", "name": "Kategorie"}, {"data": "buchungen.gegenpartei", "name": "Text"},
                          {"data": "buchungen.betrag", "name": "Betrag", "align": "right", "modify": EUR_MODIFY}, {"data": "buchungen.quelle", "name": "Quelle"},
                          {"data": "buchungen.id", "name": "ID", "align": "right"}]}
    return {"title": "Erfassen", "path": "erfassen", "icon": "mdi:pencil-plus", "type": "sections", "max_columns": 3, "sections": [
        gitter(heading("Umsatz erfassen", "mdi:cash-plus"),
               text("Eine Maske für alles. **Girokonto und Gemeinschaftskonto** (sowie Extra-Konten mit Gegenkonto): Der Eintrag wird vorgemerkt, "
                    "zählt sofort im Stand der Tagesvorschau und verschwindet von selbst, sobald der Bankumsatz da ist. **Bargeld und Karten** ohne "
                    "Bankanbindung: Der Eintrag wird direkt gebucht. Eine Wiederholung gibt es nur bei vorgemerkten Konten. Kategorie leer lassen = automatisch. "
                    "**Bargeld-Einnahme mit Herkunft Girokonto:** wird als Umbuchung gebucht, die Abhebung 2 Werktage später auf dem Girokonto vorgemerkt. "
                    "**Girokonto-Ausgabe mit Karte (Visa/Girocard):** zusätzlich wird am selben Tag Kleingeld Plus (Aufrundung auf volle 5 €) vorgemerkt."),
               entities(("input_select.finanzen_buchung_konto", "Konto"), ("input_select.finanzen_buchung_art", "Art"),
                        ({"type": "conditional",
                          "conditions": [{"entity": "input_select.finanzen_buchung_konto", "state": "Bargeld"},
                                         {"entity": "input_select.finanzen_buchung_art", "state": "Einnahme"}],
                          "row": {"entity": "input_select.finanzen_buchung_herkunft",
                                  "name": "Herkunft (Girokonto = Abhebung wird vorgemerkt)"}}, None),
                        ({"type": "conditional",
                          "conditions": [{"entity": "input_select.finanzen_buchung_konto", "state": "Girokonto"},
                                         {"entity": "input_select.finanzen_buchung_art", "state": "Ausgabe"}],
                          "row": {"entity": "input_select.finanzen_buchung_zahlart",
                                  "name": "Zahlart (Karte = Kleingeld Plus wird vorgemerkt)"}}, None),
                        ("input_datetime.finanzen_buchung_datum", "Datum"), ("input_number.finanzen_buchung_betrag", "Betrag"),
                        ({"type": "custom:finanzen-haendler-card", "entity": "input_text.finanzen_buchung_text", "name": "Händler / Notiz"}, None),
                        ("input_select.finanzen_geplant_wiederholung", "Wiederholung"),
                        ("input_select.finanzen_buchung_kategorie", "Kategorie (leer = automatisch)")),
               knopf("mdi:check-circle", "Erfassen", "pyscript.finanzen_erfassen")),
        gitter(heading("Planwert korrigieren", "mdi:table-edit"),
               entities(("input_number.finanzen_plan_jahr", "Jahr"), ("input_number.finanzen_plan_monat", "Monat"),
                        ("input_select.finanzen_plan_kategorie", "Position"), ("input_number.finanzen_plan_betrag", "Neuer Monatsbetrag"),
                        ("input_boolean.finanzen_plan_bis_jahresende", "Bis Jahresende")),
               knopf("mdi:content-save", "Planwert speichern", "pyscript.finanzen_formular_planwert", "Planwert wirklich speichern?")),
        gitter(heading("Kontostand setzen", "mdi:scale-balance"),
               text("Setzt den heutigen Stand des gewählten Kontos als Startwert für die Prognose."),
               entities(("input_select.finanzen_buchung_konto", "Konto"), ("input_number.finanzen_saldo_betrag", "Kontostand heute")),
               knopf("mdi:content-save", "Kontostand speichern", "pyscript.finanzen_formular_saldo", "Kontostand wirklich speichern?")),
        gitter(heading("Kassensturz Bargeld / Firmenkarte", "mdi:cash-register"),
               text("Konto wählen (Bargeld oder Firmenkarte), den tatsächlich gezählten Bestand eintragen und speichern. Eine Differenz wird als "
                    "Sonstige Ausgaben gebucht; die Kategorie lässt sich unten ändern."),
               entities(("input_select.finanzen_buchung_konto", "Konto"), ("input_number.finanzen_saldo_betrag", "Gezählter Bestand")),
               knopf("mdi:check-circle", "Kassensturz speichern", "pyscript.finanzen_formular_kassensturz", "Kassensturz wirklich buchen?")),
        gitter(heading("Kategorie ändern", "mdi:tag-edit"),
               {"type": "tile", "entity": "sensor.finanzen_pruefen", "name": "Umsätze zu prüfen", "icon": "mdi:tray-full",
                "grid_options": {"columns": 12}, "tap_action": navigieren("pruefen")},
               text("Die ID steht in der Tabelle Letzte Buchungen. Umsätze ohne Kategorie bearbeitest du im Reiter Prüfen (Auswahl direkt in der Zeile). "
                    "Mit Regel merken gilt die Kategorie künftig für alle Umsätze dieser Gegenpartei. Fehlt eine passende Kategorie, unten einen Namen "
                    "und eine Gruppe eintragen und „Kategorie anlegen“ tippen."),
               entities(("input_number.finanzen_kategorie_buchung_id", "Buchungs-ID"), ("input_select.finanzen_buchung_kategorie", "Neue Kategorie"),
                        ("input_boolean.finanzen_regel_merken", "Regel merken")),
               entities(("input_text.finanzen_neue_kategorie", "Name der neuen Kategorie"), ("input_select.finanzen_neue_kategorie_gruppe", "Gruppe"),
                        title="Eigene Kategorie anlegen"),
               knopf("mdi:tag-plus", "Kategorie anlegen", "pyscript.finanzen_kategorie_anlegen"),
               knopf("mdi:content-save", "Kategorie speichern", "pyscript.finanzen_formular_kategorie", "Kategorie wirklich ändern?")),
        gitter(heading("Letzte Buchungen", "mdi:format-list-bulleted"), letzte, spanne=3)]}


def wochen():
    monat = ("{% from 'finanzen.jinja' import eur2 %}{% set m = state_attr('sensor.finanzen_wochen', 'monat') %}{% if m %}"
             "<table style=\"width:100%;border-collapse:collapse\"><tr><th align=\"left\">Kategorie</th><th align=\"right\">Plan</th><th align=\"right\">Ist bisher</th>"
             "<th align=\"right\">Rest</th></tr>{% for z in m.zeilen %}<tr><td>{{ z.name }}</td><td align=\"right\">{{ eur2(z.plan) }}</td><td align=\"right\">{{ eur2(z.ist) }}</td>"
             "<td align=\"right\" style=\"color:var(--{{ 'error' if z.rest < 0 else 'success' }}-color)\">{{ eur2(z.rest) }}</td></tr>{% endfor %}"
             "<tr><td><b>Summe</b></td><td align=\"right\"><b>{{ eur2(m.summe.plan) }}</b></td><td align=\"right\"><b>{{ eur2(m.summe.ist) }}</b></td>"
             "<td align=\"right\"><b>{{ eur2(m.summe.rest) }}</b></td></tr></table>{% else %}Noch keine Daten.{% endif %}")
    return {"title": "Wochen", "path": "wochen", "icon": "mdi:calendar-week", "type": "sections", "max_columns": 3, "sections": [
        gitter(heading("Wochenbudget & Ist", "mdi:calendar-week"),
               text("Plan = Monatsplan / 4,33. Das Ist ist aus den Buchungen vorbefüllt (Bargeld und Karte ohne Bankanbindung fehlen dort) und lässt sich "
                    "überschreiben; leeres Feld = zurück auf die Buchungen. Was in einer abgeschlossenen Woche übrig bleibt oder fehlt, verteilt sich "
                    "gleichmäßig auf die restlichen Wochen des Monats (eine Woche gehört zu dem Monat, in dem ihr Montag liegt)."),
               tabelle("sensor.finanzen_wochen", "pyscript.finanzen_wochen_ist", start="aktuell", nav="arrows",
                       columns=[{"k": "name", "t": "Kategorie"}, {"k": "basis", "t": "Plan/Woche", "fmt": "eur"},
                                {"k": "budget", "t": "Budget", "fmt": "eur"}, {"k": "ist", "t": "Ist", "fmt": "eur", "edit": True},
                                {"k": "diff", "t": "Rest", "fmt": "eur", "color": "diff"}]), spanne=3),
        gitter(heading("Monatsübersicht variabel", "mdi:calendar-month"), md(monat))]}


def liste(titel, pfad, icon, entity, dienst, **kw):
    return {"title": titel, "path": pfad, "icon": icon, "type": "sections", "max_columns": 3,
            "sections": [gitter(tabelle(entity, dienst, filter=True, **kw), spanne=3)]}


def statistik(**kw):
    """Statistik nach Gegenparteien (www/finanzen-statistik-card.js; Dienste pyscript.finanzen_stat_*)."""
    return {"title": "Statistik", "path": "statistik", "icon": "mdi:chart-box-outline", "type": "sections", "max_columns": 3,
            "sections": [{"type": "grid", "column_span": 3, "cards": [{"type": "custom:finanzen-statistik-card", "grid_options": {"columns": "full"}}]}], **kw}


def ea():
    return {"title": "E&A", "path": "ea", "icon": "mdi:table-large", "type": "sections", "max_columns": 3, "sections": [
        # Eigene Karte (www/finanzen-ea-card.js): Planwerte ändern, Zeilen entfernen und hinzufügen
        gitter({"type": "custom:finanzen-ea-card", "jahr": j, "grid_options": {"columns": "full"}}, spanne=3)
        for j in JAHRE]}


def tabellen():
    return {"title": "Tabellen", "path": "tabellen", "icon": "mdi:table-edit", "type": "sections", "max_columns": 3, "sections": [
        gitter(tabelle("sensor.finanzen_fach", "pyscript.finanzen_fach_wert",
                       info="Hier stehen die Zahlungen je Monat, aus denen der Plan in E&A entsteht. Änderungen wirken immer erst ab dem Folgemonat; "
                            "die grau-kursiven Monate (bis heute) bleiben im Plan unverändert, frühere Monate werden nie angetastet. Bei den "
                            "Rückstellungs-Tabellen ist Ø p.M. = Jahressumme / 12, aufgerundet; ein eigener Wert im Ø-Feld überschreibt das "
                            "(blauer Rand), leeres Feld = wieder automatisch. Von Hand korrigierte Planwerte (Erfassen, Planwert korrigieren) bleiben "
                            "unberührt. Mit den Knöpfen unter der Tabelle kopierst du Werte ins Folgejahr; Tippen, dann nochmal tippen zum Bestätigen."),
               spanne=3),
        gitter(heading("Position hinzufügen / entfernen", "mdi:playlist-edit"),
               text("Tabelle und Jahr folgen der oben angezeigten Tabelle. Neue Position: Namen eintragen und hinzufügen. "
                    "Position entfernen: in der Auswahl wählen; sie wird ab dem gewählten Jahr ausgeblendet, frühere Jahre behalten sie samt Werten."),
               entities(("input_select.finanzen_fach_tabelle", "Tabelle"), ("input_text.finanzen_fach_zeile", "Name der neuen Position"),
                        ("input_select.finanzen_fach_position_auswahl", "Vorhandene Position"),
                        ("input_select.finanzen_fach_jahr", "Entfernen ab Jahr")),
               knopf("mdi:plus-circle", "Position hinzufügen", "pyscript.finanzen_fach_zeile_neu"),
               knopf("mdi:minus-circle", "Position entfernen", "pyscript.finanzen_fach_zeile_entfernen",
                     "Gewählte Position ab dem gewählten Jahr ausblenden? Die Werte bleiben gespeichert."))]}


KREDIT_MD = """{% from 'finanzen.jinja' import eur2 %}
{% set ks = state_attr('sensor.finanzen_kredit', 'kredite') or [] %}
{% set hw = state_attr('sensor.finanzen_kredit', 'hinweise') or [] %}
{% for h in hw %}**Hinweis:** {{ h }}

{% endfor %}
{% for k in ks %}
### {{ k.name }}

| | |
|:--|--:|
| **Restschuld** | **{{ eur2(k.rest) }} €** |
| Ausgezahlt am {{ k.start[8:10] }}.{{ k.start[5:7] }}.{{ k.start[0:4] }} | {{ eur2(k.auszahlung) }} € |
| Zinssatz (Soll / effektiv) | {{ eur2(k.zins_soll) }} % / {{ eur2(k.zins_eff) }} % |
| Monatliche Rate | {{ eur2(k.rate) }} € |
{% if k.naechste %}| Nächste Rate ({{ k.naechste.monat }}) | Zinsen {{ eur2(k.naechste.zinsen) }} € · Tilgung {{ eur2(k.naechste.tilgung) }} € |
{% endif %}| Bisher gezahlt ({{ k.raten_bezahlt }} Raten) | Zinsen {{ eur2(k.zinsen_bezahlt) }} € · Tilgung {{ eur2(k.tilgung_bezahlt) }} € |
| Noch offen ({{ k.raten_rest }} Raten) | Zinsen {{ eur2(k.zinsen_rest) }} € |
| Voraussichtlich abbezahlt | {{ k.ende }}{% if k.letzte_rate %} (letzte Rate {{ eur2(k.letzte_rate) }} €){% endif %} |
| Zinsen über die gesamte Laufzeit | {{ eur2(k.zinsen_gesamt) }} € |
{% if k.extra > 0 and k.ende_extra %}
**Mit zusätzlich {{ eur2(k.extra) }} € pro Monat:** abbezahlt {{ k.ende_extra }} ({{ k.monate_frueher }} Monate früher), Zinsersparnis {{ eur2(k.zinsen_ersparnis) }} €.
{% endif %}
{% endfor %}"""


def kredit():
    return {"title": "Kredit", "path": "kredit", "icon": "mdi:bank-minus", "type": "sections", "max_columns": 3, "sections": [
        gitter(heading("Kredit im Blick", "mdi:bank-minus"), text(KREDIT_MD), spanne=3),
        gitter(tabelle("sensor.finanzen_kredit"), spanne=3),
        gitter(heading("Monat nachtragen", "mdi:calendar-edit"),
               text("Echte Zinsen vom Kontoauszug eintragen, wenn sie von der Berechnung abweichen. Datum = Buchungsdatum der Rate. Die Rate nur ausfüllen, "
                    "wenn sie vom Vertrag abweicht (0 = vertragliche Rate). Raten vom Girokonto werden sonst automatisch mit berechneten Zinsen übernommen."),
               entities(("input_datetime.finanzen_kredit_datum", "Datum der Rate"), ("input_number.finanzen_kredit_zinsen", "Zinsen laut Kontoauszug"),
                        ("input_number.finanzen_kredit_rate", "Rate (0 = laut Vertrag)")),
               knopf("mdi:content-save", "Monat speichern", "pyscript.finanzen_formular_kredit_monat")),
        gitter(heading("Sondertilgung", "mdi:cash-plus"),
               text("Sondertilgung eintragen: senkt die Restschuld, die Rate bleibt gleich. Das Datum aus dem Feld darüber wird verwendet."),
               entities(("input_datetime.finanzen_kredit_datum", "Datum"), ("input_number.finanzen_kredit_sonder", "Betrag der Sondertilgung")),
               knopf("mdi:content-save", "Sondertilgung speichern", "pyscript.finanzen_formular_kredit_sonder", "Sondertilgung wirklich eintragen?"),
               knopf("mdi:undo", "Letzten Eintrag löschen", "pyscript.finanzen_kredit_letzten_loeschen",
                     "Zuletzt von Hand eingetragenen Monat bzw. Sondertilgung löschen?")),
        gitter(heading("Was wäre, wenn?", "mdi:calculator-variant"),
               text("Rechenspiel, wird nicht gespeichert: Was passiert, wenn ich jeden Monat zusätzlich diesen Betrag tilge? Auf 0 setzen, um das Rechenspiel zu beenden."),
               entities(("input_number.finanzen_kredit_extra", "Zusätzliche Tilgung pro Monat")))]}


PP_MD = ("{% from 'finanzen.jinja' import eur %}{% set u = state_attr('sensor.finanzen_paypal', 'umsaetze') %}{% if u %}<table style=\"width:100%;border-collapse:collapse\">"
         "<tr><th align=\"right\">ID</th><th align=\"left\">Datum</th><th align=\"left\">Händler</th><th align=\"right\">Betrag</th><th align=\"left\">Zahlungsart</th>"
         "<th align=\"left\">Fällig</th></tr>{% for x in u[:40] %}<tr style=\"{% if x.m == 'Noch offen' %}background:var(--secondary-background-color){% endif %}\">"
         "<td align=\"right\">{{ x.id }}</td><td>{{ x.d[8:10] }}.{{ x.d[5:7] }}.</td><td>{{ x.t[:28] }}<br><small style=\"opacity:.7\">{{ x.z }}</small></td>"
         "<td align=\"right\">{{ eur(x.b) }}</td><td>{{ x.m }}{% if x.m == 'Ratenkauf' %} ({{ x.r }}×){% endif %}</td><td>{% if x.f %}{{ x.f[8:10] }}.{{ x.f[5:7] }}.{% endif %}</td></tr>"
         "{% endfor %}</table>{% else %}Noch keine PayPal-Umsätze. Zuerst PayPal freigeben (Schritte links).{% endif %}")
KL_MD = ("{% from 'finanzen.jinja' import eur %}{% set u = state_attr('sensor.finanzen_klarna', 'umsaetze') %}{% set m = state_attr('sensor.finanzen_klarna', 'monate') %}"
         "{% if m %}<p>{% for k, v in m.items() %}<b>{{ k[5:7] }}/{{ k[2:4] }}</b> {{ eur(v) }} &nbsp; {% endfor %}</p>{% endif %}{% if u %}"
         "<table style=\"width:100%;border-collapse:collapse\"><tr><th align=\"right\">ID</th><th align=\"left\">Datum</th><th align=\"left\">Händler</th><th align=\"right\">Betrag</th>"
         "<th align=\"left\">Rate</th><th align=\"left\">Status</th></tr>{% for x in u %}<tr style=\"{% if x.st == 'geplant' %}background:var(--secondary-background-color){% endif %}\">"
         "<td align=\"right\">{{ x.id }}</td><td>{{ x.d[8:10] }}.{{ x.d[5:7] }}.</td><td>{{ x.t[:30] }}</td><td align=\"right\">{{ eur(x.b) }}</td><td>{{ x.r }}</td>"
         "<td>{% if x.st == 'geplant' %}geplant{% if x.f %} · ab {{ x.f[8:10] }}.{{ x.f[5:7] }}.{% endif %}{% elif x.g %}abgebucht ✓{% else %}bezahlt{% endif %}</td></tr>"
         "{% endfor %}</table>{% else %}Noch keine Klarna-Umsätze.{% endif %}")


def zahlungsdienste():
    return {"title": "Zahlungsdienste", "path": "zahlungsdienste", "icon": "mdi:credit-card-multiple-outline", "type": "sections", "max_columns": 3,
            "sections": [
                gitter(heading("PayPal", "mdi:alpha-p-circle-outline"), heading("Verbindung", "mdi:link-variant"),
                       {"type": "tile", "entity": "sensor.finanzen_paypal", "name": "PayPal offen", "icon": "mdi:alpha-p-circle-outline",
                        "state_content": ["state", "zustand", "letzter_abruf"]},
                       knopf("mdi:login", "1. Freigabe starten", "pyscript.finanzen_paypal_freigabe_starten"),
                       entities(("input_text.finanzen_paypal_ruckgabe_adresse", "2. Rückgabe-Adresse")),
                       knopf("mdi:check", "3. Freigabe abschließen", "pyscript.finanzen_paypal_freigabe_abschliessen"),
                       knopf("mdi:refresh", "PayPal abrufen", "pyscript.finanzen_paypal_abrufen"),
                       heading("Zahlungsart festlegen", "mdi:credit-card-clock-outline"),
                       text("Umsatz-ID aus der Liste eintragen, Zahlungsart wählen (bei Ratenkauf Anzahl Raten) und übernehmen. Die Abbuchungen erscheinen dann in der Tagesvorschau des Girokontos."),
                       entities(("input_number.finanzen_paypal_id", "Umsatz-ID"), ("input_select.finanzen_paypal_art", "Zahlungsart"),
                                ("input_number.finanzen_paypal_raten", "Raten (nur Ratenkauf)")),
                       knopf("mdi:content-save-check", "Übernehmen", "pyscript.finanzen_formular_paypal"),
                       knopf("mdi:calendar-arrow-right", "Zur Folgebuchung im Girokonto", "pyscript.finanzen_paypal_zeigen"),
                       {"type": "shortcut", "icon": "mdi:calendar-clock", "label": "Tagesvorschau öffnen", "tap_action": navigieren("tage")}),
                gitter(heading("PayPal-Umsätze (120 Tage)", "mdi:format-list-bulleted"), md(PP_MD, grid_options={"columns": "full"}), spanne=2),
                gitter(heading("Klarna", "mdi:credit-card-clock-outline"), heading("Neuer Klarna-Kauf", "mdi:cart-plus"),
                       text("Händler, Gesamtbetrag, erste Fälligkeit und Anzahl Raten eintragen. Die Abbuchungen erscheinen in der Tagesvorschau des Girokontos "
                            "und verschwinden, sobald die echte Klarna-Lastschrift da ist."),
                       entities(("input_text.finanzen_klarna_handler", "Händler"), ("input_number.finanzen_klarna_betrag", "Gesamtbetrag"),
                                ("input_datetime.finanzen_klarna_fallig", "Erste Fälligkeit"), ("input_number.finanzen_klarna_raten", "Raten (1 = einmalig)")),
                       knopf("mdi:content-save-check", "Vormerken", "pyscript.finanzen_formular_klarna"),
                       {"type": "heading", "heading": "Geplanten Eintrag verwalten", "heading_style": "subtitle"},
                       entities(("input_number.finanzen_klarna_id", "Eintrags-ID")),
                       knopf("mdi:calendar-arrow-right", "Zur Folgebuchung im Girokonto", "pyscript.finanzen_klarna_zeigen"),
                       knopf("mdi:delete-outline", "Geplanten Eintrag entfernen", "pyscript.finanzen_klarna_entfernen"),
                       {"type": "shortcut", "icon": "mdi:calendar-clock", "label": "Tagesvorschau öffnen", "tap_action": navigieren("tage")}),
                gitter(heading("Klarna-Umsätze", "mdi:format-list-bulleted"), md(KL_MD, grid_options={"columns": "full"}), spanne=2)]}


def bank():
    return {"title": "Bank", "path": "bank", "icon": "mdi:bank", "type": "sections", "max_columns": 3, "sections": [
        gitter(heading("Bankverbindung", "mdi:bank-check"),
               {"type": "tile", "entity": "sensor.finanzen_bank_status", "name": "Status", "state_content": ["state", "gueltig_bis"]},
               {"type": "markdown", "text_only": True,
                "content": "Gültig bis: {{ state_attr('sensor.finanzen_bank_status','gueltig_bis') or '–' }}\n\nLetzter Abruf: "
                           "{{ state_attr('sensor.finanzen_bank_status','letzter_abruf') or '–' }}\n\n"
                           "{% set f = state_attr('sensor.finanzen_bank_status','letzter_fehler') %}{% if f %}Fehler: {{ f }}{% endif %}"},
               knopf("mdi:sync", "Jetzt abrufen", "pyscript.finanzen_bank_abrufen")),
        gitter(heading("Freigabe erneuern", "mdi:key-chain"),
               text("1. Freigabe starten – der Link erscheint als Benachrichtigung (Glocke).\n2. Bei der Bank freigeben.\n3. Die komplette Adresse nach der "
                    "Weiterleitung hier einfügen und abschließen.\n\nWie lange eine Freigabe gilt, bestimmt die Bank (PSD2 erlaubt bis zu 180 Tage, manche Banken "
                    "vergeben weniger, z. B. 90 Tage)."),
               knopf("mdi:link-variant", "1 · Freigabe starten", "pyscript.finanzen_bank_freigabe_starten"),
               entities(("input_text.finanzen_bank_ruckgabe_adresse", "Rückgabe-Adresse")),
               knopf("mdi:check-circle", "3 · Freigabe abschließen", "pyscript.finanzen_bank_freigabe_abschliessen")),
        gitter(heading("Umsätze zu prüfen", "mdi:tray-full"),
               {"type": "tile", "entity": "sensor.finanzen_pruefen", "name": "Offen (zum Reiter Prüfen)", "icon": "mdi:tray-full",
                "grid_options": {"columns": 12}, "tap_action": navigieren("pruefen")})]}


PLANSPIEL_ANLEITUNG = [
    """<details>
<summary><b>📖 1 · Änderung eintragen</b> (tippen zum Aufklappen)</summary>

1. **Tabelle** wählen (die Reiter aus „Tabellen“). Für Gehalt, Kredite oder variable Ausgaben: *Weitere Kategorien (ohne Tabelle)*.
2. **Position** wählen (die Zeile der Tabelle). Im Planspiel neu angelegte Positionen heißen „… (Planspiel)“.
3. **Aktion:**
   - *Betrag ändern*: die Position bekommt den neuen Betrag.
   - *Betrag erhöhen / senken (±)*: der Betrag wird auf den bisherigen Wert aufgeschlagen.
   - *Position hinzufügen*: eine neue Zeile. Dann unter **Neue Position: Name** den Namen eintragen und Position auf „(Position wählen)“ lassen. Ist eine vorhandene Position gewählt und das Namensfeld leer, wird automatisch „Betrag ändern“ daraus.
   - *Position entfernen*: die Zeile entfällt ab dem Monat.
   - *Ø p.M. setzen*: überschreibt den Durchschnitt (nur bei Tabellen mit Durchschnitt, z. B. Abos).
4. **Monat** und **Gilt:** nur dieser Monat, bis Jahresende oder dauerhaft. Wie in den Tabellen wirkt es erst ab dem Folgemonat.
5. **Betrag** und optional **Notiz**, dann **„In Planspiel aufnehmen“**. Die **Statuszeile** darunter zeigt im Klartext, ob der Eintrag angelegt oder abgelehnt wurde (und warum).

Hinweis: Bei Tabellen mit Durchschnitt (Abos, Rückstellungen …) wird der Jahresdurchschnitt gerechnet, eine Änderung im Dezember wirkt deshalb nur mit 1/12. Gas und Strom: nur vorhandene Positionen änderbar.

</details>""",
    """<details>
<summary><b>📖 2 · Ergebnis lesen</b> (tippen zum Aufklappen)</summary>

**Spielraum** (je Monat): Einnahmen minus Fixkosten laut Plan, ohne Abzug des persönlichen Budgets (wie E&A), heute und mit Planspiel, dazu *Unterschied*, *Pro Woche*, *Zum Vormonat* und *Rest nach Lebenshaltung* (nach den geplanten variablen Ausgaben).

**Gesamtausgaben** (der umgekehrte Blick): Fixkosten und Gesamtausgaben heute und mit Planspiel. + heißt: du gibst mehr aus, − heißt weniger.

**Betroffene Tabellen:** Plan der Tabelle bzw. Kategorie je Monat, heute, mit Planspiel und Änderung.

**Änderungen:** alle Einträge. Über *Aktion → Rückgängig* nimmst du einen einzelnen zurück.

</details>""",
    """<details>
<summary><b>📖 3 · Rückgängig</b> (tippen zum Aufklappen)</summary>

- *Letzte Änderung rückgängig* nimmt den zuletzt eingetragenen Eintrag zurück, mehrfach tippen geht schrittweise zurück.
- *Planspiel zurücksetzen* (mit Bestätigung) entfernt alle Änderungen.
- Der echte Plan wird dabei nie verändert, es gibt nichts zu übernehmen.

**Kontostand simulieren (unten)**
Für Konten und alles, was kein Plan-Wert ist: Betrag als Ausgabe oder Einnahme eintragen und den Kontostand ohne und mit Simulation vergleichen. Mit Gegenkonto wird es eine Umbuchung. Szenarien lassen sich ein- und ausschalten oder löschen.

</details>"""]


def simulator():
    return {"title": "Simulator", "path": "simulator", "icon": "mdi:flask-outline", "type": "sections", "max_columns": 3, "sections": [
        gitter(heading("Planspiel – Was wäre, wenn sich mein Plan ändert?", "mdi:flask-outline"),
               text("Tabelle wählen, Position ändern, hinzufügen oder entfernen, und sofort sehen, wie viel mehr oder weniger du im Monat "
                    "(und pro Woche, und gegenüber dem Vormonat) zur Verfügung hast. Daneben steht der umgekehrte Blick: wie viel mehr oder "
                    "weniger du insgesamt ausgibst. Echte Tabellen, Plan und E&A bleiben unberührt. Jede Änderung lässt sich einzeln oder "
                    "komplett rückgängig machen."),
               {"type": "grid", "columns": 3, "square": False, "grid_options": {"columns": "full"},
                "cards": [{"type": "markdown", "text_only": False, "content": c} for c in PLANSPIEL_ANLEITUNG]},
               spanne=3),
        gitter(heading("Änderung eintragen", "mdi:plus-circle-outline"),
               entities(("input_select.finanzen_ps_tabelle", "Tabelle"), ("input_select.finanzen_ps_kategorie", "Position"),
                        ("input_select.finanzen_ps_art", "Aktion"), ("input_text.finanzen_ps_name", "Neue Position: Name"),
                        ("input_select.finanzen_ps_monat", "Ab / in Monat"), ("input_select.finanzen_ps_gilt", "Gilt"),
                        ("input_number.finanzen_ps_betrag", "Betrag"), ("input_text.finanzen_ps_notiz", "Notiz (optional)")),
               knopf("mdi:plus-circle", "In Planspiel aufnehmen", "pyscript.finanzen_planspiel_neu"),
               text("**Status:** {{ states('sensor.finanzen_planspiel_status') }}"),
               knopf("mdi:undo", "Letzte Änderung rückgängig", "pyscript.finanzen_planspiel_rueckgaengig"),
               knopf("mdi:restore", "Planspiel zurücksetzen", "pyscript.finanzen_planspiel_zuruecksetzen",
                     "Alle Änderungen im Planspiel entfernen? Der echte Plan bleibt unberührt.")),
        gitter(heading("Ergebnis", "mdi:table"),
               tabelle("sensor.finanzen_planspiel"), spanne=2),
        gitter(heading("Kontostand simulieren", "mdi:bank-transfer"),
               text("Für Konten und alles, was kein Plan-Wert ist: Betrag als Ausgabe oder Einnahme auf ein Konto eintragen und den Kontostand "
                    "ohne und mit Simulation vergleichen. Simulierte Umsätze ändern nichts an echten Kontoständen, Plänen oder Auswertungen. "
                    "Ausgangspunkt sind die aktuellen Stände plus die bestehende Planung. Umsätze gehören zu einem Szenario, das du ein- und "
                    "ausschalten kannst. Mit Gegenkonto wird es eine Umbuchung."), spanne=3),
        gitter(heading("Simulierten Umsatz anlegen", "mdi:plus-circle-outline"),
               text("Mit Gegenkonto wird daraus eine Umbuchung: Bei Ausgabe geht der Betrag vom Konto zum Gegenkonto, bei Einnahme kommt er vom Gegenkonto aufs Konto. Anzahl 0 = wiederholt sich bis zum "
                    "Ende des Zeitraums. Liegt das Datum in der Vergangenheit, wirkt der Umsatz ab heute."),
               entities(("input_text.finanzen_sim_szenario", "Szenario"), ("input_datetime.finanzen_buchung_datum", "Datum"),
                        ("input_select.finanzen_buchung_art", "Art"), ("input_number.finanzen_buchung_betrag", "Betrag"),
                        ("input_select.finanzen_buchung_konto", "Konto"), ("input_select.finanzen_sim_gegenkonto", "Gegenkonto (Umbuchung)"),
                        ("input_text.finanzen_buchung_text", "Notiz"), ("input_select.finanzen_geplant_wiederholung", "Wiederholung"),
                        ("input_number.finanzen_sim_anzahl", "Anzahl Wiederholungen (0 = unbegrenzt)")),
               knopf("mdi:plus-circle", "Simulieren", "pyscript.finanzen_sim_neu")),
        gitter(heading("Kontostände & Szenarien", "mdi:table"),
               entities(("input_select.finanzen_sim_horizont", "Zeithorizont Tabelle"),
                        ("input_number.finanzen_sim_alltag", "Alltagsausgaben (% vom Plan)")),
               tabelle("sensor.finanzen_sim", "pyscript.finanzen_sim_aktion"), spanne=2)]}


def bauen():
    return {"views": [
        uebersicht(), tage(), erfassen(), wochen(),
        liste("Prüfen", "pruefen", "mdi:tray-full", "sensor.finanzen_pruefen", "pyscript.finanzen_pruefen_zuordnen",
              toggle={"key": "gleiche", "label": "Gleiche Gegenpartei mit zuordnen"}),
        liste("Umsätze", "umsaetze", "mdi:format-list-bulleted-type", "sensor.finanzen_umsaetze", "pyscript.finanzen_umsatz_kategorie",
              datum_sort=True),
        statistik(), ea(), tabellen(), simulator(), kredit(), zahlungsdienste(), bank()]}


if __name__ == "__main__":
    ziel = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dashboard", "finanzen-dashboard.yaml")
    os.makedirs(os.path.dirname(ziel), exist_ok=True)
    cfg = bauen()
    with open(ziel, "w", encoding="utf8") as f:
        f.write("# Finanzen-Dashboard (Sections-Layout). In HA: Einstellungen → Dashboards → Dashboard hinzufügen (URL: finanzen-dashboard),\n"
                "# dann „Rohkonfigurationseditor“ öffnen und den Inhalt dieser Datei einfügen.\n"
                "# Erzeugt mit tools/dashboard_bauen.py – Konten und Jahre dort oben anpassen.\n")
        yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False, width=140)
    json.loads(json.dumps(cfg))
    print("geschrieben:", os.path.abspath(ziel), len(cfg["views"]), "Ansichten")
