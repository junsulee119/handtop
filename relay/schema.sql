CREATE TABLE IF NOT EXISTS reports (
    report_id TEXT PRIMARY KEY NOT NULL,
    created INTEGER NOT NULL,
    lease TEXT,
    lease_until INTEGER NOT NULL,
    posting_at INTEGER,
    issue_number INTEGER,
    issue_url TEXT,
    CHECK ((issue_number IS NULL) = (issue_url IS NULL))
);

CREATE TABLE IF NOT EXISTS ip_limits (
    report_id TEXT PRIMARY KEY NOT NULL REFERENCES reports(report_id),
    ip_hash TEXT NOT NULL,
    created INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS ip_limits_recent ON ip_limits (ip_hash, created);
CREATE INDEX IF NOT EXISTS ip_limits_expiry ON ip_limits (created);

CREATE TABLE IF NOT EXISTS issue_slots (
    report_id TEXT PRIMARY KEY NOT NULL REFERENCES reports(report_id),
    created INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS issue_slots_expiry ON issue_slots (created);
