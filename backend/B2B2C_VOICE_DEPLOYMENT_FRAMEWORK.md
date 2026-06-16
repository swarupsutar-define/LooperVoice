# Club Caddie B2B2C Voice Deployment Framework

## 1. Purpose

This document defines the target framework for Club Caddie's B2B2C voice and telephony platform.

Club Caddie sells golf course management software to golf courses. Each golf course, or group of facilities,
can onboard one or more phone numbers through the telephony layer. Those calls route into a voice platform
that can answer questions, perform booking-related actions, and enforce facility-specific policies.

The platform must support:

- single-facility deployments
- multi-facility operators and contact centers
- per-facility voice and prompt customization
- structured policy enforcement
- real-time booking and pricing actions through operational APIs
- facility-scoped retrieval using LightRAG
- refund queueing by default with optional policy-controlled automatic refunds
- recording, transcript, and retention controls per facility


## 2. Operating Model

### 2.1 Tenancy model

- `tenant`: the commercial Club Caddie customer account
- `facility`: a specific golf course, club, or location
- `operator_group`: a contact-center style configuration that fronts multiple facilities
- `phone_number`: an inbound DID mapped either to one facility or one operator group

Rules:

- A tenant may own many facilities.
- A phone number may map to exactly one routing target:
  - a facility
  - an operator group
- All live actions must resolve to a single facility before execution.


## 3. Guiding Principles

### 3.1 Separate static knowledge from operational truth

Use LightRAG for stable and semi-stable information:

- facility FAQs
- local rules
- club amenities
- memberships
- event descriptions
- dining hours
- dress code
- public-facing information from websites and documents

Use live APIs for volatile and transactional data:

- tee sheet availability
- booking lookup
- pricing
- weather status
- event availability
- refund eligibility
- booking modification and cancellation

The voice agent may summarize live data, but it should not rely on RAG for operational truth.

### 3.2 The model suggests, the policy engine decides

The LLM can infer intent and propose actions.

Only the policy engine can authorize:

- booking creation
- modification
- cancellation
- refund creation
- automatic refund execution
- transfer behavior
- voicemail fallback

### 3.3 Every call is facility-scoped before action

Operator-group calls may begin as multi-facility, but no booking or refund action should execute until the
platform resolves the target facility.


## 4. Reference Architecture

### 4.1 Core services

#### Telephony Gateway

Responsibilities:

- Telnyx number onboarding
- SIP and webhook integration
- media streaming session bootstrap
- DID lookup
- call failover and provider health checks

#### Session Orchestrator

Responsibilities:

- create session context
- resolve number to facility or operator group
- load policy pack, voice profile, and knowledge scope
- initialize live connector access

#### Realtime Agent Runtime

Responsibilities:

- run Pipecat media workers
- handle STT, LLM, TTS, turn-taking, and tool calls
- maintain low-latency conversational state
- emit structured events for action attempts and outcomes

#### Policy Engine

Responsibilities:

- authorize actions
- enforce facility rules
- evaluate refund ladders
- handle office-hours transfer logic
- produce reason codes and audit logs

#### Knowledge Service

Responsibilities:

- ingest facility-authored content into LightRAG
- maintain facility-scoped indexes
- perform retrieval and citation packaging
- version source documents and retrieval outputs

#### Operations Platform

Responsibilities:

- transcript storage
- recording storage
- summaries and QA
- callback queues
- refund queues
- analytics and reporting
- admin UX backing APIs


## 5. Deployment Topology

### 5.1 Recommended platform layout

- API gateway / load balancer
- telephony ingress service
- stateless realtime worker pool
- orchestrator service
- policy engine service
- knowledge service
- admin application and API
- relational database
- Redis
- object storage
- analytics warehouse

### 5.2 Data stores

#### Relational database

Store:

- tenants
- facilities
- operator groups
- phone numbers
- policies
- routing profiles
- agent profiles
- voice profiles
- live connector configs
- call metadata
- refund requests
- admin audit events

#### Redis

Store:

