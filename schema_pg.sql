-- C-Call IVR schema (PostgreSQL)
-- Used when DATABASE_URL is set (Docker/PostgreSQL mode).

CREATE TABLE IF NOT EXISTS app_settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS flows (
    id            SERIAL PRIMARY KEY,
    name          TEXT NOT NULL,
    description   TEXT NOT NULL DEFAULT '',
    root_node_id  INTEGER,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS flow_nodes (
    id                      SERIAL PRIMARY KEY,
    flow_id                 INTEGER NOT NULL REFERENCES flows(id) ON DELETE CASCADE,
    name                    TEXT NOT NULL,
    node_type               TEXT NOT NULL DEFAULT 'menu',
    prompt_text             TEXT NOT NULL DEFAULT '',
    prompt_audio            TEXT NOT NULL DEFAULT '',
    prompt_lang             TEXT NOT NULL DEFAULT 'bn',
    transfer_number         TEXT NOT NULL DEFAULT '',
    gather_timeout_seconds  INTEGER NOT NULL DEFAULT 8,
    max_retries             INTEGER NOT NULL DEFAULT 2,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS flow_transitions (
    id            SERIAL PRIMARY KEY,
    node_id       INTEGER NOT NULL REFERENCES flow_nodes(id) ON DELETE CASCADE,
    digit         TEXT NOT NULL,
    next_node_id  INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    label         TEXT NOT NULL DEFAULT '',
    UNIQUE (node_id, digit)
);

ALTER TABLE flows
    ADD CONSTRAINT flows_root_fk
    FOREIGN KEY (root_node_id) REFERENCES flow_nodes(id) ON DELETE SET NULL
    NOT VALID;

CREATE TABLE IF NOT EXISTS contacts (
    id          SERIAL PRIMARY KEY,
    number      TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL DEFAULT '',
    tags        TEXT NOT NULL DEFAULT '',
    notes       TEXT NOT NULL DEFAULT '',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS calls (
    id                SERIAL PRIMARY KEY,
    contact_id        INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    flow_id           INTEGER REFERENCES flows(id) ON DELETE SET NULL,
    number            TEXT NOT NULL,
    direction         TEXT NOT NULL DEFAULT 'outbound',
    status            TEXT NOT NULL DEFAULT 'initiated',
    sip_final_status  TEXT NOT NULL DEFAULT '',
    ring_seconds      INTEGER NOT NULL DEFAULT 0,
    talk_seconds      INTEGER NOT NULL DEFAULT 0,
    total_seconds     INTEGER NOT NULL DEFAULT 0,
    digits_pressed    INTEGER NOT NULL DEFAULT 0,
    drop_node_id      INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    last_node_id      INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    reached_terminal  BOOLEAN NOT NULL DEFAULT FALSE,
    recording_path    TEXT NOT NULL DEFAULT '',
    attempt_no        INTEGER NOT NULL DEFAULT 1,
    error             TEXT NOT NULL DEFAULT '',
    started_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    answered_at       TIMESTAMPTZ,
    ended_at          TIMESTAMPTZ,
    call_type         TEXT NOT NULL DEFAULT 'ivr',
    audio_mode        TEXT NOT NULL DEFAULT '',
    repeat_count      INTEGER NOT NULL DEFAULT 1,
    audio_name        TEXT NOT NULL DEFAULT '',
    message           TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS calls_number_idx  ON calls (number);
CREATE INDEX IF NOT EXISTS calls_contact_idx ON calls (contact_id);
CREATE INDEX IF NOT EXISTS calls_started_idx ON calls (started_at DESC);

CREATE TABLE IF NOT EXISTS call_events (
    id            BIGSERIAL PRIMARY KEY,
    call_id       INTEGER NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    seq           INTEGER NOT NULL,
    event_type    TEXT NOT NULL,
    node_id       INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    digit         TEXT NOT NULL DEFAULT '',
    response_ms   INTEGER NOT NULL DEFAULT 0,
    detail        TEXT NOT NULL DEFAULT '',
    at_offset_ms  INTEGER NOT NULL DEFAULT 0,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS call_events_call_idx ON call_events (call_id, seq);

CREATE TABLE IF NOT EXISTS cdr_records (
    id                SERIAL PRIMARY KEY,
    number            TEXT NOT NULL,
    status            TEXT NOT NULL DEFAULT '',
    duration_seconds  INTEGER NOT NULL DEFAULT 0,
    cost              TEXT NOT NULL DEFAULT '',
    source            TEXT NOT NULL DEFAULT 'manual',
    cdr_date          TIMESTAMPTZ,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS kb_documents (
    id           SERIAL PRIMARY KEY,
    kb           TEXT NOT NULL DEFAULT 'default',
    title        TEXT NOT NULL,
    source       TEXT NOT NULL DEFAULT 'text',
    chars        INTEGER NOT NULL DEFAULT 0,
    chunk_count  INTEGER NOT NULL DEFAULT 0,
    embed_model  TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS kb_chunks (
    id         SERIAL PRIMARY KEY,
    doc_id     INTEGER NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
    kb         TEXT NOT NULL DEFAULT 'default',
    seq        INTEGER NOT NULL DEFAULT 0,
    text       TEXT NOT NULL,
    embedding  BYTEA
);

CREATE INDEX IF NOT EXISTS kb_chunks_kb_idx ON kb_chunks (kb);

CREATE TABLE IF NOT EXISTS doctors (
    id             SERIAL PRIMARY KEY,
    business       TEXT NOT NULL DEFAULT 'default',
    name           TEXT NOT NULL,
    department     TEXT NOT NULL DEFAULT '',
    expertise      TEXT NOT NULL DEFAULT '',
    qualification  TEXT NOT NULL DEFAULT '',
    fee            INTEGER NOT NULL DEFAULT 0,
    slot_minutes   INTEGER NOT NULL DEFAULT 15,
    schedule       TEXT NOT NULL DEFAULT '',
    leave_dates    TEXT NOT NULL DEFAULT '',
    active         INTEGER NOT NULL DEFAULT 1,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS appointments (
    id             SERIAL PRIMARY KEY,
    business       TEXT NOT NULL DEFAULT 'default',
    doctor_id      INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    appt_date      TEXT NOT NULL,
    start_time     TEXT NOT NULL,
    patient_name   TEXT NOT NULL DEFAULT '',
    patient_phone  TEXT NOT NULL DEFAULT '',
    status         TEXT NOT NULL DEFAULT 'booked',
    hold_expires   TEXT,
    hold_ref       TEXT NOT NULL DEFAULT '',
    source         TEXT NOT NULL DEFAULT 'call',
    call_id        INTEGER,
    notes          TEXT NOT NULL DEFAULT '',
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE UNIQUE INDEX IF NOT EXISTS ux_appointments_slot ON appointments (doctor_id, appt_date, start_time)
    WHERE status IN ('held', 'booked');
CREATE INDEX IF NOT EXISTS appointments_date_idx ON appointments (business, appt_date);
CREATE INDEX IF NOT EXISTS appointments_phone_idx ON appointments (patient_phone);

CREATE TABLE IF NOT EXISTS re_leads (
    id SERIAL PRIMARY KEY,
    business TEXT NOT NULL DEFAULT 'default',
    phone TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    interest TEXT NOT NULL DEFAULT '',
    project TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    size TEXT NOT NULL DEFAULT '',
    budget TEXT NOT NULL DEFAULT '',
    payment TEXT NOT NULL DEFAULT '',
    purpose TEXT NOT NULL DEFAULT '',
    timeline TEXT NOT NULL DEFAULT '',
    temperature TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'new',
    call_id INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS re_leads_phone_idx ON re_leads (business, phone);

CREATE TABLE IF NOT EXISTS re_callbacks (
    id SERIAL PRIMARY KEY,
    business TEXT NOT NULL DEFAULT 'default',
    lead_id INTEGER,
    call_id INTEGER,
    phone TEXT NOT NULL DEFAULT '',
    name TEXT NOT NULL DEFAULT '',
    project TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL DEFAULT '',
    customer_offer TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    due_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    done_at TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS re_callbacks_status_idx ON re_callbacks (business, status);

CREATE TABLE IF NOT EXISTS re_projects (
    id SERIAL PRIMARY KEY,
    business TEXT NOT NULL DEFAULT 'default',
    name_en TEXT NOT NULL DEFAULT '',
    name_bn TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'flat',
    location TEXT NOT NULL DEFAULT '',
    details TEXT NOT NULL DEFAULT '',
    offer_bn TEXT NOT NULL DEFAULT '',
    offer_en TEXT NOT NULL DEFAULT '',
    booking_money INTEGER NOT NULL DEFAULT 0,
    down_pct REAL NOT NULL DEFAULT 0,
    terms TEXT NOT NULL DEFAULT '',
    one_time_pct REAL NOT NULL DEFAULT 0,
    note_bn TEXT NOT NULL DEFAULT '',
    note_en TEXT NOT NULL DEFAULT '',
    units TEXT NOT NULL DEFAULT '[]',
    active INTEGER NOT NULL DEFAULT 1,
    synced_at TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS re_projects_business_idx ON re_projects (business);
