# Story 020 — CCAI-368: Staff Transfer — Unanswered Questions

**Jira Epic:** [CCAI-342 — EPIC 6: Call Fallback & Edge Cases](https://clubcaddie.atlassian.net/browse/CCAI-342)
**Jira Story:** [CCAI-368 — Staff Transfer — Unanswered Questions](https://clubcaddie.atlassian.net/browse/CCAI-368)
**Type:** Story
**Priority:** P2 - Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

When the AI cannot answer a caller's question using the tools and course data it has, it should handle that gracefully — acknowledge the gap, redirect to what it can do, and log the unanswered topic for review. The Jira ticket describes this using an actual live staff phone transfer as the escalation path. AC2, AC4, and AC6 (the transfer mechanism itself, the pro shop phone number, and staff-line-no-answer handling) are not implemented in LooperVoice. What remains implementable: system prompt guidance for the "I don't know" scenario, a lightweight tool that logs the unresolved topic and sets a session flag, and a corresponding database column so operations can see how often the AI cannot answer.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | AI's instructions direct it to escalate when it cannot confidently answer a question | ❌ Missing |
| AC2 | Before transferring, AI says it is connecting the caller to a team member | ❌ Missing |
| AC3 | Unanswered question is stored in the call session for inclusion in the call log | ❌ Missing |
| AC4 | Pro shop phone number used for the transfer comes from the call session | ❌ Missing |
| AC5 | If the pro shop number is not configured, the AI apologises and ends the call | ⚠️ Partial |
| AC6 | If the staff line does not answer, caller is directed to try again during business hours | ❌ Missing |
| AC7 | A flag indicating the call was transferred to staff is stored in the call session for call logging | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `BASE_SYSTEM_PROMPT` lines 80–139; no FALLBACK section exists |
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — `TOOLS_SCHEMA`, `_HANDLER_MAP`; no `request_fallback` tool |
| Python LooperVoice | `D:\LooperVoice\server` | `services/call_log_service.py` — no escalation tracking |
| Python LooperVoice | `D:\LooperVoice\server` | `models/call_log.py` — no `escalation_requested` column |
| Python LooperVoice | `D:\LooperVoice\server` | `alembic/versions/` — new migration needed |

No Angular or ASP.NET changes required.

---

## What Is Done

### AC5 (partial) — `end_call` provides graceful call termination

**File:** `tools.py` — `_HANDLER_MAP`; `bot.py` lines 353–363

```python
async def _handle_end_call(params: _FCP) -> None:
    await params.result_callback("")
    await asyncio.sleep(5.0)
    await task.cancel()
```

The `end_call` tool exists and terminates the call after a 5-second delay to let TTS finish. The AI can call this at any point, including after an acknowledgement that it cannot help. What's missing is an explicit system prompt instruction directing the AI to do so in the "I don't know" scenario, and any logging of the topic that triggered the escalation.

---

### POST-TASK FLOW handles graceful endings

**File:** `bot.py` lines 130–139

The POST-TASK FLOW section already ensures the AI asks "Is there anything else I can help you with?" before ending. This provides a natural re-entry point if the AI pivots from "I can't help with that" back to booking/cancellation. What's absent is an explicit FALLBACK block telling the AI how to handle questions it fundamentally cannot answer.

---

## What Is Missing

### Gap 1 — AC1: No FALLBACK Section in `BASE_SYSTEM_PROMPT`

**File:** `bot.py` lines 80–139

The system prompt has sections for BOOKING FLOW, MODIFY FLOW, CANCEL FLOW, and POST-TASK FLOW. There is no guidance for what the AI should do when a caller asks something outside its capability — dress code, equipment rentals, pro shop hours, lesson bookings, weather policies, food and beverage, membership fees, etc.

Without a FALLBACK instruction, the AI improvises. It may make up information, give inconsistent responses across calls, or loop awkwardly when the caller presses for an answer it cannot provide.

**Fix — Add FALLBACK section to `BASE_SYSTEM_PROMPT`:**

```python
BASE_SYSTEM_PROMPT = """...

FALLBACK (when you cannot answer):
- You specialise in tee time bookings, modifications, and cancellations only.
- If a caller asks about anything outside this scope (dress code, equipment, lessons,
  restaurant, membership, weather, pro shop hours, pricing beyond tee time rates, etc.),
  acknowledge the question briefly and be honest: "I don't have that information, but
  I can help with booking or managing tee times."
- If the caller still needs non-tee-time help: "For that, please call back during business
  hours and our team will be happy to help." Then ask: "Is there anything else I can
  help you with today — such as booking, modifying, or cancelling a tee time?"
- Do NOT fabricate answers for questions you cannot answer with your available tools.
- Do NOT attempt to transfer the call or reference a phone number.
"""
```

This satisfies AC1 (instructions direct the AI on what to do) and the descoped variant of AC5 (no phone number configured → apologise and suggest calling back during business hours).

---

### Gap 2 — AC3 and AC7: No Session Tracking for Unanswered Questions

**Files:** `tools.py` — no `request_fallback` tool; `services/call_log_service.py` — no escalation count; `models/call_log.py` — no `escalation_requested` column

Currently, when the AI cannot answer and falls back, there is no programmatic hook to record that this happened. The call log records `call_status`, `last_tool`, `total_tokens`, etc., but there is no field that shows "this call included at least one question the AI could not answer." Operations cannot identify which calls or courses need additional training or content.

The challenge: unlike bookings and cancellations, "I don't know" responses have no tool call to intercept. The AI handles them in pure text output — the event is invisible to Python. The solution is a new lightweight tool `request_fallback` that the AI is instructed to call whenever it determines it cannot answer:

**Fix 2a — New `FunctionSchema("request_fallback")` in `tools.py`:**

```python
FunctionSchema(
    name="request_fallback",
    description=(
        "Call this when the caller asks a question you cannot answer with your available tools "
        "and course information. Pass a brief topic summary (5–10 words). "
        "This logs the gap for review. After calling this, follow the FALLBACK instructions "
        "in the system prompt."
    ),
    properties={
        "topic": {
            "type": "string",
            "description": (
                "A brief summary of what the caller asked that you could not answer. "
                "Example: 'dress code policy', 'junior golf lessons', 'restaurant hours'."
            ),
        },
    },
    required=["topic"],
),
```

**Fix 2b — `handle_request_fallback()` handler in `tools.py`:**

```python
async def handle_request_fallback(
    client: GolflerClient,
    topic: str,
    _session: dict | None = None,
) -> str:
    logger.info(f"Tool: request_fallback(topic={topic!r})")
    if _session is not None:
        _session["escalation_needed"] = True
        _session["last_unanswered_topic"] = topic
        _csid = _session.get("call_sid")
        if _csid:
            call_log_service.increment_escalation_count(_csid)
    return (
        f"[FALLBACK acknowledged: {topic}] "
        "Follow the FALLBACK section in your instructions. "
        "Do NOT attempt a phone transfer."
    )
```

The return value is a directive string consumed by the LLM — it is not spoken verbatim. The `[FALLBACK acknowledged]` prefix and the final sentence prevent the LLM from attempting any transfer behaviour. The spoken response comes from the LLM following its system prompt FALLBACK section.

**Fix 2c — Add `request_fallback` to `_HANDLER_MAP` and `_TOOL_STAGES`:**

```python
_TOOL_STAGES = {
    ...
    "request_fallback": "escalation",
}

_HANDLER_MAP = {
    ...
    "request_fallback": handle_request_fallback,
}
```

No custom timeout is needed — `request_fallback` makes no POS or external API calls; the default 10s covers it.

---

### Gap 3 — AC7: No `escalation_requested` Column in `CallLog`

**File:** `models/call_log.py`

The `CallLog` model has no field to record whether the AI encountered an unanswered question during the call. Operations cannot query or filter calls that needed escalation.

**Fix 3a — Add `escalation_count` column to `CallLog`:**

```python
escalation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
```

`escalation_count` (rather than a boolean) allows tracking how many times per call the AI fell back — useful for identifying calls where the AI repeatedly couldn't help.

**Fix 3b — Add `escalation_count` tracking to `CallLogService`:**

**File:** `services/call_log_service.py`

In `_call_meta` initialisation (in `create_call_log()`), add:

```python
"escalation_count": 0,
```

New method:

```python
def increment_escalation_count(self, call_sid: str) -> None:
    meta = self._call_meta.get(call_sid)
    if meta:
        meta["escalation_count"] = meta.get("escalation_count", 0) + 1
        self._schedule_broadcast()
```

In `finalize_call()`, write to DB:

```python
escalation_count = self._call_meta.get(call_sid, {}).get("escalation_count", 0)
if escalation_count > 0:
    update_values["escalation_count"] = escalation_count
```

**Fix 3c — New Alembic migration:**

```python
# alembic/versions/00XX_add_escalation_count_to_call_log.py
def upgrade():
    op.add_column(
        "call_log",
        sa.Column("escalation_count", sa.Integer(), nullable=False, server_default="0"),
    )
```

---

### Gap 4 — AC3: `_call_session` Needs `call_sid` for Escalation Logging

**File:** `bot.py` — `run_bot()`

The `handle_request_fallback()` handler reads `_session.get("call_sid")` to call `increment_escalation_count()`. This requires `call_sid` to be stored in `_call_session` when the session is initialised — the same pattern proposed in Story 019 (Cancel Booking).

**Fix — Store `call_sid` in `_call_session` at session init in `run_bot()`:**

```python
# (part of Story 017 _call_session infrastructure)
_call_session["call_sid"] = call_sid
```

If Story 017 is implemented first, this fix is already included. If `request_fallback` is implemented independently before Story 017, add `call_sid` to the `_make_pipecat_handler` closure and pass it directly:

```python
def _make_pipecat_handler(tool_name, handler, client, call_sid=None, session_data=None):
    ...
    result = await handler(client, _session=session_data, call_sid=call_sid, **params.arguments)
```

---

## Current vs Fixed Behaviour (Annotated)

### Current:
```
Caller: "What's the dress code at the course?"
                                                    ← no FALLBACK guidance in system prompt
LLM: [improvises an answer or loops awkwardly]
     "I believe collared shirts are required..."     ← AI making up policy it has no data for
     [no logging, no session flag, no DB record]     ← AC3, AC7 not tracked
```

### After fix:
```
Caller: "What's the dress code at the course?"

LLM: [recognises out-of-scope question per FALLBACK section]    ← AC1 ✅
     request_fallback(topic="dress code policy")
     → _session["escalation_needed"] = True                     ← AC7 ✅
     → _session["last_unanswered_topic"] = "dress code policy"  ← AC3 ✅
     → call_log_service.increment_escalation_count(call_sid)    ← AC7 ✅

LLM speaks: "I don't have that information, but I can help with booking
             or managing tee times. For dress code questions, please call
             back during business hours and our team will be happy to help.
             Is there anything else I can help you with today?"   ← AC5 ✅
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `bot.py` — `BASE_SYSTEM_PROMPT` | Add FALLBACK section directing AI to acknowledge gaps, redirect to tee time tools, suggest business hours call-back, and explicitly prohibit fabricating answers | AC1, AC5 |
| 2 | `tools.py` — `TOOLS_SCHEMA` | Add `FunctionSchema("request_fallback")` with required `topic: string` property | AC3 |
| 3 | `tools.py` — `_TOOL_STAGES` | Add `"request_fallback": "escalation"` | AC3 |
| 4 | `tools.py` | Add `handle_request_fallback(client, topic, _session=None)` handler | AC3, AC7 |
| 5 | `tools.py` — `_HANDLER_MAP` | Add `"request_fallback": handle_request_fallback` | AC3 |
| 6 | `bot.py` — `run_bot()` | Store `_call_session["call_sid"] = call_sid` (shared with Story 019 fix) | AC3, AC7 |
| 7 | `models/call_log.py` | Add `escalation_count: Mapped[int]` column with default 0 | AC7 |
| 8 | `services/call_log_service.py` — `_call_meta` init | Add `"escalation_count": 0` to `create_call_log()` | AC7 |
| 9 | `services/call_log_service.py` | Add `increment_escalation_count(call_sid)` method | AC7 |
| 10 | `services/call_log_service.py` — `finalize_call()` | Write `escalation_count` to DB when > 0 | AC7 |
| 11 | `alembic/versions/00XX_add_escalation_count.py` | `op.add_column("call_log", escalation_count INTEGER NOT NULL DEFAULT 0)` | AC7 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | AI instructions direct escalation when it cannot answer | ✅ After item 1 |
| AC2 | AI says it is connecting caller to a team member before transferring | ❌ Missing — not implemented |
| AC3 | Unanswered question stored in call session for call log | ✅ After items 2–6 |
| AC4 | Pro shop phone number for transfer comes from call session | ❌ Missing — not implemented |
| AC5 | If number not configured, AI apologises and ends call | ✅ After item 1 — this is the only and default path |
| AC6 | If staff line doesn't answer, caller directed to try again | ❌ Missing — not implemented |
| AC7 | Escalation flag stored in call session and call log | ✅ After items 6–11 |