- active sessions
- distributed locks
- ephemeral session context
- rate limits
- retry state

#### Object storage

Store:

- recordings
- transcripts
- post-call summaries
- export bundles
- uploaded knowledge documents

#### LightRAG backing store

Store:

- facility-scoped knowledge graph and vectorized content
- ingestion metadata
- versioned indexes

#### Analytics warehouse

Store:

- call outcomes
- containment rate
- transfer rate
- booking conversion
- cancellation rate
- refund automation rate
- policy violations
- per-facility spend and margin metrics


## 6. Core Domain Model

### 6.1 Primary entities

- `tenant`
- `facility`
- `operator_group`
- `phone_number`
- `routing_profile`
- `agent_profile`
- `voice_profile`
- `policy_pack`
- `policy_rule`
- `knowledge_source`
- `knowledge_index`
- `live_data_connector`
- `call_session`
- `caller_identity`
- `booking_reference`
- `tool_action`
- `refund_request`
- `recording_policy`
- `retention_policy`
- `audit_event`

### 6.2 Minimum relational schema outline

#### tenant

- `id`
- `name`
- `status`
- `created_at`
- `updated_at`

#### facility

- `id`
- `tenant_id`
- `name`
- `facility_code`
- `timezone`
- `status`
- `address_json`
- `primary_phone_number_id`
- `created_at`
- `updated_at`

#### operator_group

- `id`
- `tenant_id`
- `name`
- `default_persona_profile_id`
- `routing_strategy`
- `status`
- `created_at`
- `updated_at`

#### phone_number

- `id`
- `tenant_id`
- `e164_number`
- `provider`
- `routing_mode`
- `facility_id`
- `operator_group_id`
- `status`
- `created_at`
- `updated_at`

Constraint:

- one of `facility_id` or `operator_group_id` must be non-null

#### agent_profile

- `id`
- `tenant_id`
- `facility_id`
- `display_name`
- `system_prompt`
- `greeting_prompt`
- `language_code`
- `enabled`
- `created_by`
- `created_at`
- `updated_at`

#### voice_profile

- `id`
- `tenant_id`
- `facility_id`
- `tts_provider`
- `voice_id`
- `style_json`
- `created_at`
- `updated_at`

#### policy_pack

- `id`
- `tenant_id`
- `facility_id`
- `name`
- `version`
- `mode`
- `is_active`
- `created_by`
- `created_at`
- `updated_at`

#### policy_rule

- `id`
- `policy_pack_id`
- `rule_type`
- `rule_key`
- `rule_json`
- `priority`
- `enabled`

#### call_session

- `id`
- `tenant_id`
- `phone_number_id`
- `operator_group_id`
- `resolved_facility_id`
- `caller_phone`
- `session_status`
- `started_at`
- `ended_at`
- `outcome_code`
- `policy_pack_version`
- `knowledge_index_version`
- `recording_uri`
- `transcript_uri`

#### refund_request

- `id`
- `tenant_id`
- `facility_id`
- `call_session_id`
- `booking_reference_id`
- `requested_by`
- `refund_mode`
- `requested_amount`
- `approved_amount`
- `status`
- `reason_code`
- `created_at`
- `updated_at`


## 7. Policy Engine Specification

### 7.1 Policy layers

#### Capability flags

These are coarse enable/disable switches.

Examples:

- `can_book`
- `can_modify`
- `can_cancel`
- `can_check_booking_by_phone`
- `can_queue_refund`
- `can_auto_refund`
- `can_transfer_membership`
- `can_take_voicemail`

#### Constraints

These define numeric or temporal limits.

Examples:

- `booking_window_days`
- `same_day_modification_cutoff_minutes`
- `cancellation_cutoff_hours`
- `max_party_size`
- `membership_director_hours`
- `office_hours_by_extension`

#### Decision rules

These define action logic and outcomes.

Examples:

- if cancellation `>=72h`, refund `100%`
- if cancellation `>=48h and <72h`, refund `50%`
- if cancellation `<24h`, refund `0%`
- if auto refund disabled, create staged queue item
- if extension selected outside staffed hours, offer voicemail or callback

