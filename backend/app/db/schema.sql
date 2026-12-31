-- PostgreSQL schema for Kill the Quote Spreadsheet (applied inside DB_SCHEMA)
-- All financial, quantity, weight, FX, tax, discount, and total values use NUMERIC(20,6).
-- Canonical statuses: stated | derived | assumed | ambiguous | missing | buyer_confirmed.
-- Dual RFx identification: UUID primary/foreign keys + sequence-owned rfx_number starting at 1343.
-- Application-wide soft deletion: deleted_at (+ deleted_batch_id) with ON DELETE RESTRICT on all FKs.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE SEQUENCE IF NOT EXISTS rfx_number_seq
    AS BIGINT
    START WITH 1343
    INCREMENT BY 1
    NO MAXVALUE
    NO CYCLE;

-- 1. RFx Root & Immutable Version Snapshots
CREATE TABLE IF NOT EXISTS rfx (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_number                  BIGINT NOT NULL UNIQUE DEFAULT nextval('rfx_number_seq')
                                CHECK (rfx_number >= 1343),
    rfx_code                    TEXT NOT NULL UNIQUE,
    idempotency_key             TEXT UNIQUE,
    title                       TEXT NOT NULL,
    buyer_company               TEXT NOT NULL,
    buyer_contact               TEXT NOT NULL DEFAULT '',
    buyer_email                 TEXT NOT NULL DEFAULT '',
    category                    TEXT NOT NULL DEFAULT 'Corrugated Packaging',
    description                 TEXT NOT NULL DEFAULT '',
    status                      TEXT NOT NULL DEFAULT 'draft'
                                CHECK (status IN ('draft', 'approved', 'awarded', 'closed')),
    current_version_num         INTEGER NOT NULL DEFAULT 1,
    currency_base               TEXT NOT NULL DEFAULT 'INR',
    delivery_location           TEXT NOT NULL DEFAULT '',
    incoterm_freight_basis      TEXT NOT NULL DEFAULT '',
    tax_treatment               TEXT NOT NULL DEFAULT '',
    payment_terms               TEXT NOT NULL DEFAULT '',
    validity_days               INTEGER,
    contract_duration_months    INTEGER,
    fx_rate_usd_inr             NUMERIC(20,6) NOT NULL DEFAULT 86.500000,
    fx_rate_source              TEXT NOT NULL DEFAULT 'Reference rate (editable buyer assumption)',
    fx_rate_date                TEXT NOT NULL DEFAULT '2026-10-15',
    fx_usd_default_amount       NUMERIC(20,6) NOT NULL DEFAULT 100.000000,
    fx_rate_eur_inr             NUMERIC(20,6) NOT NULL DEFAULT 93.500000,
    fx_eur_rate_source          TEXT NOT NULL DEFAULT 'Reference rate (editable buyer assumption)',
    fx_eur_rate_date            TEXT NOT NULL DEFAULT '2026-10-15',
    fx_eur_default_amount       NUMERIC(20,6) NOT NULL DEFAULT 100.000000,
    rsc_joint_allowance_mm      NUMERIC(20,6) NOT NULL DEFAULT 35.000000,
    rsc_trim_mm                 NUMERIC(20,6) NOT NULL DEFAULT 15.000000,
    rsc_flute_takeup_jsonb      JSONB NOT NULL DEFAULT '{"E":"1.27","B":"1.36","C":"1.43","BC":"1.40","BCE":"1.45"}'::jsonb,
    gst_default_rate_pct        NUMERIC(20,6) NOT NULL DEFAULT 12.000000,
    approved_at                 TIMESTAMPTZ,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_by                  TEXT,
    delete_reason               TEXT,
    deleted_batch_id            UUID
);

CREATE TABLE IF NOT EXISTS rfx_versions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    version_num         INTEGER NOT NULL,
    snapshot_jsonb      JSONB NOT NULL,
    change_note         TEXT NOT NULL DEFAULT '',
    approved_at         TIMESTAMPTZ,
    created_by          TEXT NOT NULL DEFAULT 'buyer',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID,
    UNIQUE (rfx_id, version_num)
);

-- 2. RFx Line Items
CREATE TABLE IF NOT EXISTS rfx_line_items (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    line_number         INTEGER NOT NULL,
    item_code           TEXT NOT NULL,
    description         TEXT NOT NULL,
    ply                 INTEGER NOT NULL CHECK (ply IN (3, 5, 7)),
    length_mm           NUMERIC(20,6) NOT NULL,
    width_mm            NUMERIC(20,6) NOT NULL,
    height_mm           NUMERIC(20,6) NOT NULL,
    flute_type          TEXT NOT NULL,
    gsm_spec_jsonb      JSONB NOT NULL DEFAULT '{}'::jsonb,
    gsm_label           TEXT NOT NULL DEFAULT '',
    print_spec          TEXT NOT NULL DEFAULT '',
    is_printed          BOOLEAN NOT NULL DEFAULT FALSE,
    is_die_cut          BOOLEAN NOT NULL DEFAULT FALSE,
    nominal_weight_kg   NUMERIC(20,6),
    annual_qty          NUMERIC(20,6) NOT NULL,
    uom                 TEXT NOT NULL DEFAULT 'piece',
    notes               TEXT NOT NULL DEFAULT '',
    active              BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID,
    UNIQUE (rfx_id, line_number),
    UNIQUE (rfx_id, item_code)
);

