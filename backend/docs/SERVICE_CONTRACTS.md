# Service Contracts

This document defines the minimum service-to-service contracts for the Club Caddie voice platform.

## Contract Principles

- every call resolves to a single `facility_id` before any transactional action
- retrieval and operations are separate domains
- the LLM proposes actions, but policy authorizes them
- all contracts must be idempotent where practical
- every operational request carries tenant, facility, and session scope
- booking lookup precedence is caller phone first, then last name plus date or time fallback if the caller disputes a no-match

## 1. Telephony Ingress -> Session Orchestrator

This call happens immediately after Pipecat accepts a telephony connection.

### Request

```json
{
  "provider": "telnyx",
  "provider_call_id": "call_control_id_or_stream_id",
  "direction": "inbound",
  "from_number": "+15551234567",
  "to_number": "+15557654321",
  "received_at": "2026-03-14T19:05:00Z",
  "transport": {
    "type": "telnyx_websocket",
    "region": "us-east",
    "service_host": "clubcaddie-voice-us-east.org"
  },
  "provider_metadata": {
    "stream_id": "telnyx-stream-id",
    "call_control_id": "telnyx-call-control-id"
  }
}
```

### Response

```json
{
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "phone_number_id": "8f7b783c-b273-4bb8-b2d8-d1a95af8db35",
  "routing_mode": "facility",
  "initial_facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "operator_group_id": null,
  "session_status": "active",
  "agent_profile": {
    "display_name": "Club Caddie Assistant",
    "language_code": "en-US",
    "system_prompt": "...",
    "greeting_prompt": "...",
    "prompt_version": 12,
    "pronunciation_notes": ["Muirfield pronounced mur-field"]
  },
  "voice_profile": {
    "provider": "cartesia",
    "voice_id": "voice-id",
    "style": {}
  },
  "recording_policy": {
    "recording_enabled": true,
    "transcript_enabled": true,
    "redaction_enabled": false
  },
  "retention_policy": {
    "recording_retention_days": 30,
    "transcript_retention_days": 30,
    "audit_retention_days": 365
  },
  "knowledge_context": {
    "provider": "lightrag",
    "default_scope": "facility",
    "active_index_version": 9
  },
  "live_connector_refs": {
    "booking": "booking/clubcaddie/facility/eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
    "pricing": "pricing/clubcaddie/facility/eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
    "refund": "refund/clubcaddie/facility/eaaef265-d560-4b4c-bd7c-f7cfaf9f1384"
  }
}
```

## 2. Session Orchestrator -> Knowledge Service

Used only for informational or policy-explanation answers sourced from approved content.

### Retrieval request

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "operator_group_id": null,
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "query": "What are your twilight rates?",
  "knowledge_scope": "facility",
  "active_policy_pack_version": 7,
  "top_k": 5
}
```

### Retrieval response

```json
{
  "answerable": true,
  "index_version": 9,
  "citations": [
    {
      "source_id": "bdbb6f83-a6c1-42c9-b536-b4e0fef158d8",
      "title": "Public FAQ",
      "chunk_id": "faq-102",
      "excerpt": "Twilight rates begin after 3 PM..."
    }
  ],
  "retrieval_context": [
    {
      "chunk_id": "faq-102",
      "content": "Twilight rates begin after 3 PM...",
      "score": 0.91
    }
  ]
}
```

## 3. Agent Runtime -> Policy Engine

Every tool attempt is checked here before execution.

### Decision request

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "intent_type": "cancel_booking",
  "action_type": "cancel_booking",
  "caller_identity": {
    "normalized_phone": "+15551234567",
    "verification_level": "matched_by_phone"
  },
  "booking_reference": {
    "external_booking_id": "booking-123",
    "tee_time_at": "2026-03-16T14:00:00-04:00"
  },
  "proposed_action_payload": {
    "requested_refund_mode": "queue_or_auto"
  },
  "current_timestamp": "2026-03-14T19:08:00Z"
}
```

### Decision response

```json
{
  "allowed": true,
  "decision_code": "cancel_allowed_refund_50_percent",
  "reason": "Cancellation is within the 48-72 hour refund band.",
  "effective_policy_version": 7,
  "approved_payload": {
    "refund_percent": 50,
    "refund_mode": "queue"
  },
  "requires_human_review": true
}
```

## 4. Agent Runtime -> Operations Services

Operations services are provider abstractions, not direct Pipecat tools.

### 4.1 Search availability

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "date": "2026-03-20",
  "party_size": 4,
  "preferred_time_window": "09:00-12:00"
}
```

### 4.2 Create booking

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "player": {
    "first_name": "Sam",
    "last_name": "Taylor",
    "phone": "+15551234567"
  },
  "slot_id": "slot-20260320-0940-4",
  "price_quote_id": "price-445"
}
```

### 4.3 Lookup booking by phone

Primary lookup path.

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "phone": "+15551234567"
}
```

### 4.3.1 Lookup booking by name and date-time

Fallback path when the caller insists there is a booking but phone matching does not produce a confident result.

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "last_name": "Taylor",
  "booking_date": "2026-03-20",
  "approximate_time_window": "09:00-11:00"
}
```

### 4.4 Modify booking

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "booking_id": "booking-123",
  "requested_change": {
    "new_slot_id": "slot-20260320-1020-4"
  }
}
```

### 4.5 Cancel booking

```json
{
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "booking_id": "booking-123",
  "confirmed_by_caller": true
}
```

## 5. Agent Runtime -> Audit / Call Event Sink

Use structured events rather than freeform logs.

### Event shape

```json
{
  "call_session_id": "1b5d64cf-8d38-4ed5-a267-8f702d72ec29",
  "tenant_id": "5d6ddfd2-b2ca-4664-bc3d-8e7cc2b9c6b7",
  "facility_id": "eaaef265-d560-4b4c-bd7c-f7cfaf9f1384",
  "event_type": "tool_action.completed",
  "occurred_at": "2026-03-14T19:09:00Z",
  "payload": {
    "action_type": "lookup_booking_by_phone",
    "status": "completed"
  }
}
```

## 6. Non-Negotiable Validation Rules

- if `resolved_facility_id` is null, deny booking, modify, cancel, refund, or pricing actions
- policy checks run before every transactional tool call
- knowledge retrieval never executes writes
- booking modification and cancellation require explicit caller confirmation
- all service requests must be traceable by `call_session_id`

