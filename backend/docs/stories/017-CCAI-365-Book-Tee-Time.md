# Story 017 — CCAI-365: Tool: Book Tee Time

**Jira Epic:** [CCAI-341 — EPIC 5: Booking Tools (AI Function Calling)](https://clubcaddie.atlassian.net/browse/CCAI-341)
**Jira Story:** [CCAI-365 — Tool: Book Tee Time](https://clubcaddie.atlassian.net/browse/CCAI-365)
**Type:** Story
**Priority:** P3 - Important
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

`book_tee_time` is the final step of the booking flow. It must only run after the caller has explicitly confirmed the price (Story 016 prerequisite), must not double-book if called twice in the same call, must handle guest callers gracefully, must distinguish between a slot-taken failure (re-check availability) and a confirmation-step failure (contact pro shop), and must read back the confirmed booking details including the day name.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Tool only called after explicit verbal confirmation of time and price | ⚠️ Partial |
| AC2 | Customer and golfer identifiers taken from call session — AI does not pass them directly | ❌ Missing |
| AC3 | Guest callers: attempted as guest; if POS rejects, AI asks for name before retrying | ❌ Missing |
| AC4 | Idempotency: if booking already made for this slot in this call, return existing confirmation | ❌ Missing |
| AC5 | Two-step: slot lock then confirmation; if lock fails (slot taken), AI informs and re-runs availability | ⚠️ Partial |
| AC6 | If lock succeeds but confirmation fails, inform golfer and reference pro shop | ⚠️ Partial |
| AC7 | On success, booking ID and confirmation number stored in call session | ⚠️ Partial |
| AC8 | AI reads back: day, date, time, and confirmation number | ⚠️ Partial |
| AC9 | Booking appears in POS tee sheet in real time | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — `handle_book_tee_time()` (lines 263–352), `FunctionSchema("book_tee_time")` |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — `create_booking()`, `_validate_booking_intention()` |
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `run_bot()`, `on_client_connected` |

No Angular or ASP.NET changes required.

---

## What Is Done

### AC9 — Booking appears in POS tee sheet in real time ✅

**File:** `golfler_client.py` lines 397–429

When `POST /api/TeeTimesV2/TeeBookingOrder` returns `Status=1`, the POS immediately commits the booking to its database. The tee sheet reflects it in real time. This is POS-side behaviour — no LooperVoice changes needed.

---

### AC5 (partial) — Two-step booking flow exists ⚠️

**File:** `golfler_client.py` lines 397–429

`create_booking()` calls `_validate_booking_intention()` (slot lock) before `TeeBookingOrder` (confirmation):

```python
is_valid, intention_error = await self._validate_booking_intention(body)
if not is_valid:
    return {"success": False, "message": intention_error}

# ... TeeBookingOrder ...
```

The infrastructure is correct. What's missing: the failure response in `handle_book_tee_time()` does not distinguish slot-taken (lock failed) from other errors, and does not instruct the AI to re-run `get_available_slots`.

---

### AC1 (partial) — Tool description guards against unconfirmed booking ⚠️

**File:** `tools.py` lines 78–79

```python
description=(
    "Book a tee time for the caller. Only call AFTER the caller confirms "
    "the date, time, and player count. ..."
)
```

"Only call AFTER the caller confirms" prevents the AI from booking without consent. What's missing: the confirmation does not include price (gap fixed by Story 016's system prompt update), and the description does not reference `get_slot_pricing` as a prerequisite. This is already tracked as a Story 016 fix (item 6 of that story's checklist).

---

## What Is Missing

### Gap 1 — AC2: Customer Identifiers Passed as LLM Arguments, No Session Store

**File:** `tools.py` lines 82–87

The current schema exposes `customer_id`, `golfer_id`, `first_name`, `last_name`, `email` as LLM parameters:

```python
"customer_id": {"type": "integer", "description": "Customer ID from lookup_customer."},
"golfer_id":   {"type": "integer", "description": "Golfer ID from lookup_customer. Use 0 if unknown."},
"first_name":  {"type": "string",  "description": "Customer first name from lookup_customer result."},
"last_name":   {"type": "string",  "description": "Customer last name from lookup_customer result."},
"email":       {"type": "string",  "description": "Customer email from lookup_customer result."},
```

The AI extracts these from the `lookup_customer` or `on_client_connected` result text in its context and re-passes them. This is fragile: the AI can hallucinate a `customer_id`, mis-extract it from a multi-customer response, or forget it in a long conversation. AC2 requires the handler to source customer identifiers from the call session authoritatively, not from LLM arguments.

There is currently no Python-level session store — no object that persists customer data between tool calls within a single call.

**Fix — Introduce `_call_session` per-call dict:**

**File:** `bot.py` — `run_bot()`

```python
# Shared per-call session store — populated by auto-lookup and lookup_customer tool;
# read by book_tee_time, get_slot_pricing, and other customer-dependent tools.
_call_session: dict = {}
```

**File:** `bot.py` — `on_client_connected` handler

After a successful auto-lookup (lines 398–408), populate the session:

```python
if customers and matched_customer:   # after AC4 fix from Story 014
    _call_session.update({
        "customer_id": matched_customer.get("customer_id"),
        "golfer_id":   matched_customer.get("golfer_id", 0),
        "first_name":  matched_customer.get("first_name", "").strip(),
        "last_name":   matched_customer.get("last_name", "").strip(),
        "email":       matched_customer.get("email", ""),
    })
```

**File:** `tools.py` — `handle_lookup_customer()`

At the end of a successful lookup, update session (requires session to be passed in):

```python
async def handle_lookup_customer(
    client: GolflerClient,
    search_text: str,
    _session: dict | None = None,
) -> str:
    ...
    if customers:
        c = customers[0]
        if _session is not None:
            _session.update({
                "customer_id": c["customer_id"],
                "golfer_id":   c.get("golfer_id", 0),
                "first_name":  c["first_name"],
                "last_name":   c["last_name"],
                "email":       c["email"],
            })
        ...
```

**File:** `tools.py` — `register_tools()`

Add `session_data` parameter and thread it through:

```python
def register_tools(
    llm,
    client: GolflerClient,
    call_sid: str | None = None,
    session_data: dict | None = None,
) -> None:
    for name, handler in _HANDLER_MAP.items():
        bound_handler = _make_pipecat_handler(name, handler, client, call_sid, session_data)
        timeout = _TOOL_TIMEOUTS.get(name, 10.0)
        llm.register_function(name, bound_handler, timeout_secs=timeout)
```

**File:** `tools.py` — `_make_pipecat_handler()`

Inject `_session` into handlers that accept it:

```python
def _make_pipecat_handler(tool_name, handler, client, call_sid, session_data=None):
    import inspect
    _accepts_session = "session_data" in inspect.signature(handler).parameters
    stage = _TOOL_STAGES.get(tool_name, "")

    async def pipecat_handler(params: FunctionCallParams) -> None:
        if call_sid:
            call_log_service.update_last_tool(call_sid, tool_name)
            if stage:
                call_log_service.update_call_stage(call_sid, stage)
        kwargs = dict(params.arguments)
        if _accepts_session and session_data is not None:
            kwargs["_session"] = session_data
        result = await handler(client, **kwargs)
        if call_sid:
            call_log_service.update_call_stage(call_sid, "listening")
        await params.result_callback(result)
    return pipecat_handler
```

**File:** `bot.py` — `run_bot()`

Pass `session_data` when calling `register_tools`:

```python
register_tools(llm, client, call_sid, session_data=_call_session)
```

**File:** `tools.py` — `handle_book_tee_time()`

Add `_session: dict | None = None` parameter and use it to authorise customer fields:

```python
async def handle_book_tee_time(
    client: GolflerClient,
    ...
    customer_id: int = 0,
    golfer_id: int = 0,
    first_name: str = "",
    last_name: str = "",
    email: str = "",
    _session: dict | None = None,
) -> str:
    # Session data takes precedence over LLM-passed arguments for identity fields.
    # The AI may misremember or hallucinate customer_id from a long conversation.
    if _session and _session.get("customer_id"):
        customer_id = _session["customer_id"]
        golfer_id   = _session.get("golfer_id", golfer_id)
        first_name  = _session.get("first_name", first_name)
        last_name   = _session.get("last_name", last_name)
        email       = _session.get("email", email)
    ...
```

The schema parameters `customer_id`, `golfer_id`, `first_name`, `last_name`, `email` are kept so the AI can pass them as a fallback when no session customer is available (guest callers). The session values always win when present.

---

### Gap 2 — AC4: No Idempotency — Double Booking Possible

**File:** `tools.py` — `handle_book_tee_time()`

If the AI calls `book_tee_time` twice with the same date and start time (e.g., due to a LLM retry after a timeout, or a confirmation re-prompt loop), a duplicate booking is created in the POS. There is no check.

**Fix — Per-call booking cache using `_session`:**

Extend `_call_session` to track completed bookings:

```python
# In handle_book_tee_time(), at the top:
_booking_key = (date, start_time)
if _session is not None:
    _bookings_cache = _session.setdefault("_completed_bookings", {})
    if _booking_key in _bookings_cache:
        logger.info(f"Idempotency: returning cached booking result for {_booking_key}")
        return _bookings_cache[_booking_key]

# ... proceed with POS booking ...

# At the end, on success:
success_msg = f"Booking confirmed! {day_name}, {date} at {start_time} ..."
if _session is not None:
    _session.setdefault("_completed_bookings", {})[_booking_key] = success_msg
return success_msg
```

The `_bookings_cache` key is `(date, start_time)` — unique per slot per day. A second invocation with the same slot returns the cached success message without a POS call.

---

### Gap 3 — AC3: No Guest Booking Fallback

**File:** `tools.py` — `handle_book_tee_time()`

When `customer_id=0` (guest caller — auto-lookup found no record and caller did not provide their details), the booking body sets `IsAnonymous=True` and `IsOrganiser=True` for the organiser member. Some courses reject anonymous organiser bookings via the `TeeBookingIntention` validation.

Currently, if `_validate_booking_intention` rejects (any reason), the handler returns:

```python
return {"success": False, "message": intention_error}
```

`handle_book_tee_time` then returns: `f"Booking failed: {result['message']}. Please try a different time or contact the pro shop."`

There is no detection of "guest rejected" vs "slot taken" and no retry-with-name flow.

**Fix — Guest rejection detection and name-request response:**

Add a `_is_guest_rejection(error: str) -> bool` helper:

```python
_GUEST_REJECTION_SIGNALS = (
    "anonymous", "guest", "customer required", "customer id",
    "member only", "no customer", "identify",
)

def _is_guest_rejection(error: str) -> bool:
    lower = error.lower()
    return any(signal in lower for signal in _GUEST_REJECTION_SIGNALS)
```

In `handle_book_tee_time()`, after the first booking attempt fails when `customer_id == 0`:

```python
if not result["success"] and customer_id == 0:
    if _is_guest_rejection(result.get("message", "")):
        return (
            "This course requires a name to complete the booking. "
            "Could you give me your first and last name? "
            "[ACTION: once you have the caller's name, call book_tee_time again with first_name and last_name]"
        )
```

When the AI re-calls `book_tee_time` with `first_name` and `last_name` (still `customer_id=0`), the booking body will have `IsAnonymous=False` (because `first_name` is now set), which may satisfy the course's requirement.

**Note on the `[ACTION: ...]` pattern:** Inline `[ACTION: ...]` tags in tool responses are an established convention for instructing the LLM on what to do next based on the tool result. The tag is not spoken to the caller — GPT-4o uses it as a directive.

---

### Gap 4 — AC5 / AC6: Failure Responses Don't Distinguish Lock-Fail vs Confirm-Fail

**File:** `golfler_client.py` — `create_booking()` lines 397–429

The current `create_booking()` return dict does not include a `"step"` field:

```python
if not is_valid:
    return {"success": False, "message": intention_error}
# ...
return {"success": False, "message": data.get("Error") or ...}
```

Both failures look identical to the handler. AC5 requires "slot was taken" to trigger a re-availability check. AC6 requires "lock passed but confirmation failed" to get a distinct message. These cannot be distinguished with the current dict shape.

**Fix 4a — Add `"step"` to failure dicts in `golfler_client.create_booking()`:**

```python
async def create_booking(self, ...) -> dict:
    body = self._build_booking_body(...)

    # Step 1 — Slot lock (intention)
    is_valid, intention_error = await self._validate_booking_intention(body)
    if not is_valid:
        return {
            "success": False,
            "step":    "lock",        # ← new: slot-taken or validation failure
            "message": intention_error,
        }

    # Step 2 — Confirm booking (order)
    ...
    if data.get("Status") == 1:
        return {"success": True, "booking_id": ..., "message": ..., "record": record}
    return {
        "success": False,
        "step":    "confirm",         # ← new: lock passed, order rejected
        "message": data.get("Error") or data.get("Message") or "Booking failed",
    }
```

**Fix 4b — Distinguish the two cases in `handle_book_tee_time()`:**

```python
if not result["success"]:
    step = result.get("step", "")
    msg  = result.get("message", "")

    if step == "lock":
        # AC3 — guest check (when customer_id == 0)
        if customer_id == 0 and _is_guest_rejection(msg):
            return (
                "This course requires a name to complete the booking. "
                "Could you give me your first and last name? "
                "[ACTION: call book_tee_time again with first_name and last_name once you have them]"
            )
        # AC5 — slot taken: re-run availability
        return (
            "That slot is no longer available — someone else just booked it. "
            "Let me find other options. "
            "[ACTION: call get_available_slots with the same date, players, and holes]"
        )

    if step == "confirm":
        # AC6 — lock succeeded but order failed (partial state — do NOT retry automatically)
        return (
            f"Your slot was reserved but the booking could not be confirmed — {msg}. "
            "Please contact the pro shop directly to complete your booking or choose a different time."
        )

    # Unknown failure
    return f"Booking failed: {msg}. Please try a different time or contact the pro shop."
```

---

### Gap 5 — AC8: Day Name Not Included in Confirmation Response

**File:** `tools.py` lines 342–348

Current success response:

```python
return (
    f"Booking confirmed! Tee time on {date} at {start_time} for {players} player(s), "
    f"{holes} holes.{id_str}"
)
```

AC8 specifies "day, date, time, and confirmation number." The current response includes date, time, and confirmation number but NOT the day name. `datetime.date.fromisoformat("2026-06-21")` → `.strftime("%A")` → `"Sunday"`.

**Fix:**

```python
import datetime

try:
    day_name = datetime.date.fromisoformat(date).strftime("%A")  # "Saturday"
    date_display = f"{day_name}, {date}"
except ValueError:
    date_display = date

id_str = f" Confirmation number: {booking_id}." if booking_id else ""
success_msg = (
    f"Booking confirmed! Tee time on {date_display} at {start_time} "
    f"for {players} player(s), {holes} holes.{id_str}"
)
```

Output: `"Booking confirmed! Tee time on Saturday, 2026-06-21 at 09:00 for 2 player(s), 18 holes. Confirmation number: 48291."`

The AI reads this back to the caller, which satisfies AC8.

---

### Gap 6 — AC7: No Python-Level Session Storage for Booking ID

**File:** `tools.py` — `handle_book_tee_time()`

The `booking_id` is present in the return string and therefore in the LLM context (the AI can reference it later in the same call). However, there is no Python-level dict storing `booking_id` for use by other tool handlers or logging.

**Fix:** When the idempotency cache (`_session["_completed_bookings"]`) stores the success message (Gap 2 fix), also store the booking ID separately:

```python
if _session is not None and result.get("booking_id"):
    _session["last_booking_id"] = result["booking_id"]
    _session["last_booking_date"] = date
    _session["last_booking_time"] = start_time
```

This makes the booking ID available to future tools (e.g., `cancel_booking` could reference `_session["last_booking_id"]` for the most recently made booking in the same call) and to the call log service.

---

## Current Flow vs Fixed Flow

### Current (annotated):

```
Caller: "Yes, go ahead"
    │
    book_tee_time(customer_id=12345, date="2026-06-21", start_time="09:00", ...)
    │   ← AI passed customer_id from memory (may be wrong)        ← AC2 ❌
    │   ← No idempotency check                                     ← AC4 ❌
    │
    get_slot_details(date, customer_id=12345, "09:00", "09:30")
    │   → resolves UUID
    │
    _validate_booking_intention(body)
    │   ─ fails? → "Booking failed: Slot is full. Try a different time or contact pro shop."
    │              ← doesn't distinguish slot-taken from guest-rejected  ← AC3 ❌
    │              ← no instruction to re-run availability              ← AC5 ❌
    │   ─ passes? → TeeBookingOrder
    │       ─ fails? → "Booking failed: [msg]. Try different time."
    │                  ← cannot distinguish confirm-fail from lock-fail ← AC6 ❌
    │       ─ passes? → "Booking confirmed! Tee time on 2026-06-21 at 09:00..."
    │                  ← no day name                                    ← AC8 ❌
    │                  ← booking_id not stored in Python session        ← AC7 ⚠️
```

### After fix:

```
Caller: "Yes, go ahead"
    │
    book_tee_time(customer_id=12345, date="2026-06-21", start_time="09:00", ...)
    │   ← _session overrides customer_id with authoritative value    ← AC2 ✅
    │   ← idempotency check: (date, start_time) not in cache → proceed ← AC4 ✅
    │
    get_slot_details(...) → UUID resolved
    │
    _validate_booking_intention(body)
    │   ─ fails (step="lock"):
    │       ─ customer_id==0 + guest signal? → "Give me your name..." ← AC3 ✅
    │       ─ otherwise? → "Slot taken. [ACTION: call get_available_slots]" ← AC5 ✅
    │   ─ passes? → TeeBookingOrder
    │       ─ fails (step="confirm")? → "Reserved but not confirmed. Contact pro shop." ← AC6 ✅
    │       ─ passes? → "Booking confirmed! Saturday, 2026-06-21 at 09:00... Confirmation: 48291."
    │                  ← day name included                           ← AC8 ✅
    │                  ← cached in _call_session["_completed_bookings"] ← AC4 ✅, AC7 ✅
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `bot.py` — `run_bot()` | Add `_call_session: dict = {}` closure variable | AC2, AC4, AC7 |
| 2 | `bot.py` — `on_client_connected` | Populate `_call_session` with auto-lookup result (customer_id, golfer_id, first/last name, email) | AC2 |
| 3 | `bot.py` — `run_bot()` | Pass `session_data=_call_session` to `register_tools()` | AC2, AC4 |
| 4 | `tools.py` — `register_tools()` | Add `session_data: dict | None = None` parameter; pass to `_make_pipecat_handler()` | AC2 |
| 5 | `tools.py` — `_make_pipecat_handler()` | Inject `_session` kwarg into handlers that declare `_session` parameter | AC2, AC3, AC4 |
| 6 | `tools.py` — `handle_lookup_customer()` | Add `_session: dict | None = None`; on successful lookup, populate `_session` with customer fields | AC2 |
| 7 | `tools.py` — `handle_book_tee_time()` | Add `_session: dict | None = None`; override customer fields from session when available | AC2 |
| 8 | `tools.py` — `handle_book_tee_time()` | Add idempotency check: `(date, start_time)` key in `_session["_completed_bookings"]` → return cached response | AC4 |
| 9 | `tools.py` | Add `_is_guest_rejection(error: str) -> bool` helper | AC3 |
| 10 | `golfler_client.py` — `create_booking()` | Add `"step": "lock"` to intention-failure return dict; add `"step": "confirm"` to order-failure return dict | AC5, AC6 |
| 11 | `tools.py` — `handle_book_tee_time()` | Branch on `result["step"]`: slot-taken → `[ACTION: get_available_slots]`; guest-rejected → name request; confirm-fail → pro shop message | AC3, AC5, AC6 |
| 12 | `tools.py` — `handle_book_tee_time()` | Add day name to success message via `datetime.date.fromisoformat(date).strftime("%A")` | AC8 |
| 13 | `tools.py` — `handle_book_tee_time()` | On success: store success message in `_session["_completed_bookings"]`; store `last_booking_id`, `last_booking_date`, `last_booking_time` in `_session` | AC4, AC7 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Only called after explicit confirmation of time and price | ✅ Via Story 016 system prompt fix (prerequisite) |
| AC2 | Customer identifiers from call session, not LLM arguments | ✅ After items 1–7 |
| AC3 | Guest booking attempted; name requested if POS rejects | ✅ After items 9, 11 |
| AC4 | Idempotency: cached response returned on duplicate call | ✅ After items 8, 13 |
| AC5 | Lock-fail → AI informs + re-runs availability | ✅ After items 10, 11 |
| AC6 | Lock-pass/confirm-fail → distinct message (no phone number) | ✅ Partial — confirm-fail message implemented; phone number descoped |
| AC7 | Booking ID stored in call session | ✅ After item 13 |
| AC8 | Day, date, time, confirmation number in response | ✅ After item 12 |
| AC9 | Booking in POS tee sheet in real time | ✅ Already done |
