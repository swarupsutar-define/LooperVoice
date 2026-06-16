# Integrations Workstreams

This document defines the implementation work needed to move the Club Caddie voice platform from prototype to production.

## 1. Telephony

### Phase 1

- provision or port tenant phone numbers into Telnyx
- support forwarded numbers where porting is not immediately available
- map each DID to exactly one `facility` or `operator_group`
- store provider metadata such as `connection_id`, `stream_id`, and `call_control_id`
- expose region-specific Pipecat WebSocket endpoints

### Required deliverables

- number onboarding workflow
- DID inventory and status tracking
- inbound webhook and WebSocket validation
- basic failover playbook for telephony outage

## 2. Session Orchestrator

Responsibilities:

- resolve inbound number to tenant and facility scope
- load active prompt, voice, policy, and knowledge versions
- create `call_session`
- attach routing metadata for auditability
- expose one low-latency API for the Pipecat bot

### Required deliverables

- `POST /v1/session/resolve-telephony`
- `POST /v1/session/resolve-operator-facility`
- session cache strategy
- idempotency and retry rules

## 3. LightRAG Knowledge Service

Responsibilities:

- ingest facility-authored content
- maintain facility-scoped indexes
- version active indexes
- return citations and chunk metadata

### Required deliverables

- source ingest pipeline for documents and URLs
- facility-level activation/deactivation controls
- index rebuild workflow
- retrieval API with citation payloads
- quality review process for bad or outdated content

## 4. Club Caddie Operational Connectors

Responsibilities:

- live availability lookup
- pricing lookup
- booking create, confirm, modify, cancel
- refund queueing and eventual refund execution
- facility status and weather messaging where applicable

### Required deliverables

- provider abstraction interfaces
- timeout and retry policy
- facility credential mapping
- sandbox/test environment strategy
- consistent error codes that the bot can translate into caller-safe language

## 5. Policy Engine

Responsibilities:

- evaluate true/false capability flags
- enforce constraints such as booking windows and cutoff times
- compute refund ladders and queue vs auto behavior
- determine after-hours routing, transfer, voicemail, and callback permissions

### Required deliverables

- policy pack schema
- deterministic evaluation engine
- human-readable decision codes
- policy simulation tooling for admins
- immutable policy version history

## 6. Storage and Compliance

Responsibilities:

- store recordings, transcripts, summaries, and audit events
- enforce facility-specific retention periods
- support export and deletion controls

### Required deliverables

- object storage bucket layout
- transcript and recording URI strategy
- scheduled retention jobs
- access model for facility managers and Club Caddie admins

## 7. Admin and Configuration UX

Responsibilities:

- configure facilities and operator groups
- manage prompts, voices, policies, routing, and retention
- ingest and review knowledge sources
- inspect call outcomes and QA data

### Required deliverables

- facility onboarding flow
- policy editor with validation
- prompt and voice versioning UI
- queue views for refunds and callbacks
- analytics dashboard

## 8. Analytics and QA

Track at minimum:

- answer rate
- transfer rate
- containment rate
- booking conversion rate
- cancellation completion rate
- refund queue rate
- average latency by STT, LLM, and TTS stage
- cost per call
- top failure modes by facility

## 9. Recommended Build Order

1. Telephony DID routing and session resolution.
2. Policy engine with booking and cancellation guardrails.
3. Live booking lookup and create flows.
4. LightRAG retrieval with citations.
5. Modify and cancel flows with refund queueing.
6. Admin tooling, analytics, and operator-group expansion.