### 7.2 Example policy document

```json
{
  "facility_id": "fac_123",
  "version": 7,
  "capabilities": {
    "can_book": true,
    "can_modify": true,
    "can_cancel": true,
    "can_check_booking_by_phone": true,
    "can_queue_refund": true,
    "can_auto_refund": false,
    "can_transfer_membership": true,
    "can_take_voicemail": true
  },
  "constraints": {
    "booking_window_days": 14,
    "same_day_modification_cutoff_minutes": 120,
    "max_party_size": 4
  },
  "refund_policy": {
    "mode": "queue_or_auto",
    "ladder": [
      { "hours_before": 72, "refund_percent": 100 },
      { "hours_before": 48, "refund_percent": 50 },
      { "hours_before": 24, "refund_percent": 0 }
    ]
  },
  "routing": {
    "after_hours_default": "voice_agent",
    "extension_rules": [
      {
        "extension": "1",
        "label": "membership_director",
        "staffed_hours": {
          "mon_fri": "09:00-17:00"
        },
        "after_hours_action": "voicemail"
      }
    ]
  }
}
```

### 7.3 Execution contract

Every action request from the agent runtime to the policy engine should include:

- `tenant_id`
- `facility_id`
- `call_session_id`
- `intent_type`
- `action_type`
- `caller_identity`
- `booking_reference`
- `proposed_action_payload`
- `current_timestamp`

Every policy response should return:

- `allowed`
- `decision_code`
- `reason`
- `effective_policy_version`
- `approved_payload`
- `requires_human_review`


## 8. Identity and Verification

### 8.1 Booking lookup

Primary path:

- use caller phone number to locate likely bookings

Fallback path:

- ask for last name
- ask for date and approximate time

### 8.2 Action confirmation

Modification and cancellation actions must always be verbally confirmed before execution.

Recommended confirmation pattern:

- summarize the current booking
- summarize the requested change
- ask for explicit approval
- execute only after affirmative verbal confirmation


## 9. Call Flows

### 9.1 Direct facility inbound number

1. DID maps directly to facility
2. load facility persona, voice, and policy pack
3. answer caller
4. classify intent
5. use RAG for informational questions
6. use live tools for booking actions
7. confirm before modify/cancel
8. store transcript, outcome, and audit events

### 9.2 Multi-course operator number

1. DID maps to operator group
2. use shared operator persona
3. determine target facility by spoken intent, booking match, menu selection, or history
4. once resolved, bind session to one facility
5. switch knowledge, policies, and live connectors to that facility
6. keep the shared persona active for phase 1

### 9.3 Booking flow

1. identify facility
2. collect requested date, time, party size
3. call live tee-sheet availability tool
4. quote real-time options and pricing
5. collect booking confirmation
6. execute booking via Club Caddie API
7. read back final details

### 9.4 Confirm booking flow

1. attempt booking lookup by caller phone
2. if no confident match, ask for last name and date/time
3. read back likely matches
4. confirm identity of target booking
5. answer status question

### 9.5 Modify booking flow

1. locate booking
2. collect desired change
3. validate policy eligibility
4. fetch live alternatives
5. summarize change
6. require verbal confirmation
7. execute modification

### 9.6 Cancel booking flow

1. locate booking
2. evaluate cancellation and refund policy
3. summarize refund outcome or queue outcome
4. require verbal confirmation
5. execute cancellation
6. either:
   - auto-process refund if enabled and policy permits
   - create refund queue item if review required


## 10. Knowledge Framework

### 10.1 LightRAG scope

Every retrieval request must include:

- `tenant_id`
- `facility_id`
- `operator_group_id` when relevant
- `knowledge_scope`
- `policy_pack_version`

### 10.2 Recommended knowledge tiers

- `facility`: local facility rules and information
- `tenant`: shared brand-wide operating content
- `global`: Club Caddie-owned standard content templates

### 10.3 Ingestion sources

