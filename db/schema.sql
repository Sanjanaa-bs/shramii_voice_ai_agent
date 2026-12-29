-- Shramii Voice AI Agent - PostgreSQL Schema
-- Stores structured operational data that needs strict integrity (no double booking).

CREATE TABLE IF NOT EXISTS customers (
    customer_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    address TEXT NOT NULL,
    landmark TEXT,
    preferred_language TEXT NOT NULL DEFAULT 'mixed'
        CHECK (preferred_language IN ('hi', 'en', 'mixed')),
    do_not_call BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS technicians (
    technician_id SERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    specialty TEXT NOT NULL,
    phone TEXT NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE IF NOT EXISTS visits (
    visit_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    visit_date DATE NOT NULL,
    scheduled_slot TEXT NOT NULL
        CHECK (scheduled_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    appliance TEXT NOT NULL,
    problem TEXT,
    landmark TEXT,
    status TEXT NOT NULL DEFAULT 'scheduled'
        CHECK (status IN ('scheduled', 'confirmed', 'rescheduled', 'cancelled', 'pending_human')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS waiting_list (
    waiting_id SERIAL PRIMARY KEY,
    customer_id INT NOT NULL REFERENCES customers(customer_id) ON DELETE CASCADE,
    appliance TEXT NOT NULL,
    problem TEXT,
    preferred_slot TEXT NOT NULL
        CHECK (preferred_slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    status TEXT NOT NULL DEFAULT 'waiting'
        CHECK (status IN ('waiting', 'assigned', 'cancelled')),
    assigned_visit_id INT REFERENCES visits(visit_id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS call_responses (
    response_id SERIAL PRIMARY KEY,
    visit_id INT NOT NULL REFERENCES visits(visit_id) ON DELETE CASCADE,
    attempt_number INT NOT NULL CHECK (attempt_number >= 1),
    raw_input TEXT,
    response_type TEXT NOT NULL
        CHECK (response_type IN (
            'confirm', 'cancel', 'reschedule',
            'wrong_key', 'no_answer', 'skipped_dnc', 'text_reply'
        )),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Final technician schedule for tomorrow.
-- Double-booking prevention is enforced directly by PostgreSQL:
--   1) UNIQUE (technician_id, visit_date, slot): one visit per technician per slot.
--   2) UNIQUE (visit_id): a visit cannot be placed in two slots at once.
CREATE TABLE IF NOT EXISTS schedule (
    schedule_id SERIAL PRIMARY KEY,
    visit_id INT NOT NULL UNIQUE REFERENCES visits(visit_id) ON DELETE CASCADE,
    technician_id INT NOT NULL REFERENCES technicians(technician_id) ON DELETE RESTRICT,
    visit_date DATE NOT NULL,
    slot TEXT NOT NULL
        CHECK (slot IN ('09:00-11:00', '11:00-13:00', '14:00-16:00', '16:00-18:00')),
    status TEXT NOT NULL DEFAULT 'held'
        CHECK (status IN ('held', 'confirmed', 'rescheduled', 'pending_human', 'promoted')),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (technician_id, visit_date, slot)
);

