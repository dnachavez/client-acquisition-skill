ALTER TABLE meetings ADD COLUMN title TEXT;

ALTER TABLE meetings ADD COLUMN location TEXT;

ALTER TABLE meetings ADD COLUMN notes TEXT;

ALTER TABLE meetings ADD COLUMN ics_path TEXT;

ALTER TABLE proposals ADD COLUMN sent_at TEXT;

ALTER TABLE proposals ADD COLUMN superseded_at TEXT;

CREATE INDEX IF NOT EXISTS idx_meetings_opportunity
    ON meetings (opportunity_id, starts_at);

CREATE INDEX IF NOT EXISTS idx_meetings_status
    ON meetings (status, starts_at);

CREATE UNIQUE INDEX IF NOT EXISTS idx_proposals_version
    ON proposals (opportunity_id, version);

CREATE INDEX IF NOT EXISTS idx_proposals_status
    ON proposals (opportunity_id, status);
