# Story 012 — CCAI-360: Real-Time Voice Conversation Pipeline

**Jira Epic:** [CCAI-339 — EPIC 3: Call Handling](https://clubcaddie.atlassian.net/browse/CCAI-339)
**Jira Story:** [CCAI-360 — Real-Time Voice Conversation Pipeline](https://clubcaddie.atlassian.net/browse/CCAI-360)
**Type:** Story
**Priority:** Not specified
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

This is the core of LooperVoice: the Pipecat-based AI voice pipeline that runs for the entire duration of a caller's session with a course. It covers speech transcription, AI response generation, TTS playback, barge-in handling, caller identification, inactivity timeouts, maximum call duration, and graceful failure recovery.

This story is **Python-only**. Angular and ASP.NET are not involved in the active call pipeline — they only configure the IVR setup. Once Twilio opens the WebSocket, the Python server owns the call entirely.

**Primary files:**
- `D:\LooperVoice\server\bot.py` — pipeline assembly, session lifecycle, event handlers
- `D:\LooperVoice\server\tools.py` — LLM tool definitions and POS API handlers
- `D:\LooperVoice\server\golfler_client.py` — async HTTP client for GolferWebAPI
- `D:\LooperVoice\server\routers\ivr_webhook.py` — `bot_websocket()` entry point

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Pipeline starts when caller connects to a course; runs until call ends or terminated | ✅ Done |
| AC2 | Golfer speech transcribed to text in real time and passed to the AI | ✅ Done |
| AC3 | AI generates response → TTS → played back to caller | ✅ Done |
| AC4 | Caller speaks while AI responds → AI stops and listens (barge-in) | ✅ Done |
| AC5 | Course context (name, hours, timezone, rates, policies) fetched from POS at session start | ⚠️ Partial |
| AC6 | Returning caller matched by phone → greeted by name | ✅ Done |
| AC7 | New or unrecognised caller → generic greeting using course name | ✅ Done |
| AC8 | No speech for 15 seconds → AI asks "Are you still there?" | ❌ Missing |
| AC9 | Silence continues 15 more seconds after prompt → AI says goodbye and ends call | ❌ Missing |
| AC10 | Max call duration 10 min; 9-min warning; 10-min forced end | ❌ Missing |
| AC11 | Max call duration configurable via environment variable | ❌ Missing |
| AC12 | STT service fails mid-call → AI apologises and ends call cleanly | ❌ Missing |
| AC13 | AI service fails mid-call → AI apologises and ends call cleanly | ❌ Missing |
| AC14 | Pipeline closes cleanly on call end; no orphaned connections | ⚠️ Partial |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `run_bot()`, all event handlers |
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — LLM tool handlers |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — GolferWebAPI client |
| Python LooperVoice | `D:\LooperVoice\server` | `routers/ivr_webhook.py` — `bot_websocket()` |

---

## What Is Done

### AC1 — Pipeline lifecycle ✅

**File:** `D:\LooperVoice\server\bot.py` lines 176–516, `D:\LooperVoice\server\routers\ivr_webhook.py` lines 399–498

`bot_websocket()` is the FastAPI WebSocket handler that Twilio connects to. It calls `run_bot()` which assembles the Pipecat pipeline and runs it:

```python
runner = PipelineRunner(handle_sigint=False)
await runner.run(task)   # blocks until pipeline terminates
```

Three termination paths:
1. `on_client_disconnected` → `task.cancel()` — caller hangs up
2. `end_call` tool → `asyncio.sleep(5.0)` + `task.cancel()` — bot says goodbye and hangs up
3. Unhandled pipeline exception — task is cancelled by Pipecat's error propagation

After `runner.run()` returns, the session is cleaned up: `call_log_service.release_call(call_sid)`.

---

### AC2 — Real-time speech transcription ✅

**File:** `D:\LooperVoice\server\bot.py` lines 218–234, 323–334

```python
pipeline = Pipeline([
    transport.input(),   # raw audio from Twilio (8kHz μ-law)
    stt_meter,           # counts audio seconds for billing
    stt,                 # Deepgram streaming OR OpenAI Whisper VAD-gated
    user_aggregator,     # buffers partials + VAD end-of-speech → complete turn
    llm,                 # GPT-4o receives complete user turns
    ...
])
```

**Deepgram** (default): audio streams continuously; partials arrive as speech is detected; `user_aggregator` waits for VAD end-of-speech to emit a complete `UserTurnStoppedMessage` to the LLM.

**OpenAI Whisper** (alternative): `SileroVADAnalyzer` gates audio — only VAD-detected speech segments are submitted to the Whisper API. Not streaming but functionally real-time from the caller's perspective.

Provider is configured via `system_settings.stt_provider` key (DB-configurable).

---

### AC3 — AI response → TTS → caller ✅

**File:** `D:\LooperVoice\server\bot.py` lines 239–268, 270–282

```python
pipeline = Pipeline([
    ...
    llm,                    # GPT-4o: text tokens OR tool calls
    tts,                    # Cartesia / OpenAI TTS / ElevenLabs → audio chunks
    transport.output(),     # audio chunks → Twilio WebSocket → caller
    audio_buffer,           # taps merged audio for WAV recording
    assistant_aggregator,   # collects full response → adds to context
])
```

The LLM receives the full conversation history + tool list on every turn. When it decides to speak (not call a tool), it emits text tokens that flow directly into the TTS service. TTS begins streaming audio before the full response is generated, minimising latency.

TTS provider is DB-configurable (`system_settings.tts_provider`: `cartesia` | `openai` | `elevenlabs`). Voice, model, and API key are also DB-configurable.

---

### AC4 — Barge-in (caller interrupts AI) ✅

**File:** `D:\LooperVoice\server\bot.py` lines 303–308, 320–323

```python
user_aggregator, assistant_aggregator = LLMContextAggregatorPair(
    context,
    user_params=LLMUserAggregatorParams(
        vad_analyzer=SileroVADAnalyzer(sample_rate=audio_sample_rate),
    ),
)
```

`SileroVADAnalyzer` continuously processes the inbound audio even during TTS playback. When it detects the caller speaking mid-response, it generates an interruption event that propagates through the Pipecat pipeline, cancelling the current TTS stream. The partially-spoken response is discarded and the caller's new input is processed as the next turn.

This is Pipecat's native barge-in behavior — no explicit `allow_interruptions` flag is needed; the VAD in `user_aggregator` drives it automatically.

---

### AC6 — Returning caller greeted by name ✅

**File:** `D:\LooperVoice\server\bot.py` lines 385–423

In `on_client_connected`, before the bot speaks its first word:

```python
customers = await client.search_customer(caller_number)
# also tries national format (strips country code) if E.164 fails
if customers:
    c = customers[0]
    first_name = c.get("first_name", "").strip()
    customer_id = c.get("customer_id")
    golfer_id = c.get("golfer_id", 0)
    email = c.get("email", "")
    seed_message = (
        f"The caller is identified as {first_name} "
        f"(customer_id={customer_id}, golfer_id={golfer_id}, email={email}). "
        f"Say exactly: 'Welcome to {course_name}, {first_name}! How can I help you today?'"
    )
```

The POS lookup uses `GET /api/Customer/Search` via `GolflerClient.search_customer()`. It tries the full E.164 number first (`+14085551234`), then strips the country code and tries the national number (`4085551234`) via the `phonenumbers` library. Both attempts run before the first `LLMRunFrame` is queued, so the caller is identified before the bot speaks.

---

### AC7 — Unknown caller → generic greeting ✅

**File:** `D:\LooperVoice\server\bot.py` lines 410–416

```python
else:
    seed_message = (
        f"The caller's phone number was not found in the system. "
        f"Say exactly: 'Thank you for calling {course_name}. "
        f"I'm your golf assistant. Could I get your name or email to pull up your account?'"
    )
```

Unknown callers hear a generic greeting that uses the course name and asks for their name or email. The LLM can then call the `lookup_customer` tool to identify them.

---

## What Is Missing

### Gap 1 — AC5: Course Context Is Cached, Not Live; Key Fields Missing from System Prompt

**File:** `D:\LooperVoice\server\bot.py` lines 201–216

**Sub-gap 1a — Course context comes from the registry cache, not a live POS fetch**

The Jira AC says context is "fetched from the POS at the start of every session". The current architecture is stateless: `course_name`, `club_name`, and `timezone` come from `IvrPhoneRegistry.info` (JSONB cached at provision time), passed via Twilio Stream Parameters:

```python
ctx = course_context or {}          # populated from Stream Parameters in bot_websocket()
club_name  = ctx.get("club_name", "")
course_name = ...                   # resolved from ctx["course_name"] or club_name
```

These values were correct when the number was provisioned. If the club's name changes or a course is renamed in the POS, the bot keeps using the old values until the admin re-activates.

**Sub-gap 1b — Operating hours not in the system prompt**

The system prompt is:

```python
BASE_SYSTEM_PROMPT = """You are a golf course assistant for {course_name} at {club_name}.
You help callers book, modify, or cancel tee times.
Today is {today}.
...
"""
```

It does NOT include operating hours. `GolflerClient.get_tee_settings()` exists and returns `{ interval_minutes, start_time, end_time, max_players }` from `POST /api/Course/TeeSettings`. This data IS accessible but is never fetched at session start and injected into the system prompt. Instead, it's exposed only as the `get_tee_schedule_info` tool — the LLM can fetch it reactively when the caller asks, but the AI does not know the operating hours before being asked.

**Sub-gap 1c — Timezone not applied to `today` date**

```python
today = datetime.date.today().strftime("%A, %B %d, %Y")
```

This uses the **server's local date** (UTC in production Docker), not the course's timezone. The course timezone is available in `ctx.get("timezone", "America/New_York")` but is never applied. For a club in US/Pacific (UTC-8), calls placed between midnight UTC and midnight Pacific receive the wrong date.

**Sub-gap 1d — Rates and policies not in system prompt**

Pricing is per-slot and date-dependent; it cannot be meaningfully injected at session start. But a brief context line ("green fees typically range from $X to $Y") would help the AI respond to "how much does it cost?" without forcing a slot-availability call. No mechanism exists for this.

**Fixes:**

**Fix 1a — Fetch `get_tee_settings()` at session start and inject into system prompt:**

```python
# In on_client_connected, run in parallel with search_customer
schedule_info = {}
try:
    settings_data, customers = await asyncio.gather(
        client.get_tee_settings(),
        client.search_customer(caller_number) if caller_number else asyncio.coroutine(lambda: [])()
    )
    schedule_info = settings_data
except Exception:
    pass

# Inject into system_prompt before LLMRunFrame
if schedule_info:
    hours_context = (
        f"Operating hours: {schedule_info['start_time'][:5]} – {schedule_info['end_time'][:5]}. "
        f"Tee time interval: every {schedule_info['interval_minutes']} minutes. "
        f"Max players per slot: {schedule_info['max_players']}."
    )
    context.add_message({"role": "system", "content": hours_context})
```

**Fix 1b — Apply course timezone to `today`:**

```python
import zoneinfo
_tz = zoneinfo.ZoneInfo(ctx.get("timezone", "America/New_York"))
today = datetime.datetime.now(_tz).strftime("%A, %B %d, %Y")
```

---

### Gap 2 — AC8, AC9: No Inactivity / Silence Detection

**File:** `D:\LooperVoice\server\bot.py` — `run_bot()`, no inactivity logic exists

There is no timer that detects caller silence between turns. If a caller stops responding (distracted, on hold, connectivity issue), the bot sits silently forever. AC8 requires the AI to ask "Are you still there?" after 15 seconds. AC9 requires it to say goodbye after 15 more seconds.

**Fix — background silence watcher using `asyncio.Task`:**

```python
# In run_bot(), after pipeline and task are assembled:
_last_speech_ts: list[float] = [0.0]   # set to now when pipeline starts
_silence_warned: list[bool]  = [False]
_silence_task: list[asyncio.Task | None] = [None]

async def _silence_watcher():
    """Fires 'are you still there?' at 15s silence, goodbye at 30s."""
    while True:
        await asyncio.sleep(5.0)
        elapsed = time.monotonic() - _last_speech_ts[0]

        if not _silence_warned[0] and elapsed >= 15.0:
            # AC8 — first silence prompt
            _silence_warned[0] = True
            context.add_message({
                "role": "user",
                "content": "The caller has been silent for 15 seconds. Ask warmly: 'Are you still there?'"
            })
            await task.queue_frames([LLMRunFrame()])

        elif _silence_warned[0] and elapsed >= 30.0:
            # AC9 — no response to prompt → goodbye
            context.add_message({
                "role": "user",
                "content": "The caller has not responded. Say 'It seems you've stepped away. Thank you for calling. Goodbye!' then call end_call."
            })
            await task.queue_frames([LLMRunFrame()])
            break

@transport.event_handler("on_client_connected")
async def on_client_connected(transport, _ws_client):
    _last_speech_ts[0] = time.monotonic()
    _silence_task[0] = asyncio.create_task(_silence_watcher())
    ...existing code...

@user_aggregator.event_handler("on_user_turn_stopped")
async def on_user_turn_stopped(aggregator, strategy, message):
    # Reset silence clock on every user utterance
    _last_speech_ts[0] = time.monotonic()
    _silence_warned[0] = False
    ...existing transcript logging code...

@transport.event_handler("on_client_disconnected")
async def on_client_disconnected(transport, client):
    if _silence_task[0] and not _silence_task[0].done():
        _silence_task[0].cancel()
    await task.cancel()
```

The watcher polls every 5 seconds (cheap) and acts at 15s and 30s boundaries. Resetting `_last_speech_ts[0]` on every `on_user_turn_stopped` ensures any caller speech restarts the clock.

---

### Gap 3 — AC10, AC11: No Maximum Call Duration Limit

**File:** `D:\LooperVoice\server\bot.py` — `run_bot()`, no duration timer

There is no maximum call duration. A call can run indefinitely. AC10 requires a 1-minute warning at 9 minutes and forced termination at 10 minutes. AC11 requires the limit to be configurable via environment variable.

**No `MAX_CALL_DURATION_SECS` env var exists anywhere in the codebase.**

**Fix — add duration watcher and env var:**

In `config.py` or `bot.py`:
```python
MAX_CALL_DURATION_SECS = float(os.getenv("MAX_CALL_DURATION_SECS", "600"))  # default 10 min
```

In `run_bot()`, launched inside `on_client_connected`:

```python
async def _max_duration_watcher():
    warning_at = MAX_CALL_DURATION_SECS - 60.0   # 9 minutes = 540s
    end_at     = MAX_CALL_DURATION_SECS            # 10 minutes = 600s

    # AC10 — 9-minute warning
    await asyncio.sleep(warning_at)
    context.add_message({
        "role": "user",
        "content": (
            "Inform the caller that you have about one minute remaining on this call. "
            "Say: 'Just a heads up — we're coming up on our time limit. I can wrap up what we're doing.'"
        )
    })
    await task.queue_frames([LLMRunFrame()])

    # AC10 — 10-minute forced end
    await asyncio.sleep(60.0)
    context.add_message({
        "role": "user",
        "content": (
            "The maximum call duration has been reached. Say: "
            "'I'm sorry, we've reached the end of our call time. "
            "Please call back and I'll be happy to continue helping you. Goodbye!' "
            "Then call end_call."
        )
    })
    await task.queue_frames([LLMRunFrame()])

@transport.event_handler("on_client_connected")
async def on_client_connected(transport, _ws_client):
    _silence_task[0] = asyncio.create_task(_silence_watcher())
    _duration_task   = asyncio.create_task(_max_duration_watcher())
    ...
```

Both tasks must be cancelled in `on_client_disconnected` to avoid tasks firing after call end.

---

### Gap 4 — AC12, AC13: No Graceful Recovery from Service Failures

**File:** `D:\LooperVoice\server\bot.py` — `runner.run(task)`, no error recovery

When Deepgram drops (AC12) or OpenAI returns a 5xx (AC13), Pipecat's pipeline processor raises an exception. The task is cancelled and the WebSocket closes — the caller is simply disconnected with no explanation.

No `try/except` around the pipeline, no injected apology, no Twilio API call to play a fallback message.

**Current behavior:**
```python
runner = PipelineRunner(handle_sigint=False)
await runner.run(task)   # if pipeline crashes → WebSocket closes silently
```

**Fix — wrap `runner.run()` with error detection and Twilio fallback:**

```python
import traceback
from twilio.rest import Client as TwilioClient

_APOLOGY_TWIML = """<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>We're sorry, we're experiencing a technical issue. Please call back in a few moments. Goodbye.</Say></Response>"""

try:
    runner = PipelineRunner(handle_sigint=False)
    await runner.run(task)
except Exception as e:
    logger.error(f"Pipeline crashed for call {call_sid}: {e}\n{traceback.format_exc()}")

    # Best-effort: tell Twilio to redirect the call to the apology TwiML
    if call_sid and account_sid and auth_token:
        try:
            twilio_client = TwilioClient(account_sid, auth_token)
            twilio_client.calls(call_sid).update(
                twiml=_APOLOGY_TWIML
            )
        except Exception as twilio_err:
            logger.error(f"Could not send Twilio apology TwiML: {twilio_err}")
```

When the pipeline fails, Twilio receives a `calls.update(twiml=...)` redirect that plays the apology and ends the call. This works because even if the WebSocket is closed, the Twilio call session remains alive until Twilio receives a termination TwiML.

Note: distinguishing STT failure (AC12) from LLM failure (AC13) requires Pipecat to expose exception types from specific processors. Currently, both cases would use the same generic apology. Pipecat's exception types (`DeepgramError`, `OpenAIError`) could be caught separately to customise the apology message.

---

### Gap 5 — AC14: GolflerClient HTTP Connections Not Closed

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` — `bot_websocket()` lines 469, 488–498

`golfler_from_course()` creates a `GolflerClient` with a fresh `httpx.AsyncClient` (10-second timeout, keep-alive enabled) per call:

```python
golfler_client = golfler_from_course(course_ns)

await run_bot(
    transport=transport,
    golfler_client=golfler_client,
    ...
)
# ← golfler_client.close() is never called here
```

`GolflerClient.close()` exists (`golfler_client.py` line 743):
```python
async def close(self):
    await self._client.aclose()
```

But it is never called after `run_bot()` returns. Each completed call leaves an `httpx.AsyncClient` in memory with its connection pool open. Python GC will eventually collect it, but this is not deterministic and will cause connection pool exhaustion under load.

**Fix — close in `bot_websocket()` after run_bot returns:**

```python
try:
    await run_bot(
        transport=transport,
        golfler_client=golfler_client,
        ...
    )
finally:
    await golfler_client.close()   # always close, even on crash
```

---

## Pipeline Architecture (Current State Annotated)

```
Twilio WebSocket → bot_websocket()
    │
    golfler_from_course()  → GolflerClient (httpx.AsyncClient per call)
    ↓
    run_bot()
    │
    ┌─ Pipeline ──────────────────────────────────────────────────────────────┐
    │  transport.input()                                                       │
    │      │   raw 8kHz μ-law audio from Twilio                               │
    │  stt_meter        ← counts audio seconds (Deepgram billing)             │
    │      │                                                                   │
    │  stt (Deepgram or Whisper)       ← AC2 ✅                               │
    │      │   transcribed text                                                │
    │  user_aggregator (SileroVAD)     ← AC4 barge-in ✅                     │
    │      │   complete user turns                                             │
    │  llm (GPT-4o)                    ← AC3 ✅ / AC12/AC13 ❌ (no recovery) │
    │      │   text tokens or tool calls                                       │
    │  tts (Cartesia/OpenAI/ElevenLabs) ← AC3 ✅                             │
    │      │   audio chunks                                                    │
    │  transport.output()  → Twilio → caller                                  │
    │  audio_buffer (recording)                                                │
    │  assistant_aggregator                                                    │
    └─────────────────────────────────────────────────────────────────────────┘
    │
    Events:
    │   on_client_connected:
    │       create_call_log() ✅
    │       search_customer() → greeting seed → LLMRunFrame ← AC6/AC7 ✅
    │       [silence watcher: NOT started]    ← AC8/AC9 ❌
    │       [duration watcher: NOT started]   ← AC10/AC11 ❌
    │
    │   on_user_turn_stopped:
    │       log transcript turn ✅
    │       [silence timer reset: NOT done]   ← AC8 ❌
    │
    │   on_client_disconnected:
    │       task.cancel() ✅
    │
    │   on_audio_data (disconnect):
    │       save WAV recording ✅
    │       finalize_call() ✅
    │
    runner.run(task) ← no exception handling   ← AC12/AC13 ❌
    call_log_service.release_call() ✅
    golfler_client.close() NOT CALLED          ← AC14 ⚠️
```

---

## AC5 Deep Dive: What the System Prompt Contains vs What AC5 Requires

| Context Field | AC5 Requires | Current State | Source |
|---|---|---|---|
| `course_name` | ✅ Fetch from POS | In prompt — from cached registry | `IvrPhoneRegistry.info` |
| `club_name` | ✅ Fetch from POS | In prompt — from cached registry | `IvrPhoneRegistry.info` |
| `timezone` | ✅ Fetch from POS | Stored in context, NOT applied to `today` date | `IvrPhoneRegistry.info` |
| Operating hours | ✅ Fetch from POS | Not in prompt; available via `get_tee_schedule_info` tool (reactive only) | `GolflerClient.get_tee_settings()` |
| Rates/pricing | In AC5 scope | Not in prompt; per-slot via `get_available_slots` (reactive) | `GolflerClient.get_available_slots()` |
| Policies | In AC5 scope | Not in prompt; no POS API exists for policies | — |

The `today` date bug is the most impactful: a club in US/Pacific on a Pacific evening will have the bot confidently tell callers the wrong date (tomorrow's date from UTC perspective).

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `bot.py` — `run_bot()` | Apply course timezone to `today`: `datetime.datetime.now(ZoneInfo(ctx["timezone"]))` | AC5 |
| 2 | `bot.py` — `on_client_connected` | Fetch `get_tee_settings()` in parallel with `search_customer()`; inject hours into system context | AC5 |
| 3 | `bot.py` — `run_bot()` | Add `_silence_watcher()` async task; start in `on_client_connected`; cancel in `on_client_disconnected` | AC8, AC9 |
| 4 | `bot.py` — `on_user_turn_stopped` | Reset `_last_speech_ts[0]` and `_silence_warned[0]` on every user utterance | AC8, AC9 |
| 5 | `bot.py` or `config.py` | Add `MAX_CALL_DURATION_SECS = float(os.getenv("MAX_CALL_DURATION_SECS", "600"))` | AC11 |
| 6 | `bot.py` — `run_bot()` | Add `_max_duration_watcher()` async task; start in `on_client_connected`; send 9-min warning + 10-min forced end | AC10 |
| 7 | `bot.py` — `runner.run(task)` | Wrap in `try/except`; on exception, call `twilio_client.calls(call_sid).update(twiml=apology)` | AC12, AC13 |
| 8 | `routers/ivr_webhook.py` — `bot_websocket()` | Wrap `run_bot()` in `try/finally`; call `await golfler_client.close()` in `finally` | AC14 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Pipeline starts on connect; runs until terminated | ✅ Already done |
| AC2 | Real-time STT → AI | ✅ Already done |
| AC3 | AI response → TTS → caller | ✅ Already done |
| AC4 | Barge-in: caller interrupts AI | ✅ Already done (Pipecat VAD native) |
| AC5 | Course context in AI ground truth; timezone-correct date; operating hours in prompt | ✅ After items 1, 2 (hours/timezone); rates/policies remain reactive |
| AC6 | Returning caller greeted by name | ✅ Already done |
| AC7 | Unknown caller generic greeting | ✅ Already done |
| AC8 | 15-second silence → "Are you still there?" | ✅ After items 3, 4 |
| AC9 | 30 total seconds silence → goodbye + end call | ✅ After items 3, 4 |
| AC10 | 10-min max; 9-min warning; 10-min forced end | ✅ After item 6 |
| AC11 | Max duration configurable via `MAX_CALL_DURATION_SECS` env var | ✅ After item 5 |
| AC12 | STT failure → apology + clean end | ✅ After item 7 (generic apology; STT-specific message needs Pipecat exception types) |
| AC13 | AI failure → apology + clean end | ✅ After item 7 |
| AC14 | Clean close; no orphaned HTTP connections | ✅ After item 8 |
