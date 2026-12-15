-- E:\c-call-ivr\schema.sql
-- Unified SQLite schema for C-Call and IVR Calling

-- 1. App settings (SIP Credentials, Dial Format, CDR setup)
CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. IVR Flow headers
CREATE TABLE IF NOT EXISTS flows (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    root_node_id INTEGER,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. Individual flow nodes (steps)
CREATE TABLE IF NOT EXISTS flow_nodes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    flow_id INTEGER NOT NULL REFERENCES flows(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    node_type TEXT NOT NULL DEFAULT 'menu', -- menu | message | hangup | transfer
    prompt_text TEXT NOT NULL DEFAULT '', -- spoken via TTS if no audio file
    prompt_audio TEXT NOT NULL DEFAULT '', -- converted .ulaw file basename (optional)
    prompt_lang TEXT NOT NULL DEFAULT 'bn',
    transfer_number TEXT NOT NULL DEFAULT '',
    gather_timeout_seconds INTEGER NOT NULL DEFAULT 8,
    max_retries INTEGER NOT NULL DEFAULT 2,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 4. transitions between nodes (keypress mapping)
CREATE TABLE IF NOT EXISTS flow_transitions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_id INTEGER NOT NULL REFERENCES flow_nodes(id) ON DELETE CASCADE,
    digit TEXT NOT NULL, -- '0'-'9', '*', '#'
    next_node_id INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    label TEXT NOT NULL DEFAULT '',
    UNIQUE (node_id, digit)
);

-- 5. Contacts / customers database
CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE, -- normalized E.164
    name TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 6. Log of call attempts (Direct calls and IVR calls combined)
CREATE TABLE IF NOT EXISTS calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    contact_id INTEGER REFERENCES contacts(id) ON DELETE SET NULL,
    flow_id INTEGER REFERENCES flows(id) ON DELETE SET NULL, -- Nullable for direct calls
    number TEXT NOT NULL,
    direction TEXT NOT NULL DEFAULT 'outbound',
    status TEXT NOT NULL DEFAULT 'initiated', -- initiated | ringing | answered | completed | busy | no_answer | failed | canceled
    sip_final_status TEXT NOT NULL DEFAULT '',
    ring_seconds INTEGER NOT NULL DEFAULT 0,
    talk_seconds INTEGER NOT NULL DEFAULT 0,
    total_seconds INTEGER NOT NULL DEFAULT 0,
    digits_pressed INTEGER NOT NULL DEFAULT 0,
    drop_node_id INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    last_node_id INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    reached_terminal INTEGER NOT NULL DEFAULT 0, -- 0 = false, 1 = true
    recording_path TEXT NOT NULL DEFAULT '',
    attempt_no INTEGER NOT NULL DEFAULT 1,
    error TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    answered_at TEXT,
    ended_at TEXT,
    call_type TEXT NOT NULL DEFAULT 'ivr', -- ivr | direct
    audio_mode TEXT NOT NULL DEFAULT '', -- tts | upload (for direct calls)
    repeat_count INTEGER NOT NULL DEFAULT 1, -- for direct calls
    audio_name TEXT NOT NULL DEFAULT '', -- converted .ulaw basename (for direct calls)
    message TEXT NOT NULL DEFAULT '' -- TTS raw message (for direct calls)
);

CREATE INDEX IF NOT EXISTS idx_calls_number ON calls (number);
CREATE INDEX IF NOT EXISTS idx_calls_contact ON calls (contact_id);
CREATE INDEX IF NOT EXISTS idx_calls_started ON calls (started_at DESC);

-- 7. Log of individual customer events during an IVR call
CREATE TABLE IF NOT EXISTS call_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    call_id INTEGER NOT NULL REFERENCES calls(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    event_type TEXT NOT NULL,
    node_id INTEGER REFERENCES flow_nodes(id) ON DELETE SET NULL,
    digit TEXT NOT NULL DEFAULT '',
    response_ms INTEGER NOT NULL DEFAULT 0,
    detail TEXT NOT NULL DEFAULT '',
    at_offset_ms INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_call_events_call ON call_events (call_id, seq);

-- 8. CDR (Call Detail Record) log imported/fetched from SIP provider
CREATE TABLE IF NOT EXISTS cdr_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '',
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    cost TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'manual',
    cdr_date TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 9. Knowledge base for the AI agent (RAG): documents and their searchable chunks
CREATE TABLE IF NOT EXISTS kb_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kb TEXT NOT NULL DEFAULT 'default',
    title TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'text',
    chars INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    embed_model TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS kb_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id INTEGER NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
    kb TEXT NOT NULL DEFAULT 'default',
    seq INTEGER NOT NULL DEFAULT 0,
    text TEXT NOT NULL,
    embedding BLOB
);

CREATE INDEX IF NOT EXISTS idx_kb_chunks_kb ON kb_chunks (kb);

-- 10. Appointment booking: doctors (with weekly schedule) and appointments
CREATE TABLE IF NOT EXISTS doctors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    business TEXT NOT NULL DEFAULT 'default',
    name TEXT NOT NULL,
    department TEXT NOT NULL DEFAULT '',
    expertise TEXT NOT NULL DEFAULT '',
    qualification TEXT NOT NULL DEFAULT '',
    fee INTEGER NOT NULL DEFAULT 0,
    slot_minutes INTEGER NOT NULL DEFAULT 15,
    schedule TEXT NOT NULL DEFAULT '',
    leave_dates TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    business TEXT NOT NULL DEFAULT 'default',
    doctor_id INTEGER NOT NULL REFERENCES doctors(id) ON DELETE CASCADE,
    appt_date TEXT NOT NULL,
    start_time TEXT NOT NULL,
    patient_name TEXT NOT NULL DEFAULT '',
    patient_phone TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'booked',
    hold_expires TEXT,
    hold_ref TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'call',
    call_id INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- One active (held or booked) appointment per doctor per slot: the database itself prevents double booking.
CREATE UNIQUE INDEX IF NOT EXISTS ux_appointments_slot ON appointments (doctor_id, appt_date, start_time)
    WHERE status IN ('held', 'booked');
CREATE INDEX IF NOT EXISTS idx_appointments_date ON appointments (business, appt_date);
CREATE INDEX IF NOT EXISTS idx_appointments_phone ON appointments (patient_phone);

-- Real estate sales calls: what each customer wants, and the callbacks promised to them
CREATE TABLE IF NOT EXISTS re_leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_re_leads_phone ON re_leads (business, phone);

CREATE TABLE IF NOT EXISTS re_callbacks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_re_callbacks_status ON re_callbacks (business, status);

-- Real estate projects edited in the app; each save rebuilds that project's knowledge documents and unit list
CREATE TABLE IF NOT EXISTS re_projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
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
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_re_projects_business ON re_projects (business);
