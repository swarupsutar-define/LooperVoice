# Database Schema Specification

This document defines the draft relational model for the Club Caddie voice platform.

The reference SQL lives in [docs/db/schema.sql](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/db/schema.sql).

## Goals

- represent tenants, facilities, and operator groups cleanly
- support facility-scoped policies and knowledge
- capture telephony routing and session resolution
- preserve auditability for operational actions
- support staged or automatic refund flows

## Recommended Database

Use PostgreSQL for transactional records and JSON support.

## Core Tables

### `tenant`

Commercial customer account.

### `facility`

Operational golf course or club. All actions eventually resolve here.

### `operator_group`

Multi-course contact-center grouping used for shared inbound numbers.

### `operator_group_facility`

Join table defining which facilities belong to an operator group.

### `phone_number`

Inbound DID mapping for routing. Each number points to either a facility or operator group.

### `routing_profile`

JSON-backed operational routing rules for a facility or operator group.

### `agent_profile`

Prompt and runtime behavior for the voice agent.

### `voice_profile`

TTS provider, voice ID, and style metadata.

### `policy_pack`

Versioned facility policy definitions.

### `policy_rule`

Individual rules stored with machine-readable payloads.

### `knowledge_source`

Facility source documents, websites, imports, and ingestion targets.

### `knowledge_index`

Versioned LightRAG index metadata and retrieval scopes.

### `live_data_connector`

Connection config for Club Caddie APIs and future provider abstractions.

### `call_session`

Top-level record for every call or live interaction.

### `caller_identity`

Normalized identity and verification state for a caller during or across sessions.

### `booking_reference`

Internal representation of a booking that was discussed or acted on during a session.

### `tool_action`

Every attempted or completed operational tool call.

### `refund_request`

Queue-backed or auto-executed refund workflow record.

### `recording_policy`

Per-facility recording and transcript enablement.

### `retention_policy`

Per-facility retention windows and deletion/export controls.

### `audit_event`

Admin and operational audit log.

## Important Constraints

- `phone_number` must reference exactly one of `facility_id` or `operator_group_id`
- `call_session.resolved_facility_id` is required before booking, modify, cancel, or refund actions execute
- `policy_pack` should be versioned and immutable after activation
- `tool_action` rows should always capture input payload, output payload, status, and policy decision code

## Suggested Indexes

- `phone_number(e164_number)`
- `facility(tenant_id, status)`
- `call_session(started_at)`
- `call_session(resolved_facility_id, started_at)`
- `booking_reference(external_booking_id)`
- `refund_request(status, created_at)`
- `audit_event(target_type, target_id, created_at)`

## Suggested Enumerations

- `routing_mode`: `facility`, `operator_group`
- `session_status`: `initiated`, `active`, `transferred`, `completed`, `failed`
- `refund_mode`: `queue`, `automatic`
- `refund_status`: `pending_review`, `approved`, `denied`, `executed`, `failed`
- `tool_action_status`: `requested`, `approved`, `denied`, `completed`, `failed`
- `knowledge_scope`: `facility`, `tenant`, `global`
