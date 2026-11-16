-- Basisschema (Version 1). Weitere Tabellen/Spalten legen die Module selbst an (CREATE IF NOT EXISTS / ALTER TABLE),
-- Migration (finanzen_migration.py) ergänzt Konto-Typen bargeld/karte und die Gruppe umbuchung.
CREATE TABLE meta (
    schluessel TEXT PRIMARY KEY,
    wert       TEXT
);

CREATE TABLE konten (
    id          TEXT PRIMARY KEY,          -- z. B. giro
    name        TEXT NOT NULL,
    typ         TEXT NOT NULL CHECK (typ IN ('giro','tagesgeld','gemeinschaft','kreditkarte','kredit','depot')),
    bank        TEXT,
    sync        INTEGER NOT NULL DEFAULT 0, -- 1 = über Enable Banking synchronisiert
    eb_account_uid TEXT,                    -- Enable-Banking-Konto-ID (Phase 5)
    startsaldo  REAL,                       -- Saldo zum startdatum (manuell oder aus Excel)
    startdatum  TEXT,                       -- ISO-Datum
    sortierung  INTEGER NOT NULL DEFAULT 100,
    aktiv       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE kategorien (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    gruppe      TEXT NOT NULL CHECK (gruppe IN
                ('einnahme','fixkosten','gk_umlage','rueckstellung','sparen','kredit','erstattung','variabel')),
    ziel_konto  TEXT REFERENCES konten(id), -- bei Umbuchungen: Konto, das den Betrag erhält
    quell_reiter TEXT,                      -- Excel-Reiter mit den Details (Spalte "Link")
    sortierung  INTEGER NOT NULL DEFAULT 100,
    aktiv       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE plan (
    jahr         INTEGER NOT NULL,
    monat        INTEGER NOT NULL CHECK (monat BETWEEN 1 AND 12),
    kategorie_id TEXT NOT NULL REFERENCES kategorien(id),
    betrag       REAL NOT NULL,
    quelle       TEXT NOT NULL DEFAULT 'excel',   -- excel | manuell | fortschreibung
    geaendert_am TEXT,
    PRIMARY KEY (jahr, monat, kategorie_id)
);

CREATE TABLE detail (
    jahr      INTEGER NOT NULL,     -- Jahr des Monatswerts
    monat     INTEGER NOT NULL,
    reiter    TEXT NOT NULL,        -- Excel-Reiter
    block     TEXT NOT NULL,        -- Überschrift des Tabellenblocks
    position  TEXT NOT NULL,
    zeile     INTEGER NOT NULL,     -- Reihenfolge innerhalb des Blocks
    ist_summe INTEGER NOT NULL DEFAULT 0,
    betrag    REAL,
    datei     TEXT NOT NULL,        -- Budget_2026 | Budget_2027
    quelle    TEXT NOT NULL DEFAULT 'excel',
    PRIMARY KEY (datei, reiter, block, position, zeile, jahr, monat)
);

CREATE TABLE tabellen (
    datei   TEXT NOT NULL,
    reiter  TEXT NOT NULL,
    inhalt  TEXT NOT NULL,          -- JSON: Liste von Zeilen
    PRIMARY KEY (datei, reiter)
);

CREATE TABLE buchungen (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    datum         TEXT NOT NULL,     -- Buchungsdatum ISO
    valuta        TEXT,
    konto_id      TEXT NOT NULL REFERENCES konten(id),
    betrag        REAL NOT NULL,     -- negativ = Ausgabe
    gegenpartei   TEXT,
    verwendungszweck TEXT,
    kategorie_id  TEXT REFERENCES kategorien(id),
    kategorie_quelle TEXT,           -- regel | manuell | null
    gegenkonto_id TEXT REFERENCES konten(id), -- bei Umbuchung zwischen eigenen Konten
    quelle        TEXT NOT NULL CHECK (quelle IN ('bank','manuell')),
    bank_tx_id    TEXT UNIQUE,       -- Dublettenschutz beim Import
    vorgemerkt    INTEGER NOT NULL DEFAULT 0,
    notiz         TEXT,
    erstellt_am   TEXT NOT NULL,
    geaendert_am  TEXT
);

CREATE INDEX idx_buchungen_datum ON buchungen(datum);

CREATE INDEX idx_buchungen_konto ON buchungen(konto_id, datum);

CREATE TABLE regeln (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    muster        TEXT NOT NULL,     -- Teilstring, case-insensitive
    feld          TEXT NOT NULL DEFAULT 'beide' CHECK (feld IN ('gegenpartei','verwendungszweck','beide')),
    kategorie_id  TEXT NOT NULL REFERENCES kategorien(id),
    konto_id      TEXT REFERENCES konten(id),
    prioritaet    INTEGER NOT NULL DEFAULT 100
);

CREATE TABLE salden (
    konto_id  TEXT NOT NULL REFERENCES konten(id),
    datum     TEXT NOT NULL,
    saldo     REAL NOT NULL,
    quelle    TEXT NOT NULL,          -- excel | bank | manuell
    PRIMARY KEY (konto_id, datum, quelle)
);

CREATE TABLE protokoll (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    zeit      TEXT NOT NULL,
    aktion    TEXT NOT NULL,
    tabelle   TEXT NOT NULL,
    schluessel TEXT NOT NULL,
    alt       TEXT,
    neu       TEXT
);

