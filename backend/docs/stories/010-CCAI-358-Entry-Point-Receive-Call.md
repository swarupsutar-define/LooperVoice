# Story 010 — CCAI-358: Entry Point — Receive Call, Identify Club, Start Session

**Jira Epic:** [CCAI-339 — EPIC 3: Call Handling](https://clubcaddie.atlassian.net/browse/CCAI-339)
**Jira Story:** [CCAI-358 — Entry Point — Receive Call, Identify Club, Start Session](https://clubcaddie.atlassian.net/browse/CCAI-358)
**Type:** Story
**Priority:** P3 — Important
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration` (entry-point code lives here)
**Date Documented:** 2026-06-13

---

## What This Story Is About

When a caller dials a club's Twilio number, LooperVoice must identify which club it is, validate the request is genuinely from Twilio, determine which courses are active, and route the caller — directly to the AI bot if exactly one course is enabled, to a digit-selection menu if multiple courses are enabled, or to an apology message if no courses are enabled.

This story covers the Python webhook layer only. The Angular/ASP.NET admin panel is not involved in the live call path — by design, all club and course config is read from `IvrPhoneRegistry` at call time. There are no live POS API calls during call setup.

**Call chain (stateless):** Twilio → `POST /ivr/club-call` (Python) → IvrPhoneRegistry lookup → TwiML routing → `wss://.../ivr/ws/{course_id}/{call_sid}` (Pipecat bot)

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Twilio signature validated; invalid requests rejected immediately with 403 | ✅ Done |
| AC2 | Dialled number (`To`) looked up in `IvrPhoneRegistry`; club, env, and course config resolved from registry | ✅ Done |
| AC3 | No active registry entry for dialled number → apology TwiML, call ends | ✅ Done |
| AC4 | POS client scoped to club's environment (using `dc_base_url` from registry) created and passed to bot | ✅ Done |
| AC5 | Pro shop phone fetched from POS and stored in bot session | ❌ Missing |
| AC6 | Bot session holds: POS client, `club_id`, `env_name`, `caller_number`, `called_number`, `call_sid`; call log created on connect | ⚠️ Partial |
| AC7 | If POS is unreachable at call entry → "temporarily unavailable" TwiML, call ends | ❌ Missing |
| AC8 | Exactly one enabled course → caller connected directly to AI pipeline | ✅ Done |
| AC9 | Two or more enabled courses → digit-selection menu via `<Gather>` | ✅ Done |
| AC10 | No enabled courses → apology TwiML, call ends | ✅ Done |
| AC11 | Time from call receipt to first audio ≤ 3 seconds | ⚠️ Partial |
| AC12 | Call session held in-memory (single-instance); multi-instance requires distributed store — Phase 1 limitation documented | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `routers/ivr_webhook.py` — `handle_club_call()`, `bot_websocket()` |
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `run_bot()`, `on_client_connected` |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — `golfler_from_course()` |

---

## What Is Done

### AC1 — Twilio signature validation ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 142–156 and 207–220

`_validate_twilio_signature()` reads `X-Twilio-Signature`, reconstructs the public URL using `BOT_WEBHOOK_BASE_URL` (required because Docker internal IP differs from Twilio's view of the URL), and calls Twilio's own `RequestValidator`:

```python
def _validate_twilio_signature(request: Request, form_data: dict, auth_token: str) -> bool:
    validator = RequestValidator(auth_token)
    signature = request.headers.get("X-Twilio-Signature", "")
    webhook_base = (settings.BOT_WEBHOOK_BASE_URL or "").rstrip("/")
    if webhook_base:
        url = f"{webhook_base}{request.url.path}"
        if request.url.query:
            url += f"?{request.url.query}"
    else:
        url = str(request.url)
    return validator.validate(url, form_data, signature)
```

Called at the top of `handle_club_call()` before any DB query:

```python
auth_token = await _get_setting(db, "twilio_auth_token", settings.TWILIO_AUTH_TOKEN)
if not _validate_twilio_signature(request, form_data, auth_token):
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Twilio signature")
```

The Twilio `auth_token` is read from `system_settings` (DB-configurable), falling back to the environment variable. Validation happens before the registry lookup, before any DB write, before any TTS audio is generated.

The same validation is applied in `handle_club_selection()` (the digit-response handler) and `handle_call_status()` (the end-of-call callback).

---

### AC2 — Registry lookup by dialled number ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 164–174

```python
async def _get_registry_by_phone(phone: str, db: AsyncSession) -> IvrPhoneRegistry | None:
    result = await db.execute(
        select(IvrPhoneRegistry)
        .where(
            IvrPhoneRegistry.phone_number == phone,
            IvrPhoneRegistry.info["status"].astext == "number_registered",
        )
        .limit(1)
    )
    return result.scalars().first()
```

The lookup matches on `phone_number` (E.164 format, e.g. `+14085551234`) AND `info.status == "number_registered"`. A row in `search_initiated` or `released` state will not match — only active, confirmed registrations are returned.

From the matched row, `handle_club_call()` extracts:

```python
info = row.info or {}
club_id   = info.get("club_id",   0)
club_name = info.get("club_name", "")
env_name  = info.get("env_name",  "")
enabled   = _enabled_courses(row)   # sorted list of enabled course dicts
dc_base_url = info.get("dc_base_url", "")
```

All config comes from `IvrPhoneRegistry.info` (JSONB), which was populated at provision time. No live POS call is made during this step.

---

### AC3 — No registry entry → apology, call ends ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 32–33, 226–228

```python
_twiml_error = """<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>Sorry, this service is not currently available. Please try again later.</Say></Response>"""
```

Applied immediately after the registry lookup:

```python
row = await _get_registry_by_phone(to_number, db)
if not row:
    return Response(content=_twiml_error, media_type="application/xml")
```

Twilio plays the `<Say>` text and ends the call. No bot session is started, no DB is written.

---

### AC4 — POS client scoped to club environment ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 463–469

Course context — including `dc_base_url` (the club's POS endpoint) — is passed as Twilio Stream Parameters in `_connect_to_course()`. The WebSocket handler `bot_websocket()` reconstructs the POS client from those parameters:

```python
course_ns = SimpleNamespace(
    pos_api_key=None,
    pos_course_id=pos_course_id,
    pos_web_api_url=dc_base_url or None,
    pos_club_id=club_id,
)
golfler_client = golfler_from_course(course_ns)
```

`golfler_from_course()` creates a `GolflerClient` configured to hit that specific club's POS URL. Each call gets a fresh client bound to that club's `dc_base_url` — there is no cross-club client sharing. The client is passed to `run_bot()` where it remains for the lifetime of the call session.

This is the stateless design: `dc_base_url` comes from `IvrPhoneRegistry.info` (populated at activation time), so there is no need for a live POS lookup during call setup.

---

### AC6 — Session context stored ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 399–498, `D:\LooperVoice\server\bot.py` lines 176–516

Everything the bot needs for the call is threaded through as parameters to `run_bot()`:

```python
await run_bot(
    transport=transport,
    audio_sample_rate=8000,
    golfler_client=golfler_client,     # POS client (AC4)
    course_context=course_context,     # club_name, course_name, env_name, TTS/STT config
    call_sid=call_sid,                 # Twilio call ID
    club_id=club_id,                   # club identifier
    course_id=pos_course_id,           # specific course
    caller_number=caller_number,       # From (caller phone)
    called_number=called_number,       # To (club's Twilio number)
)
```

`course_context` dict carries: `club_name`, `course_name`, `timezone`, `env_name`, `tts_provider`, `tts_model`, `tts_voice`, `tts_api_key`, `stt_provider`, `stt_api_key`.

Session start time is implicit — `call_log_service.create_call_log(...)` is called in the `on_client_connected` event handler, which fires the moment Twilio's media stream opens:

```python
@transport.event_handler("on_client_connected")
async def on_client_connected(transport, _ws_client):
    if call_sid is not None:
        await call_log_service.create_call_log(
            call_sid, club_id, course_id, caller_number, called_number,
            club_name=club_name,
            course_name=course_name,
            env_name=ctx.get("env_name", ""),
            tts_provider=tts_provider,
            tts_model=tts_model,
            stt_provider=stt_provider,
        )
```

The call log row's `created_at` (auto-timestamped) is the session start.

---

### AC8 — Single course → direct to AI pipeline ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 243–257

```python
if len(enabled) == 1:
    c = enabled[0]
    return _connect_to_course(
        pos_course_id=c["course_id"],
        club_id=club_id,
        club_name=club_name,
        course_name=c.get("course_name", ""),
        timezone=c.get("timezone", "America/New_York"),
        dc_base_url=dc_base_url,
        env_name=env_name,
        call_sid=call_sid,
        from_number=from_number,
        to_number=to_number,
        request=request,
    )
```

`_connect_to_course()` returns TwiML `<Connect><Stream>` pointing to `wss://.../ivr/ws/{course_id}/{call_sid}`. Twilio opens the WebSocket immediately, `bot_websocket()` picks up the stream parameters, and the Pipecat pipeline starts.

---

### AC9 — Multiple courses → digit-selection menu ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 259–292

Courses are sorted by name alphabetically via `_enabled_courses()` so the menu order is consistent. A `<Gather>` element with `numDigits="1"` and 15-second timeout captures the caller's choice:

```python
option_lines = []
for i, c in enumerate(enabled, 1):
    course_name = c.get("course_name", f"Course {i}")
    option_lines.append(f"  {_play(base_url, f'For {course_name}, press {i}.', voice, model, provider)}")

twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Gather numDigits="1" action="{action}" method="POST" timeout="15">
    {_play(base_url, ivr_greeting, voice, model, provider)}
    <Pause length="0.5"/>
    {_play(base_url, "Please select a course.", voice, model, provider)}
    ...
{options}
  </Gather>
  {_play(base_url, "We did not receive your selection. Goodbye.", voice, model, provider)}
</Response>"""
```

TTS audio is fetched by Twilio from `GET /ivr/audio?text=...&voice=...&provider=...`. The audio endpoint caches rendered audio for 10 minutes keyed by `(provider, text, voice, model)` — subsequent calls to the same greeting return cached bytes with no external API call.

The greeting text is read from `system_settings` key `ivr_greeting`, falling back to `"Welcome to ClubCaddie Voice Assistance."` if not set. TTS provider, voice, and model are also read from `system_settings`.

If the digit press is invalid (not 1–N), `handle_club_selection()` plays "Invalid selection. Please try again." and `<Redirect>`s back to `/ivr/club-call`.

---

### AC10 — No enabled courses → apology, call ends ✅

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 236–239

```python
if not enabled:
    twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>Sorry, no courses are currently available. Please try again later.</Say></Response>"""
    return Response(content=twiml, media_type="application/xml")
```

Distinct from AC3 (no registry at all) — this case means the club has an active number but no courses are toggled on in `enable_course_ids`. Twilio plays the message and ends the call.

---

### AC12 — In-memory session, Phase 1 limitation ✅

**File:** `D:\LooperVoice\server\bot.py` lines 293, 382–383

Conversation history (`LLMContext`) is a plain Python list, local to each `run_bot()` invocation:

```python
context = LLMContext()   # new instance per call, not shared, not persisted
```

Call metadata (`_call_meta` in `call_log_service`) is a Python dict in the service singleton — not persisted across process restarts and not accessible from another process instance.

The `_tts_cache` (module-level dict in `ivr_webhook.py`) is also in-process — different instances have separate caches, so the caching benefit is per-instance only.

This is the documented Phase 1 constraint. To support horizontal scaling, `LLMContext` state would need to be externalised to Redis or another distributed store, and `_tts_cache` would need a shared CDN or Redis cache.

---

## What Is Missing

### Gap 1 — AC7: No POS Health Check at Call Entry

**Files:**
- `D:\LooperVoice\server\routers\ivr_webhook.py` — `bot_websocket()`
- `D:\LooperVoice\server\bot.py` — `on_client_connected`

**Current state:**

The stateless architecture defers all POS API calls to tool invocations during the conversation. `golfler_from_course()` instantiates the client without making any HTTP request. The first actual POS call is `client.search_customer(caller_number)` inside `on_client_connected`, which is wrapped in a silent fallback:

```python
try:
    customers = await client.search_customer(caller_number) if caller_number else []
    ...
except Exception as e:
    logger.warning(f"Auto-lookup failed: {e}")   # ← swallowed; call continues
```

If the club's POS (`dc_base_url`) is unreachable — wrong URL, service down, auth failure — the caller gets connected to the AI bot anyway, is greeted generically, and then every booking tool call fails. The caller has no indication the system cannot actually help them.

**Why AC7 is still required:**

AC7 specifies that POS failure at call entry should result in "temporarily unavailable" and call ends. A caller who cannot get help should not be kept on the line. In the stateless design, the natural enforcement point is the `on_client_connected` handler — a lightweight POS health probe before the bot speaks.

**Fix — add a proactive health check probe in `on_client_connected`:**

```python
@transport.event_handler("on_client_connected")
async def on_client_connected(transport, _ws_client):
    await audio_buffer.start_recording()

    # AC7 — probe POS reachability before bot speaks
    pos_ok = False
    try:
        customers = await client.search_customer(caller_number) if caller_number else []
        pos_ok = True
    except Exception as e:
        logger.error(f"POS unreachable for club {club_id} ({dc_base_url}): {e}")

    if not pos_ok:
        # End the call gracefully — Twilio will play this and hang up
        context.add_message({
            "role": "user",
            "content": (
                "The golf course booking system is temporarily unavailable. "
                "Say exactly: 'We're sorry, our booking system is temporarily unavailable. "
                "Please try again later or call the pro shop directly. Goodbye.' "
                "Then call end_call."
            )
        })
        await task.queue_frames([LLMRunFrame()])
        return   # ← skip customer-context seed; bot will say goodbye and hang up

    # Normal path — build customer-context seed message
    seed_message = "Please greet the caller warmly and ask how you can help."
    if customers:
        c = customers[0]
        ...  # existing name/ID logic
    ...
    context.add_message({"role": "user", "content": seed_message})
    await task.queue_frames([LLMRunFrame()])
```

This reuses the `search_customer` call that already runs — it is not an extra API round-trip. If the call succeeds, `customers` is used for the greeting exactly as today. If it fails, the bot is seeded with an apology instruction instead.

**Alternative — proactive ping before WebSocket upgrade:**

A lighter option is a pre-flight check in `bot_websocket()` before the transport is set up:

```python
# Quick reachability probe before connecting media stream
try:
    await asyncio.wait_for(golfler_client.ping(), timeout=3.0)
except Exception:
    # Close WebSocket; Twilio will fall through to the TwiML <Connect action> callback
    await websocket.close(code=1011)
    return
```

This requires `GolflerClient` to expose a lightweight `ping()` method (e.g. `GET /api/health` or any fast endpoint). It catches the failure before audio starts flowing, which is cleaner — but requires `GolflerClient` changes.

The `on_client_connected` approach (recommended) requires no `GolflerClient` changes and reuses existing code.

---

### Gap 2 — AC11: No Latency Measurement or SLA Enforcement

**Files:**
- `D:\LooperVoice\server\routers\ivr_webhook.py`
- `D:\LooperVoice\server\bot.py`

**Current state:**

The architecture is designed for low latency:
- Single-course path: `handle_club_call()` → `_connect_to_course()` → TwiML `<Connect><Stream>` with no TTS rendering. The first audio the caller hears is from the bot's LLM → TTS chain (not from the webhook handler itself).
- Multi-course path: Twilio fetches `<Play>` URLs from `/ivr/audio`. Responses are cached for 10 minutes, so warm cache hits are fast. Cold cache hits require a TTS API call (ElevenLabs: ~200ms, Cartesia: ~150ms, OpenAI: ~300ms).

However, there is no measurement of the time from `handle_club_call()` entering to first audio byte reaching the caller. For the single-course path, the "first audio" latency involves:
1. `handle_club_call()` webhook processing (fast — just DB + TwiML)
2. Twilio opening the WebSocket → `bot_websocket()` setup
3. Pipecat pipeline startup (transport, STT, TTS service init)
4. `on_client_connected` → customer lookup → `LLMRunFrame`
5. GPT-4o first token → TTS first audio chunk → Twilio plays it

Steps 3–5 are the dominant latency and are not measured. A slow LLM response or a cold TTS connection can easily exceed 3 seconds.

**What's needed:**

1. **Measure time to first audio**: Log `time.monotonic()` at `on_client_connected` start and again in `on_assistant_turn_stopped` for the first turn. Report the delta in the call log.

2. **Log slow starts**: If delta > 3 seconds, emit a warning log for alerting.

```python
# In on_client_connected (bot.py)
_connect_ts = time.monotonic()

# In on_assistant_turn_stopped (first turn only)
if call_log_service.get_turn_index(call_sid) == 0:
    first_audio_latency = time.monotonic() - _connect_ts
    logger.info(f"First audio latency: {first_audio_latency:.2f}s for call {call_sid}")
    if first_audio_latency > 3.0:
        logger.warning(f"AC11 SLA breach: first audio took {first_audio_latency:.2f}s (limit: 3.0s)")
```

3. **Persist to call log**: Add a `first_audio_latency_secs` column to the `call_logs` table (new Alembic migration) so latency trends can be queried.

This is instrumentation work — it doesn't change the call handling logic but makes the AC11 target measurable and alertable.

---

## Current Call Entry Flow (Annotated)

```
Twilio dials club number (e.g. +14085551234)
    │
    POST /ivr/club-call
    │
    _validate_twilio_signature()                               ← AC1 ✅
    if invalid → HTTP 403
    │
    _get_registry_by_phone(to_number)                         ← AC2 ✅
    if no row → <Say> "not available" + end call              ← AC3 ✅
    │
    _enabled_courses(row)  ← from IvrPhoneRegistry.info JSONB (no POS call)
    │
    ├─ len(enabled) == 0 → <Say> "no courses" + end call      ← AC10 ✅
    │
    ├─ len(enabled) == 1 → _connect_to_course()               ← AC8 ✅
    │       TwiML: <Connect><Stream url="wss://.../ivr/ws/{course_id}/{call_sid}">
    │              + Stream Parameters (club_id, env_name, dc_base_url, ...)
    │
    └─ len(enabled) >= 2 → <Gather> digit menu                ← AC9 ✅
            with <Play> TTS audio from /ivr/audio (cached)
            → digit pressed → POST /ivr/club-select/{club_id}
                → _connect_to_course() (same as above)
    │
    Twilio opens WebSocket: bot_websocket()
    │   Reads Stream Parameters → golfler_from_course()       ← AC4 ✅
    │   Reads system_settings (TTS/STT config)
    │   Creates TwilioFrameSerializer + FastAPIWebsocketTransport
    │   Calls run_bot(... golfler_client, course_context, call_sid, club_id, ...)
    │
    run_bot()
    │   Builds Pipecat pipeline: transport → STT → LLM → TTS → transport
    │
    on_client_connected
    │   ├─ call_log_service.create_call_log(...)               ← AC6 ✅ (session start)
    │   ├─ search_customer(caller_number)
    │   │   └─ if fails: logger.warning(...); continues        ← AC7 ❌ should end call
    │   └─ seeds LLMContext with greeting instruction
    │       → LLMRunFrame → GPT-4o → TTS → first audio        ← AC11 ⚠️ (no measurement)
    │
    In-memory LLMContext for duration of call                  ← AC12 ✅ (Phase 1 limit)
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `bot.py` — `on_client_connected` | Restructure: check `search_customer` result; if exception → seed bot with apology + `end_call` instruction; skip normal greeting | AC7 |
| 2 | `bot.py` — `on_client_connected` | Record `_connect_ts = time.monotonic()` at entry | AC11 |
| 3 | `bot.py` — `on_assistant_turn_stopped` | On first turn: compute `time.monotonic() - _connect_ts`, log delta, warn if > 3.0s | AC11 |
| 4 | Alembic migration | Add `first_audio_latency_secs FLOAT` column to `call_logs` table | AC11 |
| 5 | `bot.py` — `on_audio_data` | Pass `first_audio_latency_secs` to `call_log_service.finalize_call()` | AC11 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Twilio signature validated; invalid = 403 | ✅ Already done |
| AC2 | Dialled number → registry lookup (club, env, courses) | ✅ Already done |
| AC3 | No active registry → apology TwiML, call ends | ✅ Already done |
| AC4 | POS client scoped to club env, passed to bot | ✅ Already done |
| AC6 | Session holds: POS client, club_id, env_name, caller/called numbers, session start | ✅ Already done |
| AC7 | POS unreachable at call entry → "temporarily unavailable" + call ends | ✅ After item 1 |
| AC8 | 1 course → direct to AI pipeline | ✅ Already done |
| AC9 | 2+ courses → digit-selection menu | ✅ Already done |
| AC10 | 0 courses → apology TwiML, call ends | ✅ Already done |
| AC11 | First audio latency measured and logged; SLA breach warned | ✅ After items 2–5 |
| AC12 | In-memory session documented as Phase 1 limitation | ✅ Already done |
