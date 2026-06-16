# Club Caddie Voice Platform

This repository contains the initial server-side runtime for Club Caddie's voice platform based on Pipecat.

The current codebase is being structured for a broader organization rollout covering:

- telephony ingress with Telnyx
- facility-specific voice agents
- LightRAG-backed facility knowledge retrieval
- live booking, modify, cancel, and refund workflows
- policy-driven action controls
- future multi-course operator routing

## Current Scope

Today, the repo contains:

- a Pipecat voice bot runtime in [bot.py](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/bot.py)
- a deployment framework in [B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/B2B2C_VOICE_DEPLOYMENT_FRAMEWORK.md)
- publishable architecture and contract specs under [docs](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs)

## Repository Layout

- [bot.py](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/bot.py): Pipecat runtime entrypoint
- [pyproject.toml](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/pyproject.toml): Python dependencies
- [.env.example](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/.env.example): environment variable template
- [docs/ARCHITECTURE_OVERVIEW.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/ARCHITECTURE_OVERVIEW.md): team-facing summary
- [docs/PROJECT_CONTEXT.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/PROJECT_CONTEXT.md): centralized recovery context and current direction
- [docs/CLUB_CADDIE_PRODUCT_DECISIONS.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/CLUB_CADDIE_PRODUCT_DECISIONS.md): confirmed product and rollout decisions
- [docs/PIPECAT_B2B2C_DEPLOYMENT_PLAN.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/PIPECAT_B2B2C_DEPLOYMENT_PLAN.md): Pipecat-specific production deployment plan
- [docs/DB_SCHEMA_SPEC.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/DB_SCHEMA_SPEC.md): relational model and SQL guidance
- [docs/db/schema.sql](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/db/schema.sql): draft PostgreSQL DDL
- [docs/contracts/facility-config.schema.json](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/contracts/facility-config.schema.json): facility configuration contract
- [docs/contracts/policy-pack.schema.json](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/contracts/policy-pack.schema.json): policy contract
- [docs/contracts/routing-profile.schema.json](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/contracts/routing-profile.schema.json): inbound routing contract
- [docs/SERVICE_CONTRACTS.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/SERVICE_CONTRACTS.md): tool and integration contracts
- [docs/INTEGRATIONS.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/INTEGRATIONS.md): external dependency workstreams

## Dependencies

This project currently depends on:

- `pipecat-ai` with `runner`, `websocket`, `webrtc`, `deepgram`, `cartesia`, `openai`, and `silero` extras
- `pipecat-ai-whisker`
- `pipecat-ai-tail`
- `pipecat-ai-flows`

Install with:

```powershell
uv sync
```

## Runtime Modes

### Local browser voice testing

```powershell
uv run bot.py -t webrtc
```

Then open:

```text
http://127.0.0.1:7860/client/
```

### Telephony testing

Use the telephony runner mode and expose the runner to a public hostname for Telnyx media streaming.

Example:

```powershell
uv run bot.py -t telnyx -x your-public-host.example.com
```

## Operator Persona Strategy

For `operator_group` or multi-course contact-center numbers, the current framework uses one shared operator persona for the full call.

If Club Caddie later wants to switch to a facility-branded persona after facility resolution, the implementation path is:

- keep routing and facility resolution in the session orchestrator
- support a `persona_transition_mode` setting such as `sticky_operator_persona` or `switch_on_facility_resolution`
- reload voice, greeting, and prompt state after facility resolution without losing session memory
- preserve the original `call_session_id`, facility resolution history, and tool-action audit trail

## External Integration Workstreams

Before this repository is production-ready, the team still needs implementation work across:

- Telnyx onboarding and DID mapping
- Club Caddie booking/refund/provider APIs
- LightRAG ingestion and retrieval services
- admin UI for facility configuration and policy management
- storage, queueing, and analytics infrastructure

The concrete checklist lives in [docs/INTEGRATIONS.md](/G:/Coding%20-%20All/Club%20Caddie%20Repo/Looper%20AI/pipecat/Looper%20Voice-new/server/docs/INTEGRATIONS.md).

## Publishing Notes

Before pushing this repository to the organization GitHub:

- do not commit `.env`
- rotate any exposed API keys that were ever stored locally
- keep recordings and local logs ignored
- review prompt content and internal URLs for sensitive information
- align naming with Club Caddie's internal service taxonomy if needed

## Next Implementation Targets

- build the policy engine service
- implement Club Caddie booking/refund connector interfaces
- add facility config persistence
- add LightRAG retrieval integration
- add admin APIs and operator queue workflows




