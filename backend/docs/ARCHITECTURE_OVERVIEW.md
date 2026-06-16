# Architecture Overview

This document is the short-form architecture summary for the Club Caddie voice platform.

## Core Model

- `tenant`: commercial customer account
- `facility`: individual golf course or club
- `operator_group`: multi-course contact-center routing group
- `phone_number`: DID mapped to either one facility or one operator group

Every action must resolve to a single `facility_id` before execution.

## Runtime Separation

Use three execution domains:

- `retrieval`: LightRAG for facility-authored knowledge
- `operations`: Club Caddie live APIs for bookings, pricing, availability, and refund logic
- `policy`: deterministic action approval layer

The LLM is not the source of truth for availability, pricing, or refund outcomes.

## Primary Services

- Telephony Gateway
- Session Orchestrator
- Realtime Agent Runtime
- Policy Engine
- Knowledge Service
- Operations Platform

## Primary Call Types

- ask a facility question
- create booking
- confirm booking
- modify booking
- cancel booking
- transfer or voicemail

## Security and Audit

Every call record should retain:

- facility scope
- policy version
- prompt version
- knowledge version
- tool action history
- final outcome

## Reference Documents

- [B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md)
- [DB_SCHEMA_SPEC.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/DB_SCHEMA_SPEC.md)
- [SERVICE_CONTRACTS.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/SERVICE_CONTRACTS.md)
- [INTEGRATIONS.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/INTEGRATIONS.md)
