-- Additive migration. The shared leads and runs tables are owned by the collectors.
CREATE TABLE IF NOT EXISTS observations (
    id INTEGER PRIMARY KEY,
    identity TEXT NOT NULL UNIQUE,
    revision INTEGER NOT NULL CHECK(revision > 0)
);

-- Classifications follow the stable observation, never an individual version.
-- NULL means there is no manual override. An explicit 未分类 is a valid override.
CREATE TABLE IF NOT EXISTS observation_domains (
    item_id INTEGER PRIMARY KEY REFERENCES observations(id),
    automatic TEXT NOT NULL,
    manual TEXT,
    manual_version INTEGER NOT NULL DEFAULT 0
);

-- Immutable content versions. A new version invalidates only the machine draft.
CREATE TABLE IF NOT EXISTS observation_evidence (
    item_id INTEGER NOT NULL REFERENCES observations(id),
    revision INTEGER NOT NULL,
    date TEXT NOT NULL,
    source TEXT NOT NULL,
    kind TEXT NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    excerpt TEXT NOT NULL,
    eligible INTEGER NOT NULL CHECK(eligible IN (0,1)),
    recorded_at TEXT NOT NULL,
    PRIMARY KEY (item_id,revision)
);

CREATE TABLE IF NOT EXISTS observation_analyses (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    model TEXT NOT NULL,
    version TEXT NOT NULL,
    result TEXT,
    error TEXT,
    created_at TEXT NOT NULL,
    CHECK ((result IS NULL) <> (error IS NULL)),
    FOREIGN KEY(item_id,revision) REFERENCES observation_evidence(item_id,revision)
);
CREATE INDEX IF NOT EXISTS idx_analysis_latest ON observation_analyses(item_id,revision,id DESC);

-- Independent append-only decisions. Preserve which evidence the reviewer saw.
CREATE TABLE IF NOT EXISTS observation_reviews (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    reviewer TEXT NOT NULL CHECK (reviewer IN ('user','codex')),
    stage TEXT NOT NULL CHECK (stage IN ('pending','watch','research','ignored')),
    note TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY(item_id,revision) REFERENCES observation_evidence(item_id,revision)
);
CREATE INDEX IF NOT EXISTS idx_review_latest ON observation_reviews(item_id,reviewer,id DESC);

CREATE VIEW IF NOT EXISTS observation_current AS
SELECT o.id,e.revision,e.date,e.source,e.kind,e.url,e.title,e.excerpt,
       CASE WHEN e.eligible=0 THEN 'excluded'
            WHEN a.result IS NOT NULL THEN 'ready'
            WHEN a.error IS NOT NULL THEN 'failed'
            ELSE 'pending' END AS ai_status,
       a.result, a.created_at AS analyzed_at,
       COALESCE(u.stage,'pending') AS stage,
       u.stage AS user_stage, u.note AS user_note, u.updated_at AS user_updated_at,
       c.stage AS codex_stage, c.note AS codex_note, c.updated_at AS codex_updated_at,
       u.revision AS user_revision, c.revision AS codex_revision
FROM observations o
JOIN observation_evidence e ON e.item_id=o.id AND e.revision=o.revision
LEFT JOIN observation_analyses a ON a.id=(
    SELECT id FROM observation_analyses WHERE item_id=o.id AND revision=o.revision
    ORDER BY id DESC LIMIT 1
)
LEFT JOIN observation_reviews u ON u.id=(
    SELECT id FROM observation_reviews WHERE item_id=o.id AND reviewer='user' ORDER BY id DESC LIMIT 1
)
LEFT JOIN observation_reviews c ON c.id=(
    SELECT id FROM observation_reviews WHERE item_id=o.id AND reviewer='codex' ORDER BY id DESC LIMIT 1
);
