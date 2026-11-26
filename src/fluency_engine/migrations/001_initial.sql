-- Learner database, schema v1.

CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- One row per knowledge item the learner has any direct evidence about.
-- Items without a row fall back to the frequency prior P(know) = σ(a(θ − b)).
-- item_key: 'lex:<normalized>|<reading>|<pos>' (later: 'gram:', 'kanji:', 'sound:').
CREATE TABLE learner_item (
    item_key      TEXT PRIMARY KEY,
    kind          TEXT NOT NULL DEFAULT 'lexeme',
    rec_evidence  REAL NOT NULL DEFAULT 0,  -- additive log-odds evidence, receptive
    prod_evidence REAL NOT NULL DEFAULT 0,  -- additive log-odds evidence, productive
    exposures     INTEGER NOT NULL DEFAULT 0,
    gloss_taps    INTEGER NOT NULL DEFAULT 0,
    status        TEXT NOT NULL DEFAULT 'auto', -- auto | known | learning | ignored
    source        TEXT,
    first_seen    TEXT,
    last_seen     TEXT,
    updated_at    TEXT
);

-- Every evidence event, for auditing and later re-fitting of the model.
CREATE TABLE exposure (
    id         INTEGER PRIMARY KEY,
    item_key   TEXT NOT NULL,
    event      TEXT NOT NULL,
    delta      REAL NOT NULL DEFAULT 0,
    channel    TEXT NOT NULL DEFAULT 'rec', -- rec | prod
    content_id INTEGER,
    at         TEXT NOT NULL
);
CREATE INDEX exposure_item ON exposure(item_key);

-- FSRS cards, one per (item, direction).
CREATE TABLE card (
    id          INTEGER PRIMARY KEY,
    item_key    TEXT NOT NULL,
    direction   TEXT NOT NULL,              -- recognize | produce
    fsrs_json   TEXT NOT NULL,              -- fsrs.Card.to_json()
    due         TEXT NOT NULL,              -- ISO UTC, denormalised for queries
    state       INTEGER NOT NULL,           -- fsrs.State
    reps        INTEGER NOT NULL DEFAULT 0,
    lapses      INTEGER NOT NULL DEFAULT 0,
    origin      TEXT,                       -- anki:<cid> | stream:<content_id> | manual
    suspended   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL,
    UNIQUE(item_key, direction)
);
CREATE INDEX card_due ON card(due);

CREATE TABLE review_log (
    id          INTEGER PRIMARY KEY,
    card_id     INTEGER NOT NULL REFERENCES card(id) ON DELETE CASCADE,
    rating      INTEGER NOT NULL,           -- 1 Again, 2 Hard, 3 Good, 4 Easy
    reviewed_at TEXT NOT NULL,
    duration_ms INTEGER,
    context_id  INTEGER,
    mode        TEXT,
    source      TEXT NOT NULL               -- anki | echo
);
CREATE INDEX review_log_card ON review_log(card_id);

-- Real-world example sentences attached to items (Anki sentence cards, later Capture).
CREATE TABLE example (
    id          INTEGER PRIMARY KEY,
    item_key    TEXT NOT NULL,
    sentence    TEXT NOT NULL,
    translation TEXT,
    source      TEXT,
    UNIQUE(item_key, sentence)
);

-- Generated (or selected) input: Edge Stream episodes.
CREATE TABLE content (
    id                   INTEGER PRIMARY KEY,
    kind                 TEXT NOT NULL DEFAULT 'episode',
    genre                TEXT,
    topic                TEXT,
    title                TEXT,
    body_json            TEXT NOT NULL,
    targets_json         TEXT NOT NULL,
    coverage             REAL,
    coverage_detail_json TEXT,
    verification_json    TEXT,
    llm_meta_json        TEXT,
    status               TEXT NOT NULL DEFAULT 'ready', -- ready | opened | completed | rejected
    audio_status         TEXT NOT NULL DEFAULT 'none',  -- none | ready | failed
    created_at           TEXT NOT NULL,
    opened_at            TEXT,
    completed_at         TEXT
);

-- Fresh contexts for Echo reviews.
CREATE TABLE echo_context (
    id          INTEGER PRIMARY KEY,
    item_key    TEXT NOT NULL,
    mode        TEXT NOT NULL,              -- recognize | produce
    sentence    TEXT NOT NULL,
    cue         TEXT,
    answer      TEXT,
    translation TEXT,
    tokens_json TEXT,
    coverage    REAL,
    verified    INTEGER NOT NULL DEFAULT 0,
    used_count  INTEGER NOT NULL DEFAULT 0,
    last_used   TEXT,
    audio_path  TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX echo_context_item ON echo_context(item_key, mode);

CREATE TABLE placement_session (
    id          TEXT PRIMARY KEY,
    started_at  TEXT NOT NULL,
    finished_at TEXT,
    state_json  TEXT NOT NULL,
    result_json TEXT
);

CREATE TABLE job (
    id          TEXT PRIMARY KEY,
    kind        TEXT NOT NULL,
    status      TEXT NOT NULL,              -- queued | running | done | failed
    progress    TEXT,
    result_json TEXT,
    error       TEXT,
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE anki_import (
    id           INTEGER PRIMARY KEY,
    path         TEXT NOT NULL,
    imported_at  TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
