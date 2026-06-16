# Pipecat B2B2C Deployment Plan

## 1. Purpose

This document turns the broader B2B2C voice framework into a Pipecat-specific deployment plan for production telephony.

It is based on the Pipecat documentation reviewed on 2026-03-14 and is intended to guide:

- transport selection
- production topology
- multi-region rollout
- tenant and facility isolation
- scaling and cold-start strategy
- migration path from simple telephony to enterprise call-center features


## 2. Recommended Platform Decision

### 2.1 Primary production pattern

Use **Pipecat Cloud + Telnyx WebSocket transport** for phase-1 and phase-2 inbound telephony.

Why:

- the current repo already uses `FastAPIWebsocketTransport` and `TelnyxFrameSerializer`
- Pipecat documents Telnyx WebSocket as a direct dial-in and dial-out integration
- Telnyx includes caller and called numbers in the WebSocket payload, which simplifies DID-based routing
- Pipecat Cloud gives managed deployment, scaling, regional endpoints, logs, and secret handling

### 2.2 Secondary production pattern

Use **Daily WebRTC** for browser and app voice sessions.

This should be treated as the digital channel for:

- authenticated member sessions
- staff console voice sessions
- assisted booking workflows
- internal QA and supervisor monitoring tools

### 2.3 Enterprise escalation pattern

Use **Daily PSTN** or **Daily + Twilio SIP** when a tenant requires advanced call-center features beyond WebSocket telephony.

Move tenants to this pattern when they need:

- warm or cold transfer orchestration
- richer SIP interoperability
- reconnect-sensitive contact-center routing
- deeper call-center integration

Pipecat's telephony overview explicitly positions WebSocket telephony for simpler workflows and SIP for advanced call control.


## 3. Transport Strategy by Use Case

### 3.1 Direct facility inbound numbers

Recommended transport:

- `Telnyx WebSocket` on `Pipecat Cloud`

Reason:

- simplest path from DID to live voice agent
- aligns with current codebase
- lowest implementation overhead for facility-specific inbound routing

### 3.2 Outbound reminders and callbacks

Recommended transport:

- `Telnyx WebSocket` initially

Notes:

- Pipecat supports outbound Telnyx calling through a server-initiated call flow
- outbound jobs should pass a structured `body` payload to the bot for personalization

### 3.3 Browser and mobile voice

Recommended transport:

- `Daily WebRTC`

Reason:

- Pipecat recommends WebRTC for user-facing voice applications and WebSockets for telephony or server-server cases

### 3.4 Call-center grade transfers and complex routing

Recommended transport:

- `Daily PSTN` if Daily-hosted telephony is acceptable
- `Daily + Twilio SIP` if the tenant needs Twilio-based carrier and SIP workflows


## 4. Target Production Topology

### 4.1 Control plane

- Admin API
- Session Orchestrator
- Policy Engine
- Knowledge Service
- Booking and refund connector services
- Config database
- Redis
- Object storage
- Analytics warehouse

### 4.2 Media plane

- Pipecat Cloud agent deployments per region
- one or more telephony providers per region
- optional Daily WebRTC entrypoint for browser and app channels

### 4.3 Request flow

1. Inbound DID receives a call in Telnyx.
2. Telnyx opens the Pipecat WebSocket stream.
3. The Pipecat bot extracts `from` and `to` from transport metadata.
4. The bot calls the Session Orchestrator to resolve:
   - environment
   - tenant
   - facility or operator group
   - prompt profile
   - policy pack
   - live connector set
   - recording and retention settings
5. The bot starts the conversation only after session context is loaded.
6. Tool calls go through policy and operations services, not directly from the model to backend systems.


## 5. Multi-Tenant B2B2C Design

### 5.1 Tenancy boundary

Keep the Pipecat agent image shared across tenants, but keep all tenant configuration externalized.

The agent should load tenant state at runtime from:

- config database
- policy service
- knowledge service
- operational APIs