-- 3. Vendors & RFx Participation
CREATE TABLE IF NOT EXISTS vendors (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    vendor_code         TEXT NOT NULL UNIQUE,
    name                TEXT NOT NULL,
    city                TEXT NOT NULL DEFAULT '',
    state               TEXT NOT NULL DEFAULT '',
    contact_name        TEXT NOT NULL DEFAULT '',
    email               TEXT NOT NULL DEFAULT '',
    gstin               TEXT NOT NULL DEFAULT '',
    notes               TEXT NOT NULL DEFAULT '',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

CREATE TABLE IF NOT EXISTS rfx_vendors (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                      UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id                   UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    invited_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    response_status             TEXT NOT NULL DEFAULT 'pending'
                                CHECK (response_status IN ('pending', 'partial', 'received', 'clarified', 'disqualified')),
    qualification_status        TEXT NOT NULL DEFAULT 'pending_review'
                                CHECK (qualification_status IN ('qualified', 'disqualified', 'pending_review')),
    qualification_reasons_jsonb JSONB NOT NULL DEFAULT '[]'::jsonb,
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID,
    UNIQUE (rfx_id, vendor_id)
);

-- 4. Stubbed Email Outbox / Inbox (explicitly simulated)
CREATE TABLE IF NOT EXISTS emails (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id           UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    direction           TEXT NOT NULL CHECK (direction IN ('outbound', 'inbound')),
    email_type          TEXT NOT NULL CHECK (email_type IN ('rfx_invite', 'vendor_reply', 'clarification_request', 'clarification_reply')),
    subject             TEXT NOT NULL,
    body_text           TEXT NOT NULL,
    from_addr           TEXT NOT NULL DEFAULT '',
    to_addr             TEXT NOT NULL DEFAULT '',
    status              TEXT NOT NULL CHECK (status IN ('draft', 'sent_stub', 'received_stub')),
    in_reply_to_id      UUID REFERENCES emails(id) ON DELETE RESTRICT,
    is_stubbed          BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    sent_at             TIMESTAMPTZ,
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

-- 5. Documents, Immutable Versions & Isolated BYTEA Blob Storage
CREATE TABLE IF NOT EXISTS documents (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id               UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    logical_name            TEXT NOT NULL,
    doc_kind                TEXT NOT NULL CHECK (doc_kind IN ('quote', 'certificate', 'test_report', 'questionnaire', 'price_history', 'other')),
    cert_type               TEXT,
    current_version_num     INTEGER NOT NULL DEFAULT 0,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID,
    UNIQUE (rfx_id, vendor_id, logical_name)
);

CREATE TABLE IF NOT EXISTS document_versions (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id                 UUID NOT NULL REFERENCES documents(id) ON DELETE RESTRICT,
    email_id                    UUID REFERENCES emails(id) ON DELETE RESTRICT,
    version_num                 INTEGER NOT NULL,
    original_filename           TEXT NOT NULL,
    file_format                 TEXT NOT NULL CHECK (file_format IN ('xlsx', 'pdf', 'docx', 'jpg', 'jpeg', 'png', 'eml', 'txt', 'csv')),
    mime_type                   TEXT NOT NULL,
    sha256                      TEXT NOT NULL,
    byte_size                   BIGINT NOT NULL,
    is_duplicate_of_version_id  UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    cert_valid_from             TEXT,
    cert_valid_until            TEXT,
    cert_issuer                 TEXT,
    cert_number                 TEXT,
    uploaded_by                 TEXT NOT NULL DEFAULT 'seed',
    ingestion_notes_jsonb       JSONB NOT NULL DEFAULT '{}'::jsonb,
    uploaded_at                 TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID,
    UNIQUE (document_id, version_num)
);
CREATE INDEX IF NOT EXISTS idx_doc_versions_sha256 ON document_versions(sha256);

-- Strictly immutable binary content storage (never updated or deleted)
CREATE TABLE IF NOT EXISTS document_blobs (
    document_version_id     UUID PRIMARY KEY REFERENCES document_versions(id) ON DELETE RESTRICT,
    content                 BYTEA NOT NULL
);

-- 6. Evidence Locators & Optional Visual Crops
CREATE TABLE IF NOT EXISTS evidence (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_version_id     UUID NOT NULL REFERENCES document_versions(id) ON DELETE RESTRICT,
    source_type             TEXT NOT NULL CHECK (source_type IN (
                                'xlsx_cell', 'pdf_text', 'pdf_region', 'docx_paragraph',
                                'docx_table_cell', 'image_region', 'email_span', 'computed_ref', 'historical_ref'
                            )),
    page_num                INTEGER,
    sheet_name              TEXT,
    cell_ref                TEXT,
    paragraph_idx           INTEGER,
    bbox_jsonb              JSONB,
    verbatim_text           TEXT NOT NULL,
    crop_blob               BYTEA,
    crop_mime_type          TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);

-- 7. OpenAI Model Execution Audit Runs (immutable append-only, never stores secrets)
CREATE TABLE IF NOT EXISTS model_execution_runs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID REFERENCES rfx(id) ON DELETE RESTRICT,
    document_version_id     UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    purpose                 TEXT NOT NULL CHECK (purpose IN (
                                'extract', 'vision', 'verify', 'match', 'cert_extract',
                                'questionnaire_extract', 'copilot', 'analyst', 'clarification'
                            )),
    model_id                TEXT NOT NULL,
    prompt_version          TEXT NOT NULL DEFAULT 'v1',
    schema_version          TEXT NOT NULL DEFAULT 'v1',
    status                  TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed', 'timed_out')),
    latency_ms              INTEGER,
    token_usage_jsonb       JSONB,
    raw_output_jsonb        JSONB,
    validation_errors_jsonb JSONB NOT NULL DEFAULT '[]'::jsonb,
    injection_flags_jsonb   JSONB NOT NULL DEFAULT '[]'::jsonb,
    error_message           TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. Historical Last-Year Prices
CREATE TABLE IF NOT EXISTS historical_prices (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                      UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    rfx_line_item_id            UUID NOT NULL REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    vendor_id                   UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    price_inr_per_piece         NUMERIC(20,6) NOT NULL,
    original_price              NUMERIC(20,6) NOT NULL,
    original_unit               TEXT NOT NULL DEFAULT 'per_piece',
    period_label                TEXT NOT NULL DEFAULT 'FY2025-26',
    source_document_version_id  UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    evidence_id                 UUID REFERENCES evidence(id) ON DELETE RESTRICT,
    notes                       TEXT NOT NULL DEFAULT '',
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID
);
CREATE INDEX IF NOT EXISTS idx_hist_prices_line_vendor ON historical_prices(rfx_id, rfx_line_item_id, vendor_id);

-- 9. Extracted Values (append-only lineage, soft-deletable with RFx)
CREATE TABLE IF NOT EXISTS extracted_values (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_run_id            UUID REFERENCES model_execution_runs(id) ON DELETE RESTRICT,
    document_version_id         UUID NOT NULL REFERENCES document_versions(id) ON DELETE RESTRICT,
    rfx_id                      UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id                   UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    matched_line_item_id        UUID REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    match_status                TEXT NOT NULL DEFAULT 'unmatched'
                                CHECK (match_status IN ('matched', 'ambiguous', 'unmatched', 'rate_card_rule')),
    match_candidates_jsonb      JSONB NOT NULL DEFAULT '[]'::jsonb,
    match_reason                TEXT NOT NULL DEFAULT '',
    raw_item_text               TEXT NOT NULL,
    raw_price_str               TEXT NOT NULL,
    parsed_price                NUMERIC(20,6),
    raw_currency                TEXT,
    raw_unit_basis              TEXT,
    pack_size                   NUMERIC(20,6),
    tax_basis_raw               TEXT,
    tax_rate_pct_raw            NUMERIC(20,6),
    freight_basis_raw           TEXT,
    ply_scope                   INTEGER,
    print_scope                 TEXT,
    spec_deviation_note         TEXT,
    alt_reading_group_id        UUID,
    evidence_id                 UUID REFERENCES evidence(id) ON DELETE RESTRICT,
    verification_checks_jsonb   JSONB NOT NULL DEFAULT '{}'::jsonb,
    status                      TEXT NOT NULL CHECK (status IN ('stated', 'derived', 'assumed', 'ambiguous', 'missing', 'buyer_confirmed')),
    is_active                   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID
);
CREATE INDEX IF NOT EXISTS idx_extracted_values_lookup ON extracted_values(rfx_id, vendor_id, matched_line_item_id, is_active);

-- 10. Extracted Header Terms
CREATE TABLE IF NOT EXISTS extracted_header_terms (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_run_id        UUID REFERENCES model_execution_runs(id) ON DELETE RESTRICT,
    document_version_id     UUID NOT NULL REFERENCES document_versions(id) ON DELETE RESTRICT,
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id               UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    term_type               TEXT NOT NULL CHECK (term_type IN (
                                'discount', 'freight', 'tax', 'validity', 'payment_terms',
                                'lead_time', 'moq', 'surcharge', 'price_basis_ref', 'other'
                            )),
    raw_value               TEXT NOT NULL,
    structured_jsonb        JSONB NOT NULL DEFAULT '{}'::jsonb,
    evidence_id             UUID REFERENCES evidence(id) ON DELETE RESTRICT,
    status                  TEXT NOT NULL CHECK (status IN ('stated', 'derived', 'assumed', 'ambiguous', 'missing', 'buyer_confirmed')),
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);

-- 11. Quality Questionnaire & Responses
CREATE TABLE IF NOT EXISTS questionnaire_questions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    q_num                   INTEGER NOT NULL,
    category                TEXT NOT NULL DEFAULT '',
    question_text           TEXT NOT NULL,
    is_mandatory            BOOLEAN NOT NULL DEFAULT FALSE,
    requires_attachment     BOOLEAN NOT NULL DEFAULT FALSE,
    required_cert_type      TEXT,
    expected_answer_type    TEXT NOT NULL DEFAULT 'yes_no',
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID,
    UNIQUE (rfx_id, q_num)
);

CREATE TABLE IF NOT EXISTS questionnaire_responses (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_run_id            UUID REFERENCES model_execution_runs(id) ON DELETE RESTRICT,
    rfx_id                      UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id                   UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    question_id                 UUID NOT NULL REFERENCES questionnaire_questions(id) ON DELETE RESTRICT,
    document_version_id         UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    raw_answer                  TEXT,
    normalized_answer           TEXT,
    linked_certificate_doc_id   UUID REFERENCES documents(id) ON DELETE RESTRICT,
    proof_status                TEXT NOT NULL DEFAULT 'unverified'
                                CHECK (proof_status IN ('verified', 'missing_doc', 'expired_doc', 'claimed_only', 'not_required', 'unverified')),
    evidence_id                 UUID REFERENCES evidence(id) ON DELETE RESTRICT,
    status                      TEXT NOT NULL CHECK (status IN ('stated', 'derived', 'assumed', 'ambiguous', 'missing', 'buyer_confirmed')),
    is_active                   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID
);

-- 12. Deterministic Recalc Runs, Normalized Values & Conversion Records
CREATE TABLE IF NOT EXISTS recalc_runs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    trigger_reason      TEXT NOT NULL,
    summary_jsonb       JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at        TIMESTAMPTZ,
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

CREATE TABLE IF NOT EXISTS normalized_values (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    recalc_run_id               UUID NOT NULL REFERENCES recalc_runs(id) ON DELETE RESTRICT,
    rfx_id                      UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    rfx_line_item_id            UUID NOT NULL REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    vendor_id                   UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    source_extracted_value_id   UUID REFERENCES extracted_values(id) ON DELETE RESTRICT,
    source_doc_version_id       UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    base_unit_inr               NUMERIC(20,6),
    freight_per_piece_inr       NUMERIC(20,6),
    landed_ex_tax_inr           NUMERIC(20,6),
    sensitivity_low_inr         NUMERIC(20,6),
    sensitivity_high_inr        NUMERIC(20,6),
    annual_line_spend_inr       NUMERIC(20,6),
    freight_basis               TEXT NOT NULL DEFAULT 'unknown',
    tax_basis                   TEXT NOT NULL DEFAULT 'ex_tax',
    weight_used_kg              NUMERIC(20,6),
    weight_source               TEXT,
    conversion_formula          TEXT NOT NULL DEFAULT '',
    flags_jsonb                 JSONB NOT NULL DEFAULT '[]'::jsonb,
    status                      TEXT NOT NULL CHECK (status IN ('stated', 'derived', 'assumed', 'ambiguous', 'missing', 'buyer_confirmed')),
    is_current                  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID
);
CREATE INDEX IF NOT EXISTS idx_norm_current ON normalized_values(rfx_id, rfx_line_item_id, vendor_id, is_current);

CREATE TABLE IF NOT EXISTS conversion_records (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    normalized_value_id     UUID NOT NULL REFERENCES normalized_values(id) ON DELETE RESTRICT,
    step_order              INTEGER NOT NULL,
    step_name               TEXT NOT NULL,
    formula                 TEXT NOT NULL,
    inputs_jsonb            JSONB NOT NULL DEFAULT '{}'::jsonb,
    output_value            NUMERIC(20,6),
    output_unit             TEXT NOT NULL DEFAULT '',
    note                    TEXT NOT NULL DEFAULT '',
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);

-- 13. Issues & Immutable Buyer Decisions
CREATE TABLE IF NOT EXISTS issues (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id               UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    rfx_line_item_id        UUID REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    document_version_id     UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    issue_type              TEXT NOT NULL,
    severity                TEXT NOT NULL CHECK (severity IN ('blocker', 'material', 'info')),
    title                   TEXT NOT NULL,
    description             TEXT NOT NULL,
    inr_impact              NUMERIC(20,6),
    impact_basis            TEXT NOT NULL DEFAULT '',
    evidence_ids_jsonb      JSONB NOT NULL DEFAULT '[]'::jsonb,
    dedup_key               TEXT,
    status                  TEXT NOT NULL DEFAULT 'open'
                            CHECK (status IN ('open', 'confirmed', 'corrected', 'assumed', 'clarification_sent', 'dismissed')),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at             TIMESTAMPTZ,
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_issues_dedup ON issues(rfx_id, dedup_key) WHERE dedup_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS decisions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    issue_id                UUID REFERENCES issues(id) ON DELETE RESTRICT,
    action_type             TEXT NOT NULL CHECK (action_type IN (
                                'confirm', 'correct', 'set_assumption', 'draft_clarification',
                                'override_fx', 'override_freight', 'override_weight',
                                'resolve_conflict', 'approve_rfx', 'approve_award', 'map_unmatched_row'
                            )),
    target_table            TEXT NOT NULL,
    target_id               TEXT NOT NULL,
    previous_value_jsonb    JSONB,
    new_value_jsonb         JSONB NOT NULL,
    rationale               TEXT NOT NULL,
    actor                   TEXT NOT NULL DEFAULT 'buyer',
    clarification_email_id  UUID REFERENCES emails(id) ON DELETE RESTRICT,
    recalc_run_id           UUID REFERENCES recalc_runs(id) ON DELETE RESTRICT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Enforce immutability of decisions & audit_events logs at PostgreSQL layer
CREATE OR REPLACE FUNCTION prevent_decision_mutation()
RETURNS TRIGGER AS $$
BEGIN
    RAISE EXCEPTION 'Audit/decision log records are immutable and cannot be modified or deleted.';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_decisions_immutable_update ON decisions;
CREATE TRIGGER trg_decisions_immutable_update
    BEFORE UPDATE OR DELETE ON decisions
    FOR EACH ROW EXECUTE FUNCTION prevent_decision_mutation();

-- Immutable lifecycle audit events (never stores passwords/secrets)
CREATE TABLE IF NOT EXISTS audit_events (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id          UUID REFERENCES rfx(id) ON DELETE RESTRICT,
    rfx_number      BIGINT,
    entity_type     TEXT NOT NULL,
    entity_id       UUID,
    event_type      TEXT NOT NULL CHECK (event_type IN (
                        'rfx_created', 'rfx_soft_deleted', 'rfx_restored',
                        'delete_password_failed', 'entity_soft_deleted', 'entity_restored',
                        'currency_updated', 'export_created', 'sudo_triggered',
                        'duplicate_detected', 'revision_created', 'revision_accepted',
                        'revision_rejected', 'revision_partially_accepted',
                        'revision_clarification_requested', 'email_share_saved',
                        'sudo_vendor_added', 'sudo_vendor_modified'
                    )),
    actor           TEXT NOT NULL DEFAULT 'buyer',
    reason          TEXT NOT NULL DEFAULT '',
    metadata_jsonb  JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_events_rfx ON audit_events(rfx_id, created_at DESC);

-- Durable PostgreSQL-backed Worker & Queue System (2 concurrent workers via FOR UPDATE SKIP LOCKED)
CREATE TABLE IF NOT EXISTS background_jobs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID REFERENCES rfx(id) ON DELETE RESTRICT,
    job_type            TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT 'queued'
                        CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    priority            INTEGER NOT NULL DEFAULT 100,
    payload_jsonb       JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_jsonb        JSONB,
    error_message       TEXT,
    attempt_count       INTEGER NOT NULL DEFAULT 0,
    max_attempts        INTEGER NOT NULL DEFAULT 2 CHECK (max_attempts >= 1),
    worker_id           TEXT,
    idempotency_key     TEXT UNIQUE,
    requested_by        TEXT NOT NULL DEFAULT 'buyer',
    queued_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    started_at          TIMESTAMPTZ,
    heartbeat_at        TIMESTAMPTZ,
    completed_at        TIMESTAMPTZ,
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);
CREATE INDEX IF NOT EXISTS idx_bg_jobs_claim
    ON background_jobs (priority ASC, queued_at ASC)
    WHERE status = 'queued' AND deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bg_jobs_rfx
    ON background_jobs (rfx_id, queued_at DESC)
    WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_bg_jobs_status
    ON background_jobs (status, queued_at DESC)
    WHERE deleted_at IS NULL;

-- Immutable currency rate & default-amount change history
CREATE TABLE IF NOT EXISTS currency_rate_history (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    currency_code       TEXT NOT NULL CHECK (currency_code IN ('USD', 'EUR')),
    previous_rate_inr   NUMERIC(20,6),
    new_rate_inr        NUMERIC(20,6) NOT NULL CHECK (new_rate_inr > 0),
    default_amount      NUMERIC(20,6) NOT NULL CHECK (default_amount > 0),
    rate_source         TEXT NOT NULL DEFAULT '',
    effective_date      TEXT NOT NULL DEFAULT '',
    rationale           TEXT NOT NULL DEFAULT '',
    decision_id         UUID REFERENCES decisions(id) ON DELETE RESTRICT,
    actor               TEXT NOT NULL DEFAULT 'buyer',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_currency_hist_rfx ON currency_rate_history(rfx_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_currency_history_immutable ON currency_rate_history;
CREATE TRIGGER trg_currency_history_immutable
    BEFORE UPDATE OR DELETE ON currency_rate_history
    FOR EACH ROW EXECUTE FUNCTION prevent_decision_mutation();

-- Hidden /sudo operational execution logs (idempotent per key, scoped to one RFx)
CREATE TABLE IF NOT EXISTS sudo_execution_logs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    action_type             TEXT NOT NULL,
    idempotency_key         TEXT UNIQUE,
    status                  TEXT NOT NULL CHECK (status IN ('running', 'succeeded', 'failed')),
    request_payload_jsonb   JSONB NOT NULL DEFAULT '{}'::jsonb,
    result_jsonb            JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message           TEXT,
    actor                   TEXT NOT NULL DEFAULT 'operator',
    started_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at            TIMESTAMPTZ,
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);
CREATE INDEX IF NOT EXISTS idx_sudo_exec_rfx ON sudo_execution_logs(rfx_id, started_at DESC);

-- Seller quotation deduplication & immutable revision workflow tables
CREATE TABLE IF NOT EXISTS quotation_revisions (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                      UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id                   UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    previous_doc_version_id     UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    new_doc_version_id          UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    email_id                    UUID REFERENCES emails(id) ON DELETE RESTRICT,
    revision_kind               TEXT NOT NULL CHECK (revision_kind IN (
                                    'new_submission', 'exact_duplicate', 'revised_quotation',
                                    'partial_amendment', 'clarification', 'conflict'
                                )),
    status                      TEXT NOT NULL DEFAULT 'pending_review' CHECK (status IN (
                                    'pending_review', 'accepted', 'rejected',
                                    'partially_accepted', 'clarification_requested', 'ignored'
                                )),
    summary_jsonb               JSONB NOT NULL DEFAULT '{}'::jsonb,
    diff_jsonb                  JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_comparable_impact_inr NUMERIC(20,6),
    decision_id                 UUID REFERENCES decisions(id) ON DELETE RESTRICT,
    reviewed_by                 TEXT,
    review_note                 TEXT NOT NULL DEFAULT '',
    reviewed_at                 TIMESTAMPTZ,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID
);
CREATE INDEX IF NOT EXISTS idx_quote_rev_rfx_status ON quotation_revisions(rfx_id, status, created_at DESC);

CREATE TABLE IF NOT EXISTS accepted_amendments (
    id                              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                          UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id                       UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    revision_id                     UUID NOT NULL REFERENCES quotation_revisions(id) ON DELETE RESTRICT,
    rfx_line_item_id                UUID REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    previous_extracted_value_id     UUID REFERENCES extracted_values(id) ON DELETE RESTRICT,
    new_extracted_value_id          UUID REFERENCES extracted_values(id) ON DELETE RESTRICT,
    field_changed                   TEXT NOT NULL,
    previous_value_jsonb            JSONB NOT NULL DEFAULT '{}'::jsonb,
    accepted_value_jsonb            JSONB NOT NULL DEFAULT '{}'::jsonb,
    decision_id                     UUID REFERENCES decisions(id) ON DELETE RESTRICT,
    created_at                      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

DROP TRIGGER IF EXISTS trg_accepted_amendments_immutable ON accepted_amendments;
CREATE TRIGGER trg_accepted_amendments_immutable
    BEFORE UPDATE OR DELETE ON accepted_amendments
    FOR EACH ROW EXECUTE FUNCTION prevent_decision_mutation();

CREATE TABLE IF NOT EXISTS dedup_events (
    id                              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                          UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id                       UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    document_version_id             UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    matched_document_version_id     UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    email_id                        UUID REFERENCES emails(id) ON DELETE RESTRICT,
    dedup_kind                      TEXT NOT NULL CHECK (dedup_kind IN (
                                        'exact_sha256', 'email_replay', 'content_similarity',
                                        'duplicate_line_item', 'metadata_variant'
                                    )),
    details_jsonb                   JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at                      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_dedup_events_rfx ON dedup_events(rfx_id, created_at DESC);

DROP TRIGGER IF EXISTS trg_dedup_events_immutable ON dedup_events;
CREATE TRIGGER trg_dedup_events_immutable
    BEFORE UPDATE OR DELETE ON dedup_events
    FOR EACH ROW EXECUTE FUNCTION prevent_decision_mutation();

DROP TRIGGER IF EXISTS trg_audit_events_immutable ON audit_events;
CREATE TRIGGER trg_audit_events_immutable
    BEFORE UPDATE OR DELETE ON audit_events
    FOR EACH ROW EXECUTE FUNCTION prevent_decision_mutation();

-- Buyer-confirmed overrides & assumptions (authoritative input to recalc)
CREATE TABLE IF NOT EXISTS buyer_overrides (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id           UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    rfx_line_item_id    UUID REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    override_type       TEXT NOT NULL CHECK (override_type IN (
                            'unit_price_inr_pc', 'pack_size', 'freight_per_piece_inr',
                            'weight_kg', 'spec_accepted', 'discount_applied', 'line_excluded'
                        )),
    override_value_dec  NUMERIC(20,6),
    override_value_text TEXT,
    status_label        TEXT NOT NULL CHECK (status_label IN ('buyer_confirmed', 'assumed')),
    decision_id         UUID REFERENCES decisions(id) ON DELETE RESTRICT,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

-- 14. Award Scenarios & Allocations
CREATE TABLE IF NOT EXISTS award_scenarios (
    id                              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                          UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    recalc_run_id                   UUID REFERENCES recalc_runs(id) ON DELETE RESTRICT,
    name                            TEXT NOT NULL,
    constraints_jsonb               JSONB NOT NULL,
    total_cost_inr                  NUMERIC(20,6),
    covered_lines_count             INTEGER NOT NULL DEFAULT 0,
    total_lines_count               INTEGER NOT NULL DEFAULT 30,
    comparable_yoy_savings_inr      NUMERIC(20,6),
    comparable_yoy_lines_count      INTEGER NOT NULL DEFAULT 0,
    is_provisional                  BOOLEAN NOT NULL DEFAULT TRUE,
    provisional_reasons_jsonb       JSONB NOT NULL DEFAULT '[]'::jsonb,
    exclusions_jsonb                JSONB NOT NULL DEFAULT '[]'::jsonb,
    assumptions_jsonb               JSONB NOT NULL DEFAULT '[]'::jsonb,
    open_blocker_issue_ids_jsonb    JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at                      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                      TIMESTAMPTZ,
    deleted_batch_id                UUID
);

CREATE TABLE IF NOT EXISTS award_allocations (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scenario_id             UUID NOT NULL REFERENCES award_scenarios(id) ON DELETE RESTRICT,
    rfx_line_item_id        UUID NOT NULL REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    vendor_id               UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    allocated_qty           NUMERIC(20,6) NOT NULL,
    effective_unit_inr      NUMERIC(20,6),
    freight_inr             NUMERIC(20,6),
    discount_applied_jsonb  JSONB,
    line_total_inr          NUMERIC(20,6),
    status                  TEXT NOT NULL CHECK (status IN ('stated', 'derived', 'assumed', 'ambiguous', 'missing', 'buyer_confirmed')),
    selection_reason        TEXT NOT NULL DEFAULT '',
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);

-- 15. Natural Language Analyst Sessions, Messages & Result-Bound Query Results
CREATE TABLE IF NOT EXISTS analyst_sessions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id              UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    title               TEXT NOT NULL DEFAULT 'Analyst Session',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

CREATE TABLE IF NOT EXISTS query_results (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id              UUID NOT NULL REFERENCES analyst_sessions(id) ON DELETE RESTRICT,
    tool_name               TEXT NOT NULL,
    query_or_params_jsonb   JSONB NOT NULL,
    columns_jsonb           JSONB NOT NULL,
    rows_jsonb              JSONB NOT NULL,
    row_count               INTEGER NOT NULL,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);

CREATE TABLE IF NOT EXISTS analyst_messages (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id              UUID NOT NULL REFERENCES analyst_sessions(id) ON DELETE RESTRICT,
    role                    TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content                 TEXT NOT NULL,
    tool_calls_jsonb        JSONB NOT NULL DEFAULT '[]'::jsonb,
    chart_specs_jsonb       JSONB NOT NULL DEFAULT '[]'::jsonb,
    query_result_ids_jsonb  JSONB NOT NULL DEFAULT '[]'::jsonb,
    basis_jsonb             JSONB NOT NULL DEFAULT '{}'::jsonb,
    verified_numbers_jsonb  JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);

-- ============================================================================
-- Idempotent upgrade block for existing databases (safe no-op on fresh schema)
-- ============================================================================
DO $$
DECLARE
    tbl TEXT;
    max_num BIGINT;
    fk_rec RECORD;
    col_defs TEXT;
    ref_cols TEXT;
    cur_schema TEXT := current_schema();
    mutable_tables TEXT[] := ARRAY[
        'rfx', 'rfx_versions', 'rfx_line_items', 'vendors', 'rfx_vendors',
        'emails', 'documents', 'document_versions', 'evidence',
        'historical_prices', 'extracted_values', 'extracted_header_terms',
        'questionnaire_questions', 'questionnaire_responses',
        'recalc_runs', 'normalized_values', 'conversion_records',
        'issues', 'buyer_overrides', 'award_scenarios', 'award_allocations',
        'analyst_sessions', 'query_results', 'analyst_messages',
        'sudo_execution_logs', 'quotation_revisions'
    ];
BEGIN
    -- Ensure RFx dual-ID, EUR currency, default-amount & soft-delete metadata columns exist
    ALTER TABLE rfx
        ADD COLUMN IF NOT EXISTS rfx_number BIGINT,
        ADD COLUMN IF NOT EXISTS idempotency_key TEXT,
        ADD COLUMN IF NOT EXISTS deleted_by TEXT,
        ADD COLUMN IF NOT EXISTS delete_reason TEXT,
        ADD COLUMN IF NOT EXISTS fx_usd_default_amount NUMERIC(20,6) NOT NULL DEFAULT 100.000000,
        ADD COLUMN IF NOT EXISTS fx_rate_eur_inr NUMERIC(20,6) NOT NULL DEFAULT 93.500000,
        ADD COLUMN IF NOT EXISTS fx_eur_rate_source TEXT NOT NULL DEFAULT 'Reference rate (editable buyer assumption)',
        ADD COLUMN IF NOT EXISTS fx_eur_rate_date TEXT NOT NULL DEFAULT '2026-10-15',
        ADD COLUMN IF NOT EXISTS fx_eur_default_amount NUMERIC(20,6) NOT NULL DEFAULT 100.000000;

    -- Ensure revision governance columns exist on existing tables
    ALTER TABLE document_versions
        ADD COLUMN IF NOT EXISTS revision_status TEXT NOT NULL DEFAULT 'accepted',
        ADD COLUMN IF NOT EXISTS previous_version_id UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
        ADD COLUMN IF NOT EXISTS quotation_reference TEXT;
    ALTER TABLE extracted_values
        ADD COLUMN IF NOT EXISTS revision_status TEXT NOT NULL DEFAULT 'accepted';
    ALTER TABLE extracted_header_terms
        ADD COLUMN IF NOT EXISTS revision_status TEXT NOT NULL DEFAULT 'accepted';

    -- Org-wide vendor persona, logistics, credit, lead-time & toll/duty columns
    ALTER TABLE vendors
        ADD COLUMN IF NOT EXISTS origin_city TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS origin_state TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS origin_country TEXT NOT NULL DEFAULT 'IN',
        ADD COLUMN IF NOT EXISTS default_currency TEXT NOT NULL DEFAULT 'INR',
        ADD COLUMN IF NOT EXISTS shipping_responsibility TEXT NOT NULL DEFAULT 'unknown',
        ADD COLUMN IF NOT EXISTS includes_shipping_usually BOOLEAN,
        ADD COLUMN IF NOT EXISTS typical_lead_time_days INTEGER,
        ADD COLUMN IF NOT EXISTS typical_credit_days INTEGER,
        ADD COLUMN IF NOT EXISTS typical_tax_basis TEXT NOT NULL DEFAULT 'unknown',
        ADD COLUMN IF NOT EXISTS requires_tolls_or_duties BOOLEAN,
        ADD COLUMN IF NOT EXISTS typical_toll_duty_pct NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS typical_toll_duty_fixed_inr NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS structured_persona_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb,
        ADD COLUMN IF NOT EXISTS profile_updated_at TIMESTAMPTZ;

    -- RFx TCO & buyer location columns (0% = explicitly disabled until buyer configures)
    ALTER TABLE rfx
        ADD COLUMN IF NOT EXISTS buyer_state TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS buyer_country TEXT NOT NULL DEFAULT 'IN',
        ADD COLUMN IF NOT EXISTS cost_of_capital_pct_annual NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
        ADD COLUMN IF NOT EXISTS target_lead_time_days INTEGER,
        ADD COLUMN IF NOT EXISTS delay_cost_pct_per_day NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
        ADD COLUMN IF NOT EXISTS credit_benchmark_days INTEGER NOT NULL DEFAULT 30,
        ADD COLUMN IF NOT EXISTS questionnaire_locked_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS questionnaire_locked_by TEXT;

    -- Backfill questionnaire lock on legacy RFx events that already sent invites or received quotes
    UPDATE rfx r
    SET questionnaire_locked_at = COALESCE(r.approved_at, r.updated_at, NOW()),
        questionnaire_locked_by = COALESCE(r.questionnaire_locked_by, 'system_migration')
    WHERE r.questionnaire_locked_at IS NULL
      AND (
          EXISTS (SELECT 1 FROM emails e WHERE e.rfx_id = r.id AND e.email_type = 'rfx_invite' AND e.deleted_at IS NULL)
          OR EXISTS (SELECT 1 FROM normalized_values nv WHERE nv.rfx_id = r.id AND nv.deleted_at IS NULL)
      );

    -- Org-wide FX defaults (USD=95 INR, EUR=100 INR)
    ALTER TABLE rfx ALTER COLUMN fx_rate_usd_inr SET DEFAULT 95.000000;
    ALTER TABLE rfx ALTER COLUMN fx_rate_eur_inr SET DEFAULT 100.000000;

    -- Flexible line-item specs for non-box packaging items (e.g., twine in kg with thickness mm, tape/film in rolls)
    ALTER TABLE rfx_line_items
        ALTER COLUMN ply DROP NOT NULL,
        ALTER COLUMN length_mm DROP NOT NULL,
        ALTER COLUMN width_mm DROP NOT NULL,
        ALTER COLUMN height_mm DROP NOT NULL,
        ALTER COLUMN flute_type SET DEFAULT '';
    ALTER TABLE rfx_line_items
        ADD COLUMN IF NOT EXISTS item_kind TEXT NOT NULL DEFAULT 'corrugated_box',
        ADD COLUMN IF NOT EXISTS thickness_mm NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS dimension_spec TEXT NOT NULL DEFAULT '';
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.rfx_line_items')::regclass AND conname = 'rfx_line_items_ply_check') THEN
        ALTER TABLE rfx_line_items DROP CONSTRAINT rfx_line_items_ply_check;
    END IF;
    ALTER TABLE rfx_line_items ADD CONSTRAINT rfx_line_items_ply_check CHECK (ply IS NULL OR ply IN (3, 5, 7));

    -- RFx vendor logistics / lead-time / credit / toll-duty columns
    ALTER TABLE rfx_vendors
        ADD COLUMN IF NOT EXISTS origin_city TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS origin_state TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS origin_country TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS quoted_lead_time_days INTEGER,
        ADD COLUMN IF NOT EXISTS lead_time_status TEXT NOT NULL DEFAULT 'missing',
        ADD COLUMN IF NOT EXISTS quoted_credit_days INTEGER,
        ADD COLUMN IF NOT EXISTS credit_status TEXT NOT NULL DEFAULT 'missing',
        ADD COLUMN IF NOT EXISTS shipping_responsibility TEXT NOT NULL DEFAULT 'unknown',
        ADD COLUMN IF NOT EXISTS cross_border_kind TEXT NOT NULL DEFAULT 'unknown',
        ADD COLUMN IF NOT EXISTS toll_duty_pct NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS toll_duty_fixed_inr NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS toll_duty_status TEXT NOT NULL DEFAULT 'missing',
        ADD COLUMN IF NOT EXISTS vendor_feedback_summary_snapshot_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb;

    -- TCO & uncertainty signal columns on normalized_values
    ALTER TABLE normalized_values
        ADD COLUMN IF NOT EXISTS toll_duty_per_piece_inr NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS credit_cost_per_piece_inr NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS lead_time_cost_per_piece_inr NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS tco_unit_inr NUMERIC(20,6),
        ADD COLUMN IF NOT EXISTS uncertainty_signals_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb;

    -- Optional catalog / category tags on RFx line items
    ALTER TABLE rfx_line_items
        ADD COLUMN IF NOT EXISTS category_tags_jsonb JSONB NOT NULL DEFAULT '[]'::jsonb;

    -- Final Award state columns & expanded rfx.status CHECK constraint
    ALTER TABLE rfx
        ADD COLUMN IF NOT EXISTS awarded_scenario_id UUID REFERENCES award_scenarios(id) ON DELETE RESTRICT,
        ADD COLUMN IF NOT EXISTS awarded_at TIMESTAMPTZ,
        ADD COLUMN IF NOT EXISTS awarded_by TEXT,
        ADD COLUMN IF NOT EXISTS award_note TEXT NOT NULL DEFAULT '',
        ADD COLUMN IF NOT EXISTS award_scorecard_config_jsonb JSONB;
    ALTER TABLE award_scenarios
        ADD COLUMN IF NOT EXISTS scorecard_jsonb JSONB;
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.rfx')::regclass AND conname = 'rfx_status_check') THEN
        ALTER TABLE rfx DROP CONSTRAINT rfx_status_check;
    END IF;
    ALTER TABLE rfx ADD CONSTRAINT rfx_status_check CHECK (status IN ('draft', 'approved', 'awarded', 'closed'));

    -- Expand audit_events.event_type and decisions.action_type CHECK constraints idempotently
    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.audit_events')::regclass AND conname = 'audit_events_event_type_check') THEN
        ALTER TABLE audit_events DROP CONSTRAINT audit_events_event_type_check;
    END IF;
    ALTER TABLE audit_events ADD CONSTRAINT audit_events_event_type_check CHECK (event_type IN (
        'rfx_created', 'rfx_soft_deleted', 'rfx_restored',
        'delete_password_failed', 'entity_soft_deleted', 'entity_restored',
        'currency_updated', 'export_created', 'sudo_triggered',
        'duplicate_detected', 'revision_created', 'revision_accepted',
        'revision_rejected', 'revision_partially_accepted',
        'revision_clarification_requested', 'email_share_saved',
        'sudo_vendor_added', 'sudo_vendor_modified',
        'vendor_note_created', 'vendor_note_cleaned', 'vendor_note_updated',
        'vendor_profile_updated', 'questionnaire_updated', 'template_downloaded',
        'relative_rule_resolved', 'tco_config_updated',
        'org_profile_updated', 'org_office_saved', 'rfx_office_changed',
        'award_finalized', 'scorecard_config_updated',
        'revision_auto_activated', 'revision_ignored', 'document_reingested'
    ));

    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.quotation_revisions')::regclass AND conname = 'quotation_revisions_status_check') THEN
        ALTER TABLE quotation_revisions DROP CONSTRAINT quotation_revisions_status_check;
    END IF;
    ALTER TABLE quotation_revisions ADD CONSTRAINT quotation_revisions_status_check CHECK (status IN (
        'pending_review', 'accepted', 'rejected',
        'partially_accepted', 'clarification_requested', 'ignored'
    ));

    IF EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.decisions')::regclass AND conname = 'decisions_action_type_check') THEN
        ALTER TABLE decisions DROP CONSTRAINT decisions_action_type_check;
    END IF;
    ALTER TABLE decisions ADD CONSTRAINT decisions_action_type_check CHECK (action_type IN (
        'confirm', 'correct', 'set_assumption', 'draft_clarification',
        'override_fx', 'override_freight', 'override_weight',
        'resolve_conflict', 'approve_rfx', 'approve_award', 'map_unmatched_row',
        'accept_revision', 'reject_revision', 'partial_accept_revision', 'ignore_revision'
    ));

    -- Backfill any pre-existing RFx rows deterministically starting at 1343
    WITH ordered AS (
        SELECT id, ROW_NUMBER() OVER (ORDER BY created_at ASC, id ASC) + 1342 AS num
        FROM rfx
        WHERE rfx_number IS NULL
    )
    UPDATE rfx SET rfx_number = ordered.num
    FROM ordered
    WHERE rfx.id = ordered.id;

    -- Keep sequence safely ahead of max existing rfx_number (or unused at 1343 when empty)
    SELECT MAX(rfx_number) INTO max_num FROM rfx;
    IF max_num IS NOT NULL THEN
        PERFORM setval('rfx_number_seq', GREATEST(max_num, 1343), true);
    ELSE
        PERFORM setval('rfx_number_seq', 1343, false);
    END IF;

    ALTER TABLE rfx ALTER COLUMN rfx_number SET NOT NULL;
    ALTER TABLE rfx ALTER COLUMN rfx_number SET DEFAULT nextval('rfx_number_seq');

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_rfx_number' AND connamespace = cur_schema::regnamespace) THEN
        IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.rfx')::regclass AND contype = 'u' AND pg_get_constraintdef(oid) = 'UNIQUE (rfx_number)') THEN
            ALTER TABLE rfx ADD CONSTRAINT uq_rfx_number UNIQUE (rfx_number);
        END IF;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.rfx')::regclass AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%rfx_number >= 1343%') THEN
        ALTER TABLE rfx ADD CONSTRAINT chk_rfx_number_min CHECK (rfx_number >= 1343);
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = (cur_schema || '.rfx')::regclass AND contype = 'u' AND pg_get_constraintdef(oid) = 'UNIQUE (idempotency_key)') THEN
        ALTER TABLE rfx ADD CONSTRAINT uq_rfx_idempotency_key UNIQUE (idempotency_key);
    END IF;

    -- Ensure soft-delete columns exist on every mutable table
    FOREACH tbl IN ARRAY mutable_tables LOOP
        EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ', tbl);
        EXECUTE format('ALTER TABLE %I ADD COLUMN IF NOT EXISTS deleted_batch_id UUID', tbl);
    END LOOP;

    -- Convert every ON DELETE CASCADE / SET NULL foreign key in this schema to ON DELETE RESTRICT
    FOR fk_rec IN
        SELECT
            pc.conname AS constraint_name,
            cls.relname AS table_name,
            ref_cls.relname AS ref_table_name,
            (
                SELECT string_agg(quote_ident(a.attname), ', ' ORDER BY ord.pos)
                FROM unnest(pc.conkey) WITH ORDINALITY AS ord(attnum, pos)
                JOIN pg_attribute a ON a.attrelid = pc.conrelid AND a.attnum = ord.attnum
            ) AS local_cols,
            (
                SELECT string_agg(quote_ident(a.attname), ', ' ORDER BY ord.pos)
                FROM unnest(pc.confkey) WITH ORDINALITY AS ord(attnum, pos)
                JOIN pg_attribute a ON a.attrelid = pc.confrelid AND a.attnum = ord.attnum
            ) AS foreign_cols
        FROM pg_constraint pc
        JOIN pg_class cls ON cls.oid = pc.conrelid
        JOIN pg_namespace ns ON ns.oid = cls.relnamespace
        JOIN pg_class ref_cls ON ref_cls.oid = pc.confrelid
        WHERE ns.nspname = cur_schema
          AND pc.contype = 'f'
          AND pc.confdeltype IN ('c', 'n')
    LOOP
        col_defs := fk_rec.local_cols;
        ref_cols := fk_rec.foreign_cols;
        EXECUTE format('ALTER TABLE %I.%I DROP CONSTRAINT %I', cur_schema, fk_rec.table_name, fk_rec.constraint_name);
        EXECUTE format(
            'ALTER TABLE %I.%I ADD CONSTRAINT %I FOREIGN KEY (%s) REFERENCES %I.%I (%s) ON DELETE RESTRICT',
            cur_schema, fk_rec.table_name, fk_rec.constraint_name,
            col_defs, cur_schema, fk_rec.ref_table_name, ref_cols
        );
    END LOOP;
END $$;

CREATE INDEX IF NOT EXISTS idx_rfx_active ON rfx(rfx_number DESC) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_rfx_deleted ON rfx(deleted_at DESC) WHERE deleted_at IS NOT NULL;

-- ============================================================================
-- 17. Org-Wide Vendor Feedback Notes, Taxonomy, Quote Ledger, Rules & Defaults
-- ============================================================================

CREATE TABLE IF NOT EXISTS vendor_feedback_notes (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    vendor_id               UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    rfx_id                  UUID REFERENCES rfx(id) ON DELETE RESTRICT,
    raw_note                TEXT NOT NULL,
    cleaned_summary         TEXT NOT NULL DEFAULT '',
    structured_traits_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb,
    tags_jsonb              JSONB NOT NULL DEFAULT '[]'::jsonb,
    source                  TEXT NOT NULL DEFAULT 'buyer_manual'
                            CHECK (source IN ('buyer_manual', 'post_rfx_feedback', 'ai_cleaned_confirmed')),
    status                  TEXT NOT NULL DEFAULT 'active'
                            CHECK (status IN ('draft', 'active', 'archived')),
    created_by              TEXT NOT NULL DEFAULT 'buyer',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);
CREATE INDEX IF NOT EXISTS idx_vendor_notes_lookup ON vendor_feedback_notes(vendor_id, status, created_at DESC) WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS vendor_note_revisions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    note_id                 UUID NOT NULL REFERENCES vendor_feedback_notes(id) ON DELETE RESTRICT,
    vendor_id               UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    revision_num            INTEGER NOT NULL,
    raw_note                TEXT NOT NULL,
    cleaned_summary         TEXT NOT NULL DEFAULT '',
    structured_traits_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb,
    tags_jsonb              JSONB NOT NULL DEFAULT '[]'::jsonb,
    change_reason           TEXT NOT NULL DEFAULT '',
    actor                   TEXT NOT NULL DEFAULT 'buyer',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_vendor_note_rev_note ON vendor_note_revisions(note_id, revision_num DESC);

DROP TRIGGER IF EXISTS trg_vendor_note_revisions_immutable ON vendor_note_revisions;
CREATE TRIGGER trg_vendor_note_revisions_immutable
    BEFORE UPDATE OR DELETE ON vendor_note_revisions
    FOR EACH ROW EXECUTE FUNCTION prevent_decision_mutation();

CREATE TABLE IF NOT EXISTS item_categories (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code                TEXT NOT NULL UNIQUE,
    name                TEXT NOT NULL,
    parent_id           UUID REFERENCES item_categories(id) ON DELETE RESTRICT,
    description         TEXT NOT NULL DEFAULT '',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

CREATE TABLE IF NOT EXISTS catalog_items (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    sku_code            TEXT NOT NULL UNIQUE,
    name                TEXT NOT NULL,
    uom                 TEXT NOT NULL DEFAULT 'piece',
    default_specs_jsonb JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

CREATE TABLE IF NOT EXISTS item_category_links (
    catalog_item_id     UUID NOT NULL REFERENCES catalog_items(id) ON DELETE RESTRICT,
    category_id         UUID NOT NULL REFERENCES item_categories(id) ON DELETE RESTRICT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (catalog_item_id, category_id)
);

ALTER TABLE rfx_line_items
    ADD COLUMN IF NOT EXISTS catalog_item_id UUID REFERENCES catalog_items(id) ON DELETE RESTRICT;

CREATE TABLE IF NOT EXISTS vendor_quote_history (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    vendor_id                   UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    catalog_item_id             UUID REFERENCES catalog_items(id) ON DELETE RESTRICT,
    rfx_id                      UUID REFERENCES rfx(id) ON DELETE RESTRICT,
    rfx_line_item_id            UUID REFERENCES rfx_line_items(id) ON DELETE RESTRICT,
    item_description            TEXT NOT NULL,
    item_code                   TEXT NOT NULL DEFAULT '',
    category_tags_jsonb         JSONB NOT NULL DEFAULT '[]'::jsonb,
    quote_kind                  TEXT NOT NULL DEFAULT 'last_quoted'
                                CHECK (quote_kind IN ('last_awarded', 'last_quoted', 'contract_active', 'imported_benchmark')),
    unit_price                  NUMERIC(20,6) NOT NULL,
    currency                    TEXT NOT NULL DEFAULT 'INR',
    unit_basis                  TEXT NOT NULL DEFAULT 'per_piece',
    pack_size                   NUMERIC(20,6),
    price_inr_per_piece         NUMERIC(20,6),
    effective_date              TEXT NOT NULL DEFAULT '',
    period_label                TEXT NOT NULL DEFAULT 'FY2025-26',
    source_document_version_id  UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    evidence_id                 UUID REFERENCES evidence(id) ON DELETE RESTRICT,
    notes                       TEXT NOT NULL DEFAULT '',
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at                  TIMESTAMPTZ,
    deleted_batch_id            UUID
);
CREATE INDEX IF NOT EXISTS idx_vqh_vendor_item ON vendor_quote_history(vendor_id, item_code, effective_date DESC) WHERE deleted_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_vqh_catalog ON vendor_quote_history(vendor_id, catalog_item_id, effective_date DESC) WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS relative_price_rules (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_id               UUID NOT NULL REFERENCES vendors(id) ON DELETE RESTRICT,
    document_version_id     UUID REFERENCES document_versions(id) ON DELETE RESTRICT,
    evidence_id             UUID REFERENCES evidence(id) ON DELETE RESTRICT,
    scope_type              TEXT NOT NULL CHECK (scope_type IN ('all_items', 'category', 'sku', 'line_item', 'ply', 'print_type')),
    scope_value             TEXT NOT NULL DEFAULT '*',
    anchor_type             TEXT NOT NULL DEFAULT 'unspecified_last_year'
                            CHECK (anchor_type IN ('last_awarded', 'last_quoted', 'last_contract', 'unspecified_last_year')),
    operator                TEXT NOT NULL CHECK (operator IN ('percent_delta', 'abs_delta', 'exact_same')),
    adjustment_value        NUMERIC(20,6),
    adjustment_unit         TEXT,
    raw_span                TEXT NOT NULL,
    ambiguity_note          TEXT,
    status                  TEXT NOT NULL DEFAULT 'derived'
                            CHECK (status IN ('stated', 'derived', 'assumed', 'ambiguous', 'missing', 'buyer_confirmed')),
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);
CREATE INDEX IF NOT EXISTS idx_rel_rules_rfx_vendor ON relative_price_rules(rfx_id, vendor_id) WHERE is_active = TRUE AND deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS default_questionnaire_templates (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    q_num                   INTEGER NOT NULL UNIQUE,
    category                TEXT NOT NULL,
    question_text           TEXT NOT NULL,
    is_mandatory            BOOLEAN NOT NULL DEFAULT FALSE,
    requires_attachment     BOOLEAN NOT NULL DEFAULT FALSE,
    required_cert_type      TEXT,
    expected_answer_type    TEXT NOT NULL DEFAULT 'yes_no',
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);

-- Seed 10 generic procurement comparability & compliance defaults idempotently (only if empty)
INSERT INTO default_questionnaire_templates
    (q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, expected_answer_type)
SELECT * FROM (VALUES
    (1, 'Quality & Certification', 'Do you hold a valid ISO 9001:2015 (or equivalent QMS) certification for the supplying facility? Please attach the certificate.', TRUE, TRUE, 'ISO_9001', 'yes_no'),
    (2, 'Quality & Testing', 'Can you provide a recent independent lab quality/performance test report (e.g., ECT/BCT or material compliance certificate)? Please attach.', TRUE, TRUE, 'ECT_TEST', 'yes_no'),
    (3, 'Commercial & Tax', 'Confirm quoted currency, GST/tax treatment (exclusive vs inclusive + exact rate %), and HSN/SAC classification.', TRUE, FALSE, NULL, 'text'),
    (4, 'Freight & Responsibility', 'Specify incoterms / shipping responsibility (Ex-Works, FOB, CIF, Delivered/FOR). Are you taking transit risk and insurance responsibility?', TRUE, FALSE, NULL, 'text'),
    (5, 'Origin & Statutory Tolls', 'State dispatch city, state, and country, and disclose any applicable interstate entry taxes, highway tolls, customs duties, or port charges.', TRUE, FALSE, NULL, 'text'),
    (6, 'Lead Time & Turnaround', 'Confirm standard production + shipping lead time (calendar days from PO to delivery at buyer dock) and rush turnaround capacity.', TRUE, FALSE, NULL, 'number_days'),
    (7, 'Credit & Payment Terms', 'State offered credit period (days from GRN/invoice), advance requirements (if any), and early-payment discount terms.', TRUE, FALSE, NULL, 'text'),
    (8, 'MOQ & Supply Capacity', 'Confirm minimum order quantity (MOQ) per SKU, batch lead times, and ability to meet estimated annual volume with peak-season buffer.', FALSE, FALSE, NULL, 'text'),
    (9, 'Quote Validity & Price Lock', 'Confirm quote validity period (days) and whether pricing is fixed or indexed to raw-material movements during the contract term.', FALSE, FALSE, NULL, 'number_days'),
    (10, 'Sustainability (Optional)', 'Do you hold FSC / PEFC / recycled-content sustainability certification? Please attach proof if available.', FALSE, TRUE, 'FSC', 'yes_no')
) AS seed(q_num, category, question_text, is_mandatory, requires_attachment, required_cert_type, expected_answer_type)
WHERE NOT EXISTS (SELECT 1 FROM default_questionnaire_templates);

-- Seed common generic packaging & indirect spend categories idempotently
INSERT INTO item_categories (code, name, description)
VALUES
    ('corrugated_3ply', 'Corrugated 3-Ply', '3-ply corrugated cartons and shippers'),
    ('corrugated_5ply', 'Corrugated 5-Ply', '5-ply corrugated master cartons'),
    ('corrugated_7ply', 'Corrugated 7-Ply', 'Heavy-duty 7-ply export cartons'),
    ('paper_products', 'Paper Products', 'Kraft paper, board, paper cartons, paper tapes'),
    ('plastics', 'Plastics & Films', 'Stretch film, poly bags, shrink wrap, PP/PET strapping'),
    ('packing_tape', 'Packing Tape & Adhesives', 'BOPP tape, kraft paper tape, sealing adhesives'),
    ('die_cut', 'Die-Cut & Partitions', 'Custom die-cut inserts, dividers, and partitions')
ON CONFLICT (code) DO NOTHING;

-- Backfill vendor_quote_history from existing vendor-specific historical_prices idempotently
INSERT INTO vendor_quote_history (
    vendor_id, rfx_id, rfx_line_item_id, item_description, item_code,
    quote_kind, unit_price, currency, unit_basis, price_inr_per_piece,
    period_label, source_document_version_id, evidence_id, notes
)
SELECT
    hp.vendor_id, hp.rfx_id, hp.rfx_line_item_id, l.description, l.item_code,
    'imported_benchmark', hp.original_price, 'INR', hp.original_unit, hp.price_inr_per_piece,
    hp.period_label, hp.source_document_version_id, hp.evidence_id, hp.notes
FROM historical_prices hp
JOIN rfx_line_items l ON l.id = hp.rfx_line_item_id
WHERE hp.vendor_id IS NOT NULL
  AND hp.deleted_at IS NULL
  AND NOT EXISTS (
      SELECT 1 FROM vendor_quote_history vqh
      WHERE vqh.vendor_id = hp.vendor_id
        AND vqh.rfx_line_item_id = hp.rfx_line_item_id
        AND vqh.period_label = hp.period_label
        AND vqh.deleted_at IS NULL
  );

-- 18. Organization Profile & Delivery Offices (Single-Org Multi-Plant Support)
CREATE TABLE IF NOT EXISTS org_profile (
    id                              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    legal_name                      TEXT NOT NULL,
    short_name                      TEXT NOT NULL DEFAULT '',
    default_currency                TEXT NOT NULL DEFAULT 'INR',
    default_fx_usd_inr              NUMERIC(20,6) NOT NULL DEFAULT 95.000000,
    default_fx_eur_inr              NUMERIC(20,6) NOT NULL DEFAULT 100.000000,
    default_cost_of_capital_pct     NUMERIC(20,6) NOT NULL DEFAULT 0.000000,
    default_credit_benchmark_days   INTEGER NOT NULL DEFAULT 30,
    default_payment_terms           TEXT NOT NULL DEFAULT 'Net 30 days',
    default_tax_treatment           TEXT NOT NULL DEFAULT 'GST extra as applicable',
    updated_at                      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Idempotent org_profile FX default columns + pending new vendor approval staging table
ALTER TABLE org_profile
    ADD COLUMN IF NOT EXISTS default_fx_usd_inr NUMERIC(20,6) NOT NULL DEFAULT 95.000000,
    ADD COLUMN IF NOT EXISTS default_fx_eur_inr NUMERIC(20,6) NOT NULL DEFAULT 100.000000;

CREATE TABLE IF NOT EXISTS pending_vendor_approvals (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    rfx_id                  UUID NOT NULL REFERENCES rfx(id) ON DELETE RESTRICT,
    vendor_name             TEXT NOT NULL,
    vendor_email            TEXT NOT NULL DEFAULT '',
    vendor_gstin            TEXT NOT NULL DEFAULT '',
    vendor_city             TEXT NOT NULL DEFAULT '',
    vendor_state            TEXT NOT NULL DEFAULT '',
    contact_name            TEXT NOT NULL DEFAULT '',
    proposed_vendor_code    TEXT NOT NULL DEFAULT '',
    subject                 TEXT NOT NULL DEFAULT '',
    body_text               TEXT NOT NULL DEFAULT '',
    original_filename       TEXT,
    mime_type               TEXT,
    file_sha256             TEXT,
    attachment_blob         BYTEA,
    doc_kind                TEXT NOT NULL DEFAULT 'quote',
    cross_check_jsonb       JSONB NOT NULL DEFAULT '{}'::jsonb,
    status                  TEXT NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'approved_new', 'linked_existing', 'rejected')),
    matched_vendor_id       UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    created_vendor_id       UUID REFERENCES vendors(id) ON DELETE RESTRICT,
    review_note             TEXT NOT NULL DEFAULT '',
    reviewed_by             TEXT,
    reviewed_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at              TIMESTAMPTZ,
    deleted_batch_id        UUID
);
CREATE INDEX IF NOT EXISTS idx_pending_vendor_rfx ON pending_vendor_approvals(rfx_id, status, created_at DESC) WHERE deleted_at IS NULL;

CREATE TABLE IF NOT EXISTS org_offices (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_profile_id      UUID NOT NULL REFERENCES org_profile(id) ON DELETE RESTRICT,
    office_code         TEXT NOT NULL UNIQUE,
    office_name         TEXT NOT NULL,
    address_line        TEXT NOT NULL DEFAULT '',
    city                TEXT NOT NULL,
    state               TEXT NOT NULL,
    country             TEXT NOT NULL DEFAULT 'IN',
    postal_code         TEXT NOT NULL DEFAULT '',
    gstin               TEXT NOT NULL DEFAULT '',
    is_default          BOOLEAN NOT NULL DEFAULT FALSE,
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    deleted_at          TIMESTAMPTZ,
    deleted_batch_id    UUID
);

ALTER TABLE rfx
    ADD COLUMN IF NOT EXISTS delivery_office_id UUID REFERENCES org_offices(id) ON DELETE RESTRICT;

-- Seed default org profile & 4 delivery offices idempotently (only when empty)
INSERT INTO org_profile (legal_name, short_name, default_currency, default_payment_terms, default_tax_treatment)
SELECT 'Sample Company Private Limited', 'Sample Co', 'INR', 'Net 30 days', 'GST 12% extra (HSN applicable)'
WHERE NOT EXISTS (SELECT 1 FROM org_profile);

INSERT INTO org_offices (org_profile_id, office_code, office_name, address_line, city, state, country, postal_code, is_default)
SELECT
    op.id, s.office_code, s.office_name, s.address_line, s.city, s.state, s.country, s.postal_code, s.is_default
FROM (SELECT id FROM org_profile ORDER BY updated_at ASC LIMIT 1) op
CROSS JOIN (VALUES
    ('BLR-01', 'Bangalore HQ & Plant', 'Electronic City Phase 1, Hosur Road', 'Bangalore', 'Karnataka', 'IN', '560100', TRUE),
    ('MYS-01', 'Mysore Plant', 'Hebbal Industrial Area, Outer Ring Road', 'Mysore', 'Karnataka', 'IN', '570016', FALSE),
    ('MUM-01', 'Mumbai Regional Office', 'MIDC Industrial Estate, Andheri East', 'Mumbai', 'Maharashtra', 'IN', '400093', FALSE),
    ('CHN-01', 'Chennai Plant & Warehouse', 'SIPCOT Industrial Park, Oragadam', 'Chennai', 'Tamil Nadu', 'IN', '602105', FALSE)
) AS s(office_code, office_name, address_line, city, state, country, postal_code, is_default)
WHERE NOT EXISTS (SELECT 1 FROM org_offices);

-- 16. Read-Only Analytical Views (exclude soft-deleted RFx and child rows)
CREATE OR REPLACE VIEW v_comparison_grid AS
SELECT
    l.rfx_id,
    l.line_number,
    l.item_code,
    l.description,
    l.ply,
    l.flute_type,
    l.gsm_label,
    l.annual_qty,
    l.nominal_weight_kg,
    v.vendor_code,
    v.name AS vendor_name,
    rv.qualification_status,
    nv.base_unit_inr,
    nv.freight_per_piece_inr,
    nv.landed_ex_tax_inr,
    nv.annual_line_spend_inr,
    nv.freight_basis,
    nv.tax_basis,
    nv.weight_used_kg,
    nv.weight_source,
    nv.status,
    nv.conversion_formula,
    ev.raw_price_str,
    ev.raw_currency,
    ev.raw_unit_basis,
    r.rfx_number,
    nv.toll_duty_per_piece_inr,
    nv.credit_cost_per_piece_inr,
    nv.lead_time_cost_per_piece_inr,
    nv.tco_unit_inr
FROM rfx_line_items l
JOIN rfx r ON r.id = l.rfx_id AND r.deleted_at IS NULL
CROSS JOIN vendors v
JOIN rfx_vendors rv ON rv.rfx_id = l.rfx_id AND rv.vendor_id = v.id AND rv.deleted_at IS NULL
LEFT JOIN normalized_values nv
    ON nv.rfx_id = l.rfx_id AND nv.rfx_line_item_id = l.id AND nv.vendor_id = v.id AND nv.is_current = TRUE AND nv.deleted_at IS NULL
LEFT JOIN extracted_values ev ON ev.id = nv.source_extracted_value_id AND ev.deleted_at IS NULL
WHERE l.deleted_at IS NULL AND v.deleted_at IS NULL;

CREATE OR REPLACE VIEW v_vendor_summary AS
SELECT
    rv.rfx_id,
    v.vendor_code,
    v.name AS vendor_name,
    v.city,
    rv.response_status,
    rv.qualification_status,
    COUNT(nv.id) FILTER (WHERE nv.base_unit_inr IS NOT NULL) AS priced_lines,
    COUNT(nv.id) FILTER (WHERE nv.status = 'missing') AS missing_lines,
    COUNT(nv.id) FILTER (WHERE nv.status = 'ambiguous') AS ambiguous_lines,
    SUM(nv.annual_line_spend_inr) FILTER (WHERE nv.base_unit_inr IS NOT NULL) AS total_base_spend_inr,
    r.rfx_number
FROM rfx_vendors rv
JOIN rfx r ON r.id = rv.rfx_id AND r.deleted_at IS NULL
JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
LEFT JOIN normalized_values nv
    ON nv.rfx_id = rv.rfx_id AND nv.vendor_id = v.id AND nv.is_current = TRUE AND nv.deleted_at IS NULL
WHERE rv.deleted_at IS NULL
GROUP BY rv.rfx_id, r.rfx_number, v.vendor_code, v.name, v.city, rv.response_status, rv.qualification_status;

CREATE OR REPLACE VIEW v_questionnaire_status AS
SELECT
    qr.rfx_id,
    v.vendor_code,
    v.name AS vendor_name,
    qq.q_num,
    qq.category,
    qq.question_text,
    qq.is_mandatory,
    qq.requires_attachment,
    qq.required_cert_type,
    qr.raw_answer,
    qr.normalized_answer,
    qr.proof_status,
    qr.status,
    r.rfx_number
FROM questionnaire_responses qr
JOIN rfx r ON r.id = qr.rfx_id AND r.deleted_at IS NULL
JOIN vendors v ON v.id = qr.vendor_id AND v.deleted_at IS NULL
JOIN questionnaire_questions qq ON qq.id = qr.question_id AND qq.deleted_at IS NULL
WHERE qr.is_active = TRUE AND qr.deleted_at IS NULL;

CREATE OR REPLACE VIEW v_open_issues AS
SELECT
    i.rfx_id,
    i.id AS issue_id,
    v.vendor_code,
    v.name AS vendor_name,
    l.line_number,
    l.item_code,
    i.issue_type,
    i.severity,
    i.title,
    i.description,
    i.inr_impact,
    i.impact_basis,
    i.status,
    r.rfx_number
FROM issues i
JOIN rfx r ON r.id = i.rfx_id AND r.deleted_at IS NULL
LEFT JOIN vendors v ON v.id = i.vendor_id AND v.deleted_at IS NULL
LEFT JOIN rfx_line_items l ON l.id = i.rfx_line_item_id AND l.deleted_at IS NULL
WHERE i.status = 'open' AND i.deleted_at IS NULL;

CREATE OR REPLACE VIEW v_historical_comparison AS
SELECT
    l.rfx_id,
    l.line_number,
    l.item_code,
    l.description,
    l.annual_qty,
    hp.price_inr_per_piece AS last_year_benchmark_inr,
    hp.period_label,
    r.rfx_number
FROM rfx_line_items l
JOIN rfx r ON r.id = l.rfx_id AND r.deleted_at IS NULL
LEFT JOIN historical_prices hp
    ON hp.rfx_id = l.rfx_id AND hp.rfx_line_item_id = l.id AND hp.vendor_id IS NULL AND hp.deleted_at IS NULL
WHERE l.deleted_at IS NULL;

CREATE OR REPLACE VIEW v_header_terms AS
SELECT
    ht.rfx_id,
    v.vendor_code,
    v.name AS vendor_name,
    ht.term_type,
    ht.raw_value,
    ht.structured_jsonb,
    ht.status,
    r.rfx_number
FROM extracted_header_terms ht
JOIN rfx r ON r.id = ht.rfx_id AND r.deleted_at IS NULL
JOIN vendors v ON v.id = ht.vendor_id AND v.deleted_at IS NULL
WHERE ht.is_active = TRUE AND ht.deleted_at IS NULL;

CREATE OR REPLACE VIEW v_vendor_tco_summary AS
SELECT
    rv.rfx_id,
    r.rfx_number,
    v.vendor_code,
    v.name AS vendor_name,
    COALESCE(NULLIF(rv.origin_city, ''), v.origin_city) AS origin_city,
    COALESCE(NULLIF(rv.origin_state, ''), v.origin_state) AS origin_state,
    COALESCE(NULLIF(rv.origin_country, ''), v.origin_country) AS origin_country,
    rv.cross_border_kind,
    COALESCE(NULLIF(rv.shipping_responsibility, 'unknown'), v.shipping_responsibility) AS shipping_responsibility,
    COALESCE(rv.quoted_lead_time_days, v.typical_lead_time_days) AS lead_time_days,
    rv.lead_time_status,
    COALESCE(rv.quoted_credit_days, v.typical_credit_days) AS credit_days,
    rv.credit_status,
    rv.toll_duty_pct,
    rv.toll_duty_fixed_inr,
    rv.toll_duty_status,
    SUM(nv.annual_line_spend_inr) FILTER (WHERE nv.base_unit_inr IS NOT NULL) AS total_base_inr,
    SUM(COALESCE(nv.tco_unit_inr, nv.landed_ex_tax_inr, nv.base_unit_inr) * l.annual_qty)
        FILTER (WHERE nv.base_unit_inr IS NOT NULL) AS total_tco_inr,
    SUM(COALESCE(nv.toll_duty_per_piece_inr, 0) * l.annual_qty)
        FILTER (WHERE nv.base_unit_inr IS NOT NULL) AS total_toll_duty_inr,
    SUM(COALESCE(nv.credit_cost_per_piece_inr, 0) * l.annual_qty)
        FILTER (WHERE nv.base_unit_inr IS NOT NULL) AS total_credit_cost_inr,
    SUM(COALESCE(nv.lead_time_cost_per_piece_inr, 0) * l.annual_qty)
        FILTER (WHERE nv.base_unit_inr IS NOT NULL) AS total_lead_time_cost_inr,
    rv.qualification_status
FROM rfx_vendors rv
JOIN rfx r ON r.id = rv.rfx_id AND r.deleted_at IS NULL
JOIN vendors v ON v.id = rv.vendor_id AND v.deleted_at IS NULL
LEFT JOIN normalized_values nv
    ON nv.rfx_id = rv.rfx_id AND nv.vendor_id = v.id AND nv.is_current = TRUE AND nv.deleted_at IS NULL
LEFT JOIN rfx_line_items l ON l.id = nv.rfx_line_item_id AND l.deleted_at IS NULL
WHERE rv.deleted_at IS NULL
GROUP BY rv.rfx_id, r.rfx_number, v.vendor_code, v.name,
         rv.origin_city, v.origin_city, rv.origin_state, v.origin_state,
         rv.origin_country, v.origin_country, rv.cross_border_kind,
         rv.shipping_responsibility, v.shipping_responsibility,
         rv.quoted_lead_time_days, v.typical_lead_time_days, rv.lead_time_status,
         rv.quoted_credit_days, v.typical_credit_days, rv.credit_status,
         rv.toll_duty_pct, rv.toll_duty_fixed_inr, rv.toll_duty_status,
         rv.qualification_status;

CREATE OR REPLACE VIEW v_vendor_history_ranking AS
SELECT
    v.id AS vendor_id,
    v.vendor_code,
    v.name AS vendor_name,
    COALESCE(NULLIF(v.origin_city, ''), v.city) AS origin_city,
    COALESCE(NULLIF(v.origin_state, ''), v.state) AS origin_state,
    v.origin_country,
    v.default_currency,
    v.shipping_responsibility,
    v.typical_lead_time_days,
    v.typical_credit_days,
    v.typical_tax_basis,
    COUNT(n.id) AS total_notes,
    COUNT(n.id) FILTER (
        WHERE n.structured_traits_jsonb ? 'score_signal'
          AND (n.structured_traits_jsonb->>'score_signal') ~ '^-?[0-2]$'
    ) AS scored_notes,
    ROUND(
        AVG(
            CASE
                WHEN n.structured_traits_jsonb ? 'score_signal'
                 AND (n.structured_traits_jsonb->>'score_signal') ~ '^-?[0-2]$'
                THEN (n.structured_traits_jsonb->>'score_signal')::NUMERIC
                ELSE NULL
            END
        ),
        2
    ) AS overall_avg_score,
    COUNT(n.id) FILTER (WHERE n.structured_traits_jsonb->>'sentiment' = 'positive') AS positive_notes,
    COUNT(n.id) FILTER (WHERE n.structured_traits_jsonb->>'sentiment' = 'mixed') AS mixed_notes,
    COUNT(n.id) FILTER (WHERE n.structured_traits_jsonb->>'sentiment' = 'negative') AS negative_notes,
    CASE
        WHEN COUNT(n.id) FILTER (
            WHERE n.structured_traits_jsonb ? 'score_signal'
              AND (n.structured_traits_jsonb->>'score_signal') ~ '^-?[0-2]$'
        ) = 0 THEN 'Insufficient Data'
        WHEN AVG(
            CASE
                WHEN n.structured_traits_jsonb ? 'score_signal'
                 AND (n.structured_traits_jsonb->>'score_signal') ~ '^-?[0-2]$'
                THEN (n.structured_traits_jsonb->>'score_signal')::NUMERIC
                ELSE NULL
            END
        ) >= 0.80 THEN 'Preferred'
        WHEN AVG(
            CASE
                WHEN n.structured_traits_jsonb ? 'score_signal'
                 AND (n.structured_traits_jsonb->>'score_signal') ~ '^-?[0-2]$'
                THEN (n.structured_traits_jsonb->>'score_signal')::NUMERIC
                ELSE NULL
            END
        ) >= 0.00 THEN 'Conditional'
        WHEN AVG(
            CASE
                WHEN n.structured_traits_jsonb ? 'score_signal'
                 AND (n.structured_traits_jsonb->>'score_signal') ~ '^-?[0-2]$'
                THEN (n.structured_traits_jsonb->>'score_signal')::NUMERIC
                ELSE NULL
            END
        ) >= -0.75 THEN 'Watch'
        ELSE 'High Risk'
    END AS tier,
    MAX(n.created_at) AS latest_note_at
FROM vendors v
LEFT JOIN vendor_feedback_notes n
    ON n.vendor_id = v.id
   AND n.status = 'active'
   AND n.deleted_at IS NULL
WHERE v.deleted_at IS NULL
GROUP BY v.id, v.vendor_code, v.name, v.origin_city, v.city, v.origin_state, v.state,
         v.origin_country, v.default_currency, v.shipping_responsibility,
         v.typical_lead_time_days, v.typical_credit_days, v.typical_tax_basis;
