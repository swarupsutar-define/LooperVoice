# Story 011 — CCAI-359: Course Selection — Route Caller to Chosen Course

**Jira Epic:** [CCAI-339 — EPIC 3: Call Handling](https://clubcaddie.atlassian.net/browse/CCAI-339)
**Jira Story:** [CCAI-359 — Course Selection — Route Caller to Chosen Course](https://clubcaddie.atlassian.net/browse/CCAI-359)
**Type:** Story
**Priority:** Not specified
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration` (course selection lives in same webhook router as Story 010)
**Date Documented:** 2026-06-13

---

## What This Story Is About

When a club has multiple IVR-enabled courses, Twilio plays a numbered digit menu and waits for the caller to choose. This story covers the full selection interaction: the club name in the greeting, timeout handling with a single replay, invalid-digit handling with a single replay, and routing the caller to the correct course's AI pipeline on a valid choice.

This story applies only when `len(enabled_courses) >= 2` — the single-course direct-connect path is covered by Story 010 (CCAI-358).

**Call chain:** Twilio `<Gather>` → `POST /ivr/club-select/{club_id}` → valid digit → `_connect_to_course()` → bot WebSocket

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Caller hears the club name and a numbered list of IVR-enabled courses | ❌ Missing |
| AC2 | Caller has 10 seconds to press a digit; if no press, menu is replayed once | ❌ Missing |
| AC3 | Invalid digit → menu replayed once; second invalid → apology + call ends | ⚠️ Partial |
| AC4 | No digit pressed after second menu playback → apology + call ends | ❌ Missing |
| AC5 | Valid selection → call routed to AI pipeline for the chosen course | ✅ Done |
| AC6 | Selected course identifier stored in the call session | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `routers/ivr_webhook.py` — `handle_club_call()`, `handle_club_selection()` |

---

## What Is Done

### AC5 — Valid selection routed to AI pipeline ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 319–350

`handle_club_selection()` parses the `Digits` form field, maps it to the correct course in the sorted `enabled` list, and returns a `<Connect><Stream>` TwiML via `_connect_to_course()`:

```python
try:
    idx = int(digit) - 1
    assert 0 <= idx < len(enabled)
    course = enabled[idx]
except (ValueError, AssertionError):
    # ... invalid path
    return ...

return _connect_to_course(
    pos_course_id=course["course_id"],
    club_id=club_id,
    club_name=club_name,
    course_name=course.get("course_name", ""),
    timezone=course.get("timezone", "America/New_York"),
    dc_base_url=dc_base_url,
    env_name=env_name,
    call_sid=call_sid,
    from_number=from_number,
    to_number=to_number,
    request=request,
)
```

Twilio opens the WebSocket, the Pipecat bot pipeline starts, and the caller is talking to the AI for their chosen course.

---

### AC6 — Course identifier stored in session ✅

`_connect_to_course()` encodes `pos_course_id` in both the WebSocket URL path (`/ivr/ws/{pos_course_id}/{call_sid}`) and as a named Stream Parameter. `bot_websocket()` extracts it and passes it to `run_bot(course_id=pos_course_id)`, where it is logged to `call_logs.course_id` via `call_log_service.create_call_log(call_sid, club_id, course_id, ...)` in the `on_client_connected` handler.

---

## What Is Missing

### Gap 1 — AC1: Club Name Not in the Multi-Course IVR Menu Greeting

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 264–266

This gap applies **only to the multi-course path** (the `<Gather>` menu). Once the caller presses a digit and connects to the bot, the bot's first words DO include the course name — the `on_client_connected` handler in `bot.py` hardcodes:

```python
f"Say exactly: 'Welcome to {course_name}, {first_name}! How can I help you today?'"
f"Say exactly: 'Thank you for calling {course_name}.'"
```

where `course_name` is the real enriched name from the registry, or falls back to `club_name` if the raw value is a placeholder. **The bot greeting is correct. ✅**

The gap is specifically in the IVR digit menu that plays BEFORE the caller selects a course:

```python
greeting_row = await db.get(SystemSetting, "ivr_greeting")
ivr_greeting = (greeting_row.value.strip() if greeting_row and greeting_row.value.strip()
                else "Welcome to ClubCaddie Voice Assistance.")
```

The `ivr_greeting` system setting **is** seeded in migration 0011 (`0011_add_system_settings.py` line 32) with the value `"Welcome to ClubCaddie Voice Assistance."`. Since the row exists and is non-empty, the code reads it directly — the Python fallback string is never reached. The club name (`club_name` is available at line 232) is never substituted into the greeting because the seeded value is a plain string with no placeholder.

AC1 requires the caller to hear the club name as part of the course selection menu — not just once connected to the bot.

**Fix — support `{club_name}` placeholder in the greeting template:**

```python
greeting_row = await db.get(SystemSetting, "ivr_greeting")
ivr_greeting_tmpl = (greeting_row.value.strip() if greeting_row and greeting_row.value.strip()
                     else "Welcome to {club_name}.")
try:
    ivr_greeting = ivr_greeting_tmpl.format(club_name=club_name)
except KeyError:
    ivr_greeting = ivr_greeting_tmpl   # template has unknown keys — use as-is
```

- Default (no `ivr_greeting` in DB): `"Welcome to Pebble Beach Golf Links."` ← includes club name
- Custom greeting without placeholder: used verbatim (admin fully controls the text)
- Custom greeting with `{club_name}`: placeholder substituted at runtime

Also add a new migration that UPDATEs the existing `ivr_greeting` row (seeded by 0011) from `"Welcome to ClubCaddie Voice Assistance."` to `"Welcome to {club_name}."` so existing deployments get the corrected value on next `alembic upgrade head`.

---

### Gap 2 — AC2, AC3, AC4: No Attempt Counting; Wrong Timeout; No Replay on Timeout

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 280–336

**Three interrelated problems:**

---

**Problem 2a — Timeout is 15 seconds, not 10 (AC2)**

```python
twiml = f"""<Gather numDigits="1" action="{action}" method="POST" timeout="15">"""
```

AC2 requires 10 seconds. The timeout is `15`.

---

**Problem 2b — Timeout ends the call instead of replaying the menu (AC2, AC4)**

When `<Gather>` times out (no digit pressed within `timeout` seconds), Twilio does not call the `action` URL. It falls through to the TwiML content after `</Gather>`. The current fallback:

```python
{_play(base_url, "We did not receive your selection. Goodbye.", voice, model, provider)}
```

This plays "Goodbye." and ends the call after the **first** timeout. AC2 says the menu should be **replayed once** on first timeout. AC4 says the call ends only after the **second** timeout.

---

**Problem 2c — Invalid digit replays menu but loops infinitely, never ends with apology (AC3)**

```python
except (ValueError, AssertionError):
    ...
    twiml = f"""<Response>
  {_play(webhook_base, "Invalid selection. Please try again.", voice, model, provider)}
  <Redirect method="POST">{webhook_base}/ivr/club-call</Redirect>
</Response>"""
```

The redirect to `/ivr/club-call` does re-run the full entry handler — so the caller **does** hear the menu again after an invalid press. This part of AC3 works: the menu is replayed. However, `handle_club_call()` has no `attempt` parameter, so every invalid press redirects back indefinitely. A caller who never presses a valid digit gets infinite menu replays instead of an apology after the second failure. The "second invalid → apology + end" part of AC3 is missing.

---

**Fix — add `attempt` query parameter to both handlers:**

Twilio's webhook model is stateless between requests. The simplest stateless attempt counter is a URL query parameter that is incremented on each redirect.

**Updated `handle_club_call()` signature:**

```python
# Query is already imported at the top of ivr_webhook.py
@router.post("/club-call")
async def handle_club_call(
    request: Request,
    db: AsyncSession = Depends(get_db),
    attempt: int = Query(default=1),   # ← new: 1 = first presentation, 2 = replay
):
```

**Updated `<Gather>` in `handle_club_call()`:**

```python
# Pass attempt to club-select so it knows whether this is a first or second press
action = f"{webhook_base}/ivr/club-select/{club_id}?attempt={attempt}"

twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Gather numDigits="1" action="{action}" method="POST" timeout="10">
    {_play(base_url, ivr_greeting, voice, model, provider)}
    <Pause length="0.5"/>
    {_play(base_url, "Please select a course.", voice, model, provider)}
    <Pause length="0.5"/>
{options}    <Pause length="0.5"/>
    {_play(base_url, "Please make your selection now.", voice, model, provider)}
  </Gather>
  {_timeout_fallback(webhook_base, attempt, voice, model, provider)}
</Response>"""
```

**`_timeout_fallback()` helper:**

```python
def _timeout_fallback(webhook_base: str, attempt: int, voice: str, model: str, provider: str) -> str:
    """TwiML fragment rendered when <Gather> times out (no digit pressed)."""
    if attempt == 1:
        # AC2 — first timeout: replay the menu
        return f'<Redirect method="POST">{webhook_base}/ivr/club-call?attempt=2</Redirect>'
    else:
        # AC4 — second timeout: apology + end call
        return _play(webhook_base, "We're sorry, we didn't receive your selection. Goodbye.", voice, model, provider)
```

**Updated `handle_club_selection()` signature:**

```python
@router.post("/club-select/{club_id}")
async def handle_club_selection(
    club_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
    attempt: int = Query(default=1),   # ← new: forwarded from action URL
):
```

**Updated invalid-digit handler in `handle_club_selection()`:**

```python
except (ValueError, AssertionError):
    webhook_base = (settings.BOT_WEBHOOK_BASE_URL or f"{request.url.scheme}://{request.url.netloc}").rstrip("/")
    voice = (
        await _get_setting(db, "tts_voice", "")
        or await _get_setting(db, "openai_tts_voice", settings.OPENAI_TTS_VOICE)
    )
    model    = await _get_setting(db, "tts_model",    "tts-1")  or "tts-1"
    provider = await _get_setting(db, "tts_provider", "openai") or "openai"

    if attempt == 1:
        # AC3 — first invalid: replay the menu
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  {_play(webhook_base, "That wasn't a valid option. Let me repeat the menu.", voice, model, provider)}
  <Redirect method="POST">{webhook_base}/ivr/club-call?attempt=2</Redirect>
</Response>"""
    else:
        # AC3 — second invalid: apology + end call
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  {_play(webhook_base, "We're sorry, we could not process your selection. Goodbye.", voice, model, provider)}
</Response>"""

    return Response(content=twiml, media_type="application/xml")
```

---

## How the Attempt Counter Works

Twilio's `<Redirect method="POST">` sends a new POST to the redirect URL with the same `From`, `To`, `CallSid` form fields. `_validate_twilio_signature()` works correctly because Twilio signs redirected requests using the same auth token. The `?attempt=2` query string is included in the URL that the signature is computed against — Twilio handles this correctly.

**Complete interaction matrix after fix:**

| Presentation | Event | Outcome |
|---|---|---|
| 1st (attempt=1) | Valid digit | Connect to course (AC5) |
| 1st (attempt=1) | Invalid digit | "Let me repeat the menu." → redirect to attempt=2 (AC3) |
| 1st (attempt=1) | No input (10s timeout) | Redirect to attempt=2 (AC2) |
| 2nd (attempt=2) | Valid digit | Connect to course (AC5) |
| 2nd (attempt=2) | Invalid digit | "We're sorry... Goodbye." → call ends (AC3) |
| 2nd (attempt=2) | No input (10s timeout) | "We're sorry... Goodbye." → call ends (AC4) |

---

## Current Selection Flow (Annotated)

```
Twilio → POST /ivr/club-call
    │
    <Gather numDigits="1" action="/ivr/club-select/{club_id}" timeout="15">
    │   ← timeout is 15s, should be 10s                              ← AC2 ❌
    │   ← greeting does not include club name                        ← AC1 ❌
    │
    ├─ On timeout (no digit pressed):
    │   <Play> "We did not receive your selection. Goodbye."
    │   → call ends immediately                                       ← AC2/AC4 ❌ (should replay once)
    │
    └─ On digit pressed → POST /ivr/club-select/{club_id}
        │
        ├─ Valid digit → _connect_to_course()                         ← AC5 ✅
        │
        └─ Invalid digit:
            <Play> "Invalid selection. Please try again."
            <Redirect> /ivr/club-call  ← menu IS replayed            ← AC3 ⚠️ (works, but no limit — infinite loop)
                                          no attempt counter → "second invalid = apology" never fires
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `ivr_webhook.py` — `handle_club_call()` | Add `attempt: int = Query(default=1)` parameter | AC2, AC3, AC4 |
| 2 | `ivr_webhook.py` — `handle_club_call()` | Change `timeout="15"` → `timeout="10"` | AC2 |
| 3 | `ivr_webhook.py` — `handle_club_call()` | Inject `?attempt={attempt}` into the `action` URL | AC3 |
| 4 | `ivr_webhook.py` — `handle_club_call()` | Add `_timeout_fallback()` helper; use it in timeout slot: redirect on attempt=1, apology on attempt=2 | AC2, AC4 |
| 5 | `ivr_webhook.py` — `handle_club_call()` | Support `{club_name}` placeholder in `ivr_greeting` template; default to `"Welcome to {club_name}."` | AC1 |
| 6 | `ivr_webhook.py` — `handle_club_selection()` | Add `attempt: int = Query(default=1)` parameter | AC3 |
| 7 | `ivr_webhook.py` — `handle_club_selection()` | Replace unconditional `<Redirect>` with: attempt=1 → redirect to attempt=2; attempt=2 → apology + end | AC3 |
| 8 | New Alembic migration (e.g. `0016_update_ivr_greeting.py`) | `UPDATE system_settings SET value='Welcome to {club_name}.' WHERE key='ivr_greeting'` | AC1 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Caller hears club name and numbered list | ✅ After items 5, 8 |
| AC2 | 10-second timeout; menu replayed once on no input | ✅ After items 2, 4 |
| AC3 | Invalid digit → replay once (works today); second invalid → apology + end (missing) | ✅ After items 6, 7 |
| AC4 | No digit after second menu → apology + end | ✅ After items 1, 4 |
| AC5 | Valid selection → AI pipeline for chosen course | ✅ Already done |
| AC6 | Course identifier stored in call session | ✅ Already done |
