-- ChessVision AI SQLite schema. Applied idempotently at startup.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,              -- JSON encoded
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- One row per distinct position (keyed by EPD: placement, side, castling, ep).
CREATE TABLE IF NOT EXISTS positions (
    id INTEGER PRIMARY KEY,
    epd TEXT NOT NULL UNIQUE,
    fen TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS games (
    id INTEGER PRIMARY KEY,
    pgn_hash TEXT NOT NULL UNIQUE,     -- sha256 of normalised movetext + headers
    pgn TEXT NOT NULL,
    white TEXT, black TEXT, result TEXT, event TEXT, site TEXT, date TEXT,
    white_elo INTEGER, black_elo INTEGER,
    eco TEXT, opening_name TEXT,
    source TEXT NOT NULL DEFAULT 'pgn',
    ply_count INTEGER NOT NULL DEFAULT 0,
    imported_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS moves (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,               -- 1-based half-move index
    san TEXT NOT NULL,
    uci TEXT NOT NULL,
    color TEXT NOT NULL CHECK (color IN ('white','black')),
    position_before_id INTEGER NOT NULL REFERENCES positions(id),
    position_after_id INTEGER NOT NULL REFERENCES positions(id),
    UNIQUE (game_id, ply)
);

-- Cached Stockfish results. config_hash covers engine id, depth, time, multipv.
CREATE TABLE IF NOT EXISTS engine_evaluations (
    id INTEGER PRIMARY KEY,
    position_id INTEGER NOT NULL REFERENCES positions(id) ON DELETE CASCADE,
    config_hash TEXT NOT NULL,
    engine_name TEXT NOT NULL,
    depth INTEGER NOT NULL,
    multipv INTEGER NOT NULL,
    score_cp INTEGER,                   -- white point of view
    mate INTEGER,                       -- white point of view
    best_move_uci TEXT,
    result_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (position_id, config_hash)
);

CREATE TABLE IF NOT EXISTS claude_explanations (
    id INTEGER PRIMARY KEY,
    position_id INTEGER REFERENCES positions(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,                 -- 'position' | 'game_review'
    subject_hash TEXT NOT NULL,         -- hash of the engine facts / game review sent to Claude
    model TEXT NOT NULL,
    prompt_version TEXT NOT NULL,
    response_json TEXT NOT NULL,
    validation_json TEXT NOT NULL DEFAULT '{}',
    input_tokens INTEGER, output_tokens INTEGER,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (kind, subject_hash, model, prompt_version)
);

CREATE TABLE IF NOT EXISTS analysis_sessions (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,                 -- 'live' | 'manual' | 'review'
    source TEXT NOT NULL,
    started_at TEXT NOT NULL DEFAULT (datetime('now')),
    ended_at TEXT,
    positions_analyzed INTEGER NOT NULL DEFAULT 0,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS session_positions (
    session_id INTEGER NOT NULL REFERENCES analysis_sessions(id) ON DELETE CASCADE,
    position_id INTEGER NOT NULL REFERENCES positions(id) ON DELETE CASCADE,
    analyzed_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (session_id, position_id)
);

CREATE TABLE IF NOT EXISTS game_reviews (
    id INTEGER PRIMARY KEY,
    game_id INTEGER NOT NULL REFERENCES games(id) ON DELETE CASCADE,
    config_hash TEXT NOT NULL,
    status TEXT NOT NULL,               -- 'complete' | 'failed'
    white_accuracy REAL, black_accuracy REAL,
    white_acpl REAL, black_acpl REAL,
    review_json TEXT NOT NULL,          -- per-move evaluations and classifications
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (game_id, config_hash)
);

CREATE TABLE IF NOT EXISTS move_classifications (
    id INTEGER PRIMARY KEY,
    review_id INTEGER NOT NULL REFERENCES game_reviews(id) ON DELETE CASCADE,
    ply INTEGER NOT NULL,
    color TEXT NOT NULL,
    category TEXT NOT NULL,
    win_loss REAL NOT NULL,
    motif TEXT,
    UNIQUE (review_id, ply, category)
);

CREATE TABLE IF NOT EXISTS openings (
    id INTEGER PRIMARY KEY,
    eco TEXT NOT NULL,
    name TEXT NOT NULL,
    pgn TEXT NOT NULL,
    uci TEXT NOT NULL,
    epd TEXT NOT NULL,
    ply_count INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_openings_epd ON openings(epd);

CREATE TABLE IF NOT EXISTS vision_profiles (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    templates BLOB NOT NULL,            -- npz archive of calibrated piece templates
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS safety_events (
    id INTEGER PRIMARY KEY,
    decision TEXT NOT NULL,             -- 'allowed' | 'blocked'
    reason_code TEXT NOT NULL,
    source TEXT NOT NULL,
    detail TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_moves_game ON moves(game_id);
CREATE INDEX IF NOT EXISTS idx_reviews_game ON game_reviews(game_id);
