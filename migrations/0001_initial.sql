CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS campaigns (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    niche TEXT NOT NULL,
    location_query TEXT NOT NULL,
    offer_summary TEXT,
    target_jurisdiction TEXT,
    sender_identity TEXT,
    sender_postal_address TEXT,
    opt_out_mechanism TEXT,
    lawful_basis_note TEXT,
    retention_policy TEXT,
    follow_up_limit INTEGER,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS businesses (
    id TEXT PRIMARY KEY,
    canonical_name TEXT NOT NULL,
    normalized_name TEXT NOT NULL,
    domain TEXT,
    normalized_domain TEXT,
    phone TEXT,
    normalized_phone TEXT,
    street_address TEXT,
    locality TEXT,
    region TEXT,
    country_code TEXT,
    status TEXT NOT NULL DEFAULT 'active',
    review_reason TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS business_aliases (
    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    alias TEXT NOT NULL,
    source_id TEXT,
    PRIMARY KEY (business_id, alias)
);

CREATE TABLE IF NOT EXISTS sources (
    id TEXT PRIMARY KEY,
    source_type TEXT NOT NULL,
    source_url TEXT,
    provider TEXT,
    license TEXT,
    rights_note TEXT,
    retrieved_at TEXT NOT NULL,
    content_hash TEXT
);

CREATE TABLE IF NOT EXISTS business_evidence (
    id TEXT PRIMARY KEY,
    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    source_id TEXT REFERENCES sources(id),
    field_name TEXT NOT NULL,
    value_json TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    observed_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS hypotheses (
    id TEXT PRIMARY KEY,
    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    basis_json TEXT NOT NULL,
    confidence REAL NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    name TEXT,
    role TEXT,
    email TEXT,
    normalized_email TEXT,
    phone TEXT,
    channel TEXT NOT NULL DEFAULT 'email',
    verification_status TEXT NOT NULL,
    source_id TEXT NOT NULL REFERENCES sources(id),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lead_scores (
    id TEXT PRIMARY KEY,
    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    components_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    score REAL NOT NULL,
    confidence REAL NOT NULL,
    computed_at TEXT NOT NULL,
    UNIQUE (business_id, campaign_id)
);

CREATE TABLE IF NOT EXISTS opportunities (
    id TEXT PRIMARY KEY,
    business_id TEXT NOT NULL REFERENCES businesses(id) ON DELETE CASCADE,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    stage TEXT NOT NULL,
    stage_reason TEXT,
    value_estimate REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (business_id, campaign_id)
);

CREATE TABLE IF NOT EXISTS message_drafts (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    contact_id TEXT NOT NULL REFERENCES contacts(id),
    channel TEXT NOT NULL DEFAULT 'email',
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    body_hash TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL REFERENCES message_drafts(id) ON DELETE CASCADE,
    draft_hash TEXT NOT NULL,
    approved_by TEXT NOT NULL,
    accepted_inferred INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    draft_id TEXT NOT NULL REFERENCES message_drafts(id),
    contact_id TEXT NOT NULL REFERENCES contacts(id),
    channel TEXT NOT NULL,
    direction TEXT NOT NULL DEFAULT 'outbound',
    subject TEXT NOT NULL,
    body_hash TEXT NOT NULL,
    provider_id TEXT,
    status TEXT NOT NULL,
    send_token TEXT,
    error TEXT,
    queued_at TEXT NOT NULL,
    resolved_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS replies (
    id TEXT PRIMARY KEY,
    message_id TEXT REFERENCES messages(id),
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    raw_path TEXT,
    classification TEXT,
    confidence REAL,
    auto_submitted INTEGER NOT NULL DEFAULT 0,
    delivery_status TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS followups (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    draft_id TEXT REFERENCES message_drafts(id),
    due_at TEXT NOT NULL,
    sequence_index INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meetings (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    timezone TEXT NOT NULL,
    attendees_json TEXT NOT NULL DEFAULT '[]',
    provider_id TEXT,
    status TEXT NOT NULL DEFAULT 'proposed',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS proposals (
    id TEXT PRIMARY KEY,
    opportunity_id TEXT NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    artifact_path TEXT NOT NULL,
    amount REAL,
    terms_summary TEXT,
    approval_id TEXT REFERENCES approvals(id),
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS suppressions (
    id TEXT PRIMARY KEY,
    destination TEXT NOT NULL,
    scope TEXT NOT NULL DEFAULT 'email',
    reason TEXT NOT NULL,
    source TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (destination, scope)
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    job_type TEXT NOT NULL,
    due_at TEXT NOT NULL,
    payload_json TEXT NOT NULL DEFAULT '{}',
    attempts INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'pending',
    lease_until TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id TEXT PRIMARY KEY,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT,
    entity_id TEXT,
    detail_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS external_ids (
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    adapter TEXT NOT NULL,
    external_id TEXT NOT NULL,
    UNIQUE (adapter, external_id)
);

CREATE TABLE IF NOT EXISTS idempotency (
    key TEXT PRIMARY KEY,
    command TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    outcome_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS locks (
    key TEXT PRIMARY KEY,
    owner TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