Do not create one Pipecat deployment per facility.

Do create separate deployments for:

- environment: `dev`, `staging`, `prod`
- region: `us-east`, `us-west`, `eu-central`, `ap-south` as needed
- high-isolation enterprise customers when contract or compliance requires it

### 5.2 Routing key

Use the inbound DID as the primary lookup key for telephony routing.

Recommended resolution chain:

1. `to_number`
2. `phone_number`
3. `routing_profile`
4. `facility` or `operator_group`

### 5.3 Session payload

The bot should normalize a session envelope early and attach it to all tool calls:

- `environment`
- `region`
- `tenant_id`
- `facility_id`
- `operator_group_id`
- `phone_number_id`
- `call_session_id`
- `policy_pack_version`
- `knowledge_index_version`
- `recording_policy_id`


## 6. Regional Deployment Model

### 6.1 Base recommendation

Deploy regional Pipecat agents close to the caller base and keep secrets region-matched.

Suggested first production layout:

- `clubcaddie-voice-us-east`
- `clubcaddie-voice-us-west`

Add:

- `clubcaddie-voice-eu-central` for EU customers
- `clubcaddie-voice-ap-south` for APAC customers

### 6.2 Region rules

- use Pipecat regional deployments for latency and residency control
- create a separate secret set in each deployed region
- point telephony numbers to the matching regional WebSocket endpoint

### 6.3 Telephony endpoint pattern

For Pipecat Cloud telephony, use regional WebSocket endpoints and route to the correct deployed service name.

Example shape:

- `wss://us-east.api.pipecat.daily.co/ws/telnyx?serviceHost=clubcaddie-voice-us-east.org-name`


## 7. Scaling and Capacity Plan

### 7.1 Pipecat profile

Start with:

- `agent-1x` for standard voice agents

Promote specific workloads to:

- `agent-2x` when adding heavier retrieval, tool orchestration, or provider-side processing

### 7.2 Warm pool

For launch, set:

- `min_agents = 1` in the primary production region
- `min_agents = 0 or 1` in secondary regions based on traffic and cold-start tolerance

Reason:

- Pipecat Cloud scales to zero by default
- keeping at least one warm agent avoids first-call cold starts for active regions

### 7.3 Capacity envelope

Use three independent controls:

- Pipecat deployment `max_agents`
- telephony provider concurrency and rate limits
- backend connector rate limits for booking, refund, and retrieval APIs

Back-pressure rules:

- if Pipecat returns capacity errors, fail to queue or human fallback
- if policy or booking APIs degrade, disable transactional tools and continue informational handling only


## 8. Secrets and Configuration

### 8.1 What belongs in Pipecat Cloud secrets

- LLM, STT, and TTS provider keys
- Telnyx or Daily credentials required by the agent process
- service-to-service auth tokens for control-plane APIs

### 8.2 What should not be static secrets

- per-facility prompts
- per-facility refund rules
- per-facility routing hours
- per-tenant operational credentials that may rotate independently

These should be fetched dynamically from the control plane after call resolution.

### 8.3 Region coupling

Pipecat secret sets are region-specific. Mirror secret sets per region and keep naming explicit, for example:

- `clubcaddie-prod-us-east`
- `clubcaddie-prod-us-west`


## 9. Telephony Provider Plan

### 9.1 Phase 1 default

- Telnyx for inbound and outbound telephony

### 9.2 Why Telnyx fits phase 1

- current repo already targets it
- direct WebSocket path is simple
- caller metadata is included in WebSocket messages
- operational complexity is lower than Twilio SIP orchestration

### 9.3 When to add Daily PSTN or Twilio SIP

Add one of these when the business requires:

- advanced transfer behavior
- operator queues with complex external routing
- SIP trunk interoperability with existing customer infrastructure
- enterprise telephony standardization on Twilio


## 10. Call Flow Controls

### 10.1 Direct facility numbers