- facility-authored FAQ content
- websites
- policy documents
- membership information
- event documents
- dining and amenity content
- seasonal notices

Do not ingest live tee sheet snapshots, live pricing snapshots, weather state, or event-status overrides into RAG as the system of record. Those must come from real-time operational services.


## 11. Live Data Connector Framework

### 11.1 Club Caddie operational APIs

Phase 1 tools:

- `search_availability`
- `create_booking`
- `lookup_booking_by_phone`
- `lookup_booking_by_name_datetime`
- `modify_booking`
- `cancel_booking`
- `compute_refund_eligibility`
- `queue_refund_request`
- `execute_refund` when the facility enables automatic refunds in policy
- `get_pricing`
- `get_event_status`
- `get_weather_status`

### 11.2 Provider abstraction

Even though Club Caddie APIs are the initial source of truth, keep a provider abstraction layer so the agent
runtime does not directly depend on one internal implementation.

Example:

- `BookingProvider`
- `PricingProvider`
- `RefundProvider`
- `FacilityStatusProvider`


## 12. Voice, Prompt, and Persona Framework

### 12.1 Facility customization

Each facility must be able to configure:

- greeting
- pronunciation notes
- transfer language
- escalation wording
- voice selection
- custom prompts

### 12.2 Operator group behavior

Phase 1 behavior:

- use one shared contact-center persona across the multi-course operator flow
- once the facility is resolved, switch knowledge, rules, and data tools while preserving the shared persona

### 12.3 Readme note for future persona switching

If Club Caddie later wants to switch from a shared operator persona to a facility-branded persona after routing,
the session orchestrator should support a `persona_transition_mode` field:

- `sticky_operator_persona`
- `switch_on_facility_resolution`

When `switch_on_facility_resolution` is enabled:

- reload voice profile
- reload greeting behavior
- append a small transition phrase
- preserve session memory and booking context


## 13. Admin UX Framework

The management UI should expose:

- facility settings
- phone number routing
- operator group settings
- voice and persona settings
- prompt editing
- policy editing
- business hours by extension
- refund modes and ladders
- recording and transcript retention
- knowledge source ingestion
- live connector status
- queue views for refunds and callbacks
- analytics and QA views

Prompt editing can be allowed for admins, but production changes should be versioned and auditable.


## 14. Recording, Retention, and Compliance

Per facility settings should include:

- call recording enabled
- transcript enabled
- retention duration
- export permissions
- redaction settings
- manager access policy

Every call should store:

- policy version
- prompt version
- knowledge version
- tool action history
- final outcome


## 15. Observability and Quality

Track at minimum:

- answer rate
- call duration
- containment rate
- transfer rate
- booking conversion rate
- cancellation completion rate
- refund queue rate
- refund automation rate
- policy denials
- retrieval misses
- STT/LLM/TTS latency
- cost per call


## 16. Security and Audit

Requirements:

- tenant-scoped authorization
- facility-scoped data access
- encryption at rest
- encrypted secrets management
- structured audit logs for policy changes and prompt changes
- structured audit logs for all refund and booking actions


## 17. Recommended Implementation Sequence

### Phase 1

- direct facility DID routing
- multi-course operator routing for designated contact-center numbers
- informational answers via LightRAG
- live booking lookup and booking confirmation by caller phone
- booking creation
- modification and cancellation with verbal confirmation
- refund queue by default with optional policy-controlled auto-refund
- facility-specific voices and prompts
- transcript and recording retention controls

### Phase 2

- office-hours aware extension handling
- callback queues
- advanced analytics and QA
- broader provider-agnostic operational integrations

### Phase 3

- optional persona switching after facility resolution
- provider-agnostic booking integrations
- dedicated enterprise deployment options
- advanced policy simulation and audit reporting


## 18. Non-Negotiable Rules

- never execute operational actions from RAG alone
- never execute modify or cancel without verbal confirmation
- never execute facility actions before facility resolution in operator-group mode
- always include policy version and knowledge version in call audit records
- always allow facility-scoped retention and recording controls
- always keep live data tools separate from content retrieval

