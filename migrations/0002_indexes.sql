CREATE UNIQUE INDEX IF NOT EXISTS idx_businesses_domain
    ON businesses (normalized_domain)
    WHERE normalized_domain IS NOT NULL;

CREATE UNIQUE INDEX IF NOT EXISTS idx_businesses_phone
    ON businesses (normalized_phone)
    WHERE normalized_phone IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_businesses_name
    ON businesses (normalized_name);

CREATE INDEX IF NOT EXISTS idx_evidence_business
    ON business_evidence (business_id, field_name);

CREATE INDEX IF NOT EXISTS idx_contacts_business
    ON contacts (business_id);

CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_email
    ON contacts (normalized_email)
    WHERE normalized_email IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_opportunities_campaign
    ON opportunities (campaign_id, stage);

CREATE INDEX IF NOT EXISTS idx_messages_status
    ON messages (status);

CREATE INDEX IF NOT EXISTS idx_messages_draft
    ON messages (draft_id);

CREATE INDEX IF NOT EXISTS idx_audit_created
    ON audit_log (created_at);

CREATE INDEX IF NOT EXISTS idx_jobs_due
    ON jobs (status, due_at);
