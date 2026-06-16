CREATE TABLE tenant (
    id UUID PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE facility (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    name TEXT NOT NULL,
    facility_code TEXT NOT NULL UNIQUE,
    timezone TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    address_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE operator_group (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    name TEXT NOT NULL,
    routing_strategy TEXT NOT NULL DEFAULT 'resolve_then_bind_facility',
    default_persona_mode TEXT NOT NULL DEFAULT 'sticky_operator_persona',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE operator_group_facility (
    operator_group_id UUID NOT NULL REFERENCES operator_group(id) ON DELETE CASCADE,
    facility_id UUID NOT NULL REFERENCES facility(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    PRIMARY KEY (operator_group_id, facility_id)
);

CREATE TABLE phone_number (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    e164_number TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL,
    routing_mode TEXT NOT NULL CHECK (routing_mode IN ('facility', 'operator_group')),
    facility_id UUID NULL REFERENCES facility(id),
    operator_group_id UUID NULL REFERENCES operator_group(id),
    status TEXT NOT NULL DEFAULT 'active',
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT phone_number_routing_target_chk CHECK (
        (facility_id IS NOT NULL AND operator_group_id IS NULL)
        OR
        (facility_id IS NULL AND operator_group_id IS NOT NULL)
    )
);

CREATE TABLE routing_profile (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NULL REFERENCES facility(id),
    operator_group_id UUID NULL REFERENCES operator_group(id),
    version INTEGER NOT NULL,
    profile_json JSONB NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT routing_profile_target_chk CHECK (
        (facility_id IS NOT NULL AND operator_group_id IS NULL)
        OR
        (facility_id IS NULL AND operator_group_id IS NOT NULL)
    )
);

CREATE TABLE agent_profile (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NULL REFERENCES facility(id),
    operator_group_id UUID NULL REFERENCES operator_group(id),
    display_name TEXT NOT NULL,
    system_prompt TEXT NOT NULL,
    greeting_prompt TEXT NOT NULL,
    language_code TEXT NOT NULL DEFAULT 'en-US',
    prompt_version INTEGER NOT NULL DEFAULT 1,
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT agent_profile_target_chk CHECK (
        (facility_id IS NOT NULL AND operator_group_id IS NULL)
        OR
        (facility_id IS NULL AND operator_group_id IS NOT NULL)
    )
);

CREATE TABLE voice_profile (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NULL REFERENCES facility(id),
    operator_group_id UUID NULL REFERENCES operator_group(id),
    tts_provider TEXT NOT NULL,
    voice_id TEXT NOT NULL,
    style_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT voice_profile_target_chk CHECK (
        (facility_id IS NOT NULL AND operator_group_id IS NULL)
        OR
        (facility_id IS NULL AND operator_group_id IS NOT NULL)
    )
);

CREATE TABLE policy_pack (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    name TEXT NOT NULL,
    version INTEGER NOT NULL,
    mode TEXT NOT NULL DEFAULT 'standard',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_by TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (facility_id, version)
);

CREATE TABLE policy_rule (
    id UUID PRIMARY KEY,
    policy_pack_id UUID NOT NULL REFERENCES policy_pack(id) ON DELETE CASCADE,
    rule_type TEXT NOT NULL,
    rule_key TEXT NOT NULL,
    rule_json JSONB NOT NULL,
    priority INTEGER NOT NULL DEFAULT 100,
    enabled BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE knowledge_source (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    source_type TEXT NOT NULL,
    source_uri TEXT NOT NULL,
    checksum TEXT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    status TEXT NOT NULL DEFAULT 'active',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE knowledge_index (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    scope TEXT NOT NULL CHECK (scope IN ('facility', 'tenant', 'global')),
    version INTEGER NOT NULL,
    provider TEXT NOT NULL DEFAULT 'lightrag',
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (facility_id, scope, version)
);

CREATE TABLE live_data_connector (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    connector_type TEXT NOT NULL,
    provider_name TEXT NOT NULL,
    config_json JSONB NOT NULL,
    secrets_ref TEXT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE caller_identity (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    normalized_phone TEXT NOT NULL,
    default_facility_id UUID NULL REFERENCES facility(id),
    profile_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE call_session (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    phone_number_id UUID NOT NULL REFERENCES phone_number(id),
    operator_group_id UUID NULL REFERENCES operator_group(id),
    initial_facility_id UUID NULL REFERENCES facility(id),
    resolved_facility_id UUID NULL REFERENCES facility(id),
    caller_identity_id UUID NULL REFERENCES caller_identity(id),
    caller_phone TEXT NOT NULL,
    session_status TEXT NOT NULL DEFAULT 'initiated',
    outcome_code TEXT NULL,
    policy_pack_version INTEGER NULL,
    prompt_version INTEGER NULL,
    knowledge_index_version INTEGER NULL,
    recording_uri TEXT NULL,
    transcript_uri TEXT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    ended_at TIMESTAMPTZ NULL
);

CREATE TABLE booking_reference (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    call_session_id UUID NOT NULL REFERENCES call_session(id) ON DELETE CASCADE,
    external_booking_id TEXT NOT NULL,
    player_phone TEXT NULL,
    player_last_name TEXT NULL,
    tee_time_at TIMESTAMPTZ NULL,
    status TEXT NULL,
    snapshot_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE tool_action (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NULL REFERENCES facility(id),
    call_session_id UUID NOT NULL REFERENCES call_session(id) ON DELETE CASCADE,
    booking_reference_id UUID NULL REFERENCES booking_reference(id),
    action_type TEXT NOT NULL,
    action_status TEXT NOT NULL,
    policy_decision_code TEXT NULL,
    request_json JSONB NOT NULL,
    response_json JSONB NULL,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    completed_at TIMESTAMPTZ NULL
);

CREATE TABLE refund_request (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    call_session_id UUID NOT NULL REFERENCES call_session(id) ON DELETE CASCADE,
    booking_reference_id UUID NULL REFERENCES booking_reference(id),
    requested_by TEXT NOT NULL DEFAULT 'voice_agent',
    refund_mode TEXT NOT NULL CHECK (refund_mode IN ('queue', 'automatic')),
    requested_amount NUMERIC(10, 2) NOT NULL DEFAULT 0,
    approved_amount NUMERIC(10, 2) NULL,
    refund_percent NUMERIC(5, 2) NULL,
    status TEXT NOT NULL,
    reason_code TEXT NULL,
    metadata_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE recording_policy (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    recording_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    transcript_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    redaction_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    export_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    access_policy_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE retention_policy (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NOT NULL REFERENCES facility(id),
    recording_retention_days INTEGER NOT NULL DEFAULT 30,
    transcript_retention_days INTEGER NOT NULL DEFAULT 30,
    audit_retention_days INTEGER NOT NULL DEFAULT 365,
    deletion_mode TEXT NOT NULL DEFAULT 'scheduled',
    export_policy_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE audit_event (
    id UUID PRIMARY KEY,
    tenant_id UUID NOT NULL REFERENCES tenant(id),
    facility_id UUID NULL REFERENCES facility(id),
    actor_type TEXT NOT NULL,
    actor_id TEXT NULL,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    event_json JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_phone_number_e164 ON phone_number (e164_number);
CREATE INDEX idx_facility_tenant_status ON facility (tenant_id, status);
CREATE INDEX idx_call_session_started_at ON call_session (started_at);
CREATE INDEX idx_call_session_facility_started_at ON call_session (resolved_facility_id, started_at);
CREATE INDEX idx_booking_reference_external_booking_id ON booking_reference (external_booking_id);
CREATE INDEX idx_refund_request_status_created_at ON refund_request (status, created_at);
CREATE INDEX idx_audit_event_target_created_at ON audit_event (target_type, target_id, created_at);