- resolve facility from DID before first tool call
- preload facility prompt, policy, voice, and knowledge scope
- allow RAG for informational answers only
- require policy approval for booking, modify, cancel, refund, transfer, and voicemail actions

### 10.2 Operator-group numbers

- start with a shared operator persona
- resolve the facility before any live action
- swap knowledge, policy, and connector configuration after facility resolution
- optionally keep persona sticky until a later phase

### 10.3 Outbound jobs

Outbound job requests should carry:

- target phone number
- caller ID source
- tenant and facility scope
- campaign or reminder metadata
- task type
- voicemail policy


## 11. Observability and Audit

Track at least:

- call start latency
- first-response latency
- STT latency
- LLM latency
- TTS latency
- tool-call latency
- booking success rate
- transfer rate
- containment rate
- policy denial rate
- cost per call
- per-facility error rate

Persist per call:

- `session_id`
- telephony provider call id
- region
- tenant and facility scope
- policy version
- knowledge version
- prompt version
- tool-action log
- transcript URI
- recording URI


## 12. Security and Isolation

### 12.1 Default production model

- shared multi-tenant Pipecat deployment per region
- strict tenant and facility scoping in downstream services
- encrypted secrets and storage
- separate production and non-production organizations or environments

### 12.2 Dedicated tenant model

Offer a dedicated deployment tier when a customer requires:

- stronger environment isolation
- customer-specific network controls
- unique residency requirements
- customer-managed telephony credentials

This tier can still use the same codebase but deploy:

- separate Pipecat service names
- separate secrets
- separate databases or schemas if required
- separate telephony numbers and webhooks


## 13. Rollout Sequence

### Phase 1

- Pipecat Cloud deployment in `us-east`
- Telnyx inbound direct facility routing
- multi-course operator routing for designated shared numbers
- transactional tools behind policy service with refund queue as the default
- booking confirmation by caller phone and fallback identity collection
- facility-scoped retrieval
- recordings, transcripts, and analytics pipeline

### Phase 2

- outbound reminders and callbacks via Telnyx
- second Pipecat region for failover and latency
- automated fallback to human queue and callback workflows
- office-hours aware extension handling

### Phase 3

- Daily WebRTC channel for authenticated digital voice
- Daily PSTN or Daily + Twilio SIP for advanced enterprise routing
- dedicated enterprise deployment tier


## 14. Immediate Implementation Work in This Repo

1. Move bot startup from hard-coded assistant behavior to orchestrator-loaded session config.
2. Add a control-plane client that resolves DID to tenant and facility context at connect time.
3. Separate informational tools from transactional tools inside the pipeline.
4. Persist `call_session`, provider call IDs, transcript events, and recording metadata.
5. Add a `pcc-deploy.toml` strategy per environment and region.
6. Add explicit session guards so no booking or refund action runs before facility resolution.


## 15. Decision Summary

If the goal is a scalable B2B2C launch with the least telephony complexity, the best default is:

- Pipecat Cloud
- Telnyx WebSocket for PSTN
- Daily WebRTC for digital channels
- Daily PSTN or Daily + Twilio SIP only for advanced enterprise telephony cases

That keeps the initial platform simple, matches the current codebase, and leaves a clean upgrade path when call-center requirements exceed WebSocket telephony.


## 16. Pipecat References

- https://docs.pipecat.ai/guides/telephony/overview
- https://docs.pipecat.ai/guides/telephony/telnyx-websockets
- https://docs.pipecat.ai/guides/telephony/twilio-daily-sip
- https://docs.pipecat.ai/deployment/pipecat-cloud/guides/telephony/daily-dial-in
- https://docs.pipecat.ai/deployment/pipecat-cloud/fundamentals/deploy
- https://docs.pipecat.ai/deployment/pipecat-cloud/fundamentals/secrets
- https://docs.pipecat.ai/deployment/pipecat-cloud/guides/regions
- https://docs.pipecat.ai/server/services/transport/fastapi-websocket


