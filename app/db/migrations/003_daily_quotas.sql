-- Per-user daily quota tracking for /research and /documents uploads.

CREATE TABLE IF NOT EXISTS daily_usage (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scope TEXT NOT NULL,
    usage_date DATE NOT NULL,
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (user_id, scope, usage_date)
);

ALTER TABLE daily_usage ENABLE ROW LEVEL SECURITY;
