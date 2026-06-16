# Club Caddie Product Decisions

This document captures confirmed product decisions from stakeholder Q&A and should be treated as the current source of truth for platform scoping.

## Confirmed Decisions

### 1. Tenancy and multi-facility customers

A `tenant` can own multiple `facility` records.

When a customer has multiple facilities sharing a central inbound number, that number should be configured as a `multi_course_operator` pattern, represented in the data model as an `operator_group` routing target.

In that model:

- the inbound phone number maps to the `operator_group`
- the call may begin unresolved across multiple facilities
- the runtime must resolve to one `facility_id` before any booking, modify, cancel, pricing, or refund action

### 2. Phase 1 caller intents

Phase 1 should support:

- informational facility questions answered from LightRAG
- new booking creation
- booking confirmation by caller phone number
- booking modification
- booking cancellation

Phase 1 does not assume payment collection by voice.

### 3. Operational system of record

The system of record for bookings and tee sheets is Club Caddie's own APIs.

However, the service layer should remain provider-agnostic so the runtime is not permanently coupled to one internal POS or booking implementation.

### 4. Refund behavior

Default behavior:

- the agent creates or updates a refund review queue item

Optional behavior:

- a facility policy setting may allow an AI-assisted refund to complete automatically
- otherwise the refund remains staged for human approval or denial
- auto-refunds must still honor deterministic conditions such as hours-before-booking thresholds

Example ladder:

- `>=72h`: `100%`
- `>=48h`: `50%`
- `<24h`: `0%`

### 5. Policy management

Policy packs must be editable through a non-technical admin UI and persisted to application tables with versioning and audit history.

Facilities and authorized admins should be able to adjust configurable routing, policy, voice, prompt, and after-hours settings through the product UI.

### 6. Voice and branding

Facilities require distinct:

- voices
- greetings
- escalation scripts
- prompt customizations

For `operator_group` or multi-course contact-center numbers, use a single shared operator persona in the current design.

Future persona switching should be handled through a documented `persona_transition_mode` rather than by changing the current phase-1 runtime behavior.

### 7. After-hours behavior

After-hours behavior is facility-configurable.

Default direction:

- keep the voice agent always on where possible

Per-extension behavior may still vary, for example:

- forward live during office hours only
- take voicemail for a specific extension outside staffed hours

### 8. Recording and transcript controls

Recording and transcript retention controls are required per facility.

### 9. Multi-course operator behavior

A single phone number may front multiple facilities only through the explicit `operator_group` or `multi_course_operator` model.

### 10. LightRAG scope

LightRAG should contain facility-authored and public informational content such as:

- facility FAQs
- website content
- documents
- membership information
- public policies and amenities

The following must be retrieved in real time from operational services and not treated as RAG truth:

- pricing
- availability
- weather
- live event status
- booking state
- refund eligibility

## Working Assumptions

- transactional actions always require facility resolution first
- modify and cancel actions require explicit verbal confirmation
- caller phone number is the primary booking lookup key
- fallback verification uses last name plus date or time details when phone matching is insufficient
- policy is the gate for permissions, not the LLM prompt


