-- Inbound mail is stored before it is classified, so an unmatched message stays
-- recoverable after the mailbox is moved or pruned. `replies` remains the
-- classification layer; a row here is the evidence it was classified from.
CREATE TABLE IF NOT EXISTS inbox_messages (
    id TEXT PRIMARY KEY,
    mailbox TEXT NOT NULL,
    message_key TEXT NOT NULL,
    from_email TEXT,
    subject TEXT,
    received_at TEXT NOT NULL,
    raw_path TEXT,
    auto_submitted INTEGER NOT NULL DEFAULT 0,
    delivery_status TEXT,
    reply_id TEXT REFERENCES replies(id),
    unmatched_reason TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (mailbox, message_key)
);

CREATE INDEX IF NOT EXISTS idx_inbox_reply
    ON inbox_messages (reply_id);

CREATE INDEX IF NOT EXISTS idx_replies_opportunity
    ON replies (opportunity_id, created_at);

CREATE INDEX IF NOT EXISTS idx_followups_due
    ON followups (status, due_at);

CREATE INDEX IF NOT EXISTS idx_jobs_lease
    ON jobs (status, lease_until);
