# Project Context

Last updated: 2026-03-14

This file is the centralized recovery document for the Club Caddie voice platform project.

Use it first after a restart or crash. It summarizes the current business context, technical direction, confirmed product decisions, and the next implementation steps.

## 1. Business Context

Club Caddie sells golf course management software to golf courses.

The voice platform goal is a B2B2C telephony and voice infrastructure where:

- a golf facility can onboard or forward a phone number into Club Caddie's telephony stack
- callers can ask facility questions and complete booking-related flows by voice
- each call is scoped to a facility before transactional actions are allowed
- facility-specific knowledge is retrieved from LightRAG using facility-aware context
- facility policies control what the voice agent is allowed to do

## 2. Core Architecture Direction

Current recommended platform direction:

- Pipecat Cloud for production agent deployment
- Telnyx WebSocket transport for PSTN telephony
- Daily WebRTC reserved for digital voice channels
- Daily PSTN or Daily plus Twilio SIP only for more advanced enterprise call-center requirements

Core service split:

- Telephony Gateway
- Session Orchestrator
- Realtime Agent Runtime
- Policy Engine
- Knowledge Service
- Operations Platform

## 3. Confirmed Product Decisions

Tenancy and routing:

- one `tenant` can own multiple `facility` records
- a shared inbound number across multiple facilities is modeled as an `operator_group`
- operator-group calls may begin unresolved, but no booking, modify, cancel, pricing, or refund action can run before one `facility_id` is resolved

Phase 1 caller intents:

- informational facility Q and A from LightRAG
- new booking creation
- booking confirmation by caller phone number
- booking modification
- booking cancellation

Booking lookup and verification:

- primary lookup path is caller phone number
- if the caller insists there is a booking and phone matching fails, ask for last name and date or time details
- modify and cancel always require explicit verbal confirmation

Refund behavior:

- default mode is staged human review queue
- a facility policy may allow AI-assisted automatic refunds when deterministic refund rules permit it
- example ladder: `>=72h = 100%`, `>=48h = 50%`, `<24h = 0%`

Voice and operator persona:

- facilities can have distinct voices, greetings, prompts, and escalation wording
- multi-course operator calls use one shared operator persona for now
- future persona switching after facility resolution should use `persona_transition_mode`, not a one-off runtime hack

Knowledge boundaries:

- LightRAG is for facility-authored and public informational content
- pricing, availability, weather, live event status, booking state, and refund eligibility must come from live operational services, not RAG

Admin controls:

- facility and admin users should be able to adjust routing, policy, voice, prompt, and after-hours settings in product UI
- call recording and transcript retention controls are required per facility

## 4. Repo State

Current implementation status:

- [bot.py](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\bot.py) is still a prototype Pipecat runtime using Deepgram, OpenAI, Cartesia, and Telnyx transport support
- the repo contains architectural docs, contracts, and draft database schema
- the orchestrator, policy engine, LightRAG service integration, and operational connector services are not yet implemented in code here

Key repo docs:

- [docs/CLUB_CADDIE_PRODUCT_DECISIONS.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\CLUB_CADDIE_PRODUCT_DECISIONS.md)
- [docs/PIPECAT_B2B2C_DEPLOYMENT_PLAN.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\PIPECAT_B2B2C_DEPLOYMENT_PLAN.md)
- [docs/SERVICE_CONTRACTS.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\SERVICE_CONTRACTS.md)
- [B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md)
- [docs/DB_SCHEMA_SPEC.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\DB_SCHEMA_SPEC.md)
- [docs/db/schema.sql](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\db\schema.sql)

## 5. Source Of Truth Order

When docs overlap, interpret them in this order:

1. [docs/PROJECT_CONTEXT.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\PROJECT_CONTEXT.md) for recovery context and current direction
2. [docs/CLUB_CADDIE_PRODUCT_DECISIONS.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\CLUB_CADDIE_PRODUCT_DECISIONS.md) for confirmed business and product decisions
3. [docs/SERVICE_CONTRACTS.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\SERVICE_CONTRACTS.md) for service payloads and validation behavior
4. [docs/PIPECAT_B2B2C_DEPLOYMENT_PLAN.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\PIPECAT_B2B2C_DEPLOYMENT_PLAN.md) for platform and deployment choices
5. [B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md) for the broader domain and operating model
6. [docs/DB_SCHEMA_SPEC.md](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\DB_SCHEMA_SPEC.md) and [docs/db/schema.sql](G:\Coding - All\Club Caddie Repo\Looper AI\pipecat\Looper Voice-new\server\docs\db\schema.sql) for relational persistence design

## 6. Current Learnings

Important learnings captured so far:

- do not treat RAG as operational truth
- facility resolution is the hard gate before any transactional tool call
- policy must be deterministic and auditable
- refund automation is a policy feature, not a prompt behavior
- multi-course operator support is a core architecture concern, not a bolt-on
- one shared operator persona is the current correct simplification
- future persona switching should preserve the same `call_session_id` and audit trail

## 7. Immediate Build Priorities

Recommended next implementation sequence:

1. Build the Session Orchestrator API and DID resolution path.
2. Refactor `bot.py` to load session context dynamically instead of using a hard-coded assistant persona.
3. Implement policy checks in front of all booking, modify, cancel, pricing, and refund tool calls.
4. Add Club Caddie operational connector interfaces for booking lookup, creation, modification, cancellation, pricing, weather, and event status.
5. Integrate LightRAG retrieval with facility-scoped requests and citation handling.
6. Persist `call_session`, `tool_action`, `booking_reference`, `refund_request`, recording metadata, and transcript metadata.

## 8. Open Question

The main product question still open in the working docs is whether after-hours and extension handling should support natural-language routing only or DTMF phone-tree behavior in phase 1.
