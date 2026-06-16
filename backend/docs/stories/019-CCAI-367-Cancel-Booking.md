# Story 019 — CCAI-367: Tool: Cancel Booking

**Jira Epic:** [CCAI-341 — EPIC 5: Booking Tools (AI Function Calling)](https://clubcaddie.atlassian.net/browse/CCAI-341)
**Jira Story:** [CCAI-367 — Tool: Cancel Booking](https://clubcaddie.atlassian.net/browse/CCAI-367)
**Type:** Story
**Priority:** P2 - Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

`cancel_booking` cancels an existing tee time in the POS. The current implementation has a working three-mode cancellation flow (cancel for everyone / just me / specific member) with pre-verification against the POS. What's missing: a cancellation cutoff policy pre-check, the IVR source identifier on POS requests, course name in the confirmation prompt, a natural date/time success message, and a call-session + database flag marking that a cancellation occurred.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Tool accepts booking identifier and course identifier (both from `get_my_bookings` in same session) | ⚠️ Partial |
| AC2 | AI confirms the specific booking (date, time, course) before calling this tool | ⚠️ Partial |
| AC3 | Cancellation cutoff policy pre-check: if within cutoff window, AI informs caller; POS is not called | ❌ Missing |
| AC4 | Tool requests cancellation from POS identifying source as IVR | ❌ Missing |
| AC5 | On success, AI confirms the cancellation | ⚠️ Partial |
| AC6 | On failure, AI provides pro shop contact | 
| AC7 | Cancellation flag stored in call session for call logging | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — `FunctionSchema("cancel_booking")` lines 98–125; `handle_cancel_booking()` lines 355–441 |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — `cancel_booking_all()`, `cancel_booking()`, `cancel_booking_member()` lines 460–512 |
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `BASE_SYSTEM_PROMPT` CANCEL FLOW lines 119–124; `run_bot()` for session population |
| Python LooperVoice | `D:\LooperVoice\server` | `services/call_log_service.py` — `CallLogService` — no cancellation tracking method exists |
| Python LooperVoice | `D:\LooperVoice\server` | `models/call_log.py` — `CallLog` model — no `cancellation_count` column |
| Python LooperVoice | `D:\LooperVoice\server` | `alembic/versions/` — new migration needed for `cancellation_count` column |

No Angular or ASP.NET changes required.

---

## What Is Done

### AC6 — Failure message directs caller to pro shop ✅

**File:** `tools.py` lines 437, 441

```python
return f"Could not cancel booking {booking_id}: {result['message']}. Please contact the pro shop directly."
# ...
return "I was unable to cancel the booking at this time. Please contact the pro shop directly."
```

"Contact the pro shop directly" is present in both failure paths. Phone number is descoped — verbal mention is the implemented behaviour.

---

### AC5 (partial) — Three-mode cancellation with pre-verification ⚠️

**File:** `tools.py` lines 355–441

The handler is substantially implemented:

1. **Pre-verification** (lines 369–374): fetches `get_customer_bookings()` to confirm the booking is still `Reserved` and belongs to the customer. If not found → clear error message.
2. **Three cancel modes** (lines 381–431):
   - `cancel_for="everyone"` → `cancel_booking_all(booking_id)` → `PUT /api/CustomerTeeTimes/Cancel`
   - `cancel_for="me"` → checks organiser status; refuses if organiser with group; calls `cancel_booking_member()` or falls back to `cancel_booking()`
   - `cancel_for="member"` → handles anonymous slot removal and named player removal with substring match
3. **Success messages** exist but use booking IDs and no date/time (Gap 4 below).
4. **Timeout** is 35s (`_TOOL_TIMEOUTS["cancel_booking"] = 35.0`) — appropriate for a write operation.

---

### AC1 (partial) — `booking_id` and `customer_id` in schema ⚠️

**File:** `tools.py` lines 108–109

```python
"booking_id":  {"type": "integer", "description": "The booking ID to cancel."},
"customer_id": {"type": "integer", "description": "Customer ID from lookup_customer — required to verify ownership."},
```

Both are present and required. Missing: `course_id` (needed for AC3 cutoff check).

---

### AC2 (partial) — CANCEL FLOW prompts confirmation ⚠️

**File:** `bot.py` lines 119–124

```
CANCEL FLOW:
...
4. Ask the caller to confirm: "I'll cancel your [date] at [time] booking. Shall I confirm?"
5. On confirmation, call cancel_booking IMMEDIATELY.
```

Confirmation happens before the tool call. Missing: course name in the confirmation string, and the cancel-for scope disambiguation (everyone vs just me vs specific member) happens inside the tool handler — the system prompt does not ask the caller about scope before the final confirmation.

---

## What Is Missing

### Gap 1 — AC1: No `course_id` in Schema

**File:** `tools.py` lines 107–125

`course_id` is not in the schema. It is needed for:
1. The cancellation cutoff check (AC3): different courses may have different cutoff windows. The `course_id` from the booking identifies which course the booking belongs to.
2. Consistency with AC1's requirement: "booking identifier and course identifier — both obtained from `get_my_bookings`."

After Story 018's fix, `get_my_bookings` returns `course_id` in each booking dict. The AI should pass it to `cancel_booking`.

**Fix — Add `course_id` to schema (optional, default 0):**

```python
properties={
    "booking_id":  {"type": "integer", "description": "The booking ID to cancel, from get_my_bookings."},
    "customer_id": {"type": "integer", "description": "Customer ID from lookup_customer — required to verify ownership."},
    "course_id":   {"type": "integer", "description": "Course ID from the booking in get_my_bookings. Used for cancellation policy check. Pass 0 if unknown."},  # ← new
    "cancel_for":  {...},
    "member_name": {...},
},
required=["booking_id", "customer_id", "cancel_for"],
```

`course_id` is not added to `required` — it is optional. If absent (0), the cutoff check uses the session's default course.

---

### Gap 2 — AC2: Course Name Missing from Confirmation; Cancel Scope Disambiguation After Confirmation

**File:** `bot.py` lines 119–124

Two sub-gaps in the CANCEL FLOW:

**Sub-gap 2a — Course name not in confirmation string:**
The current step 4 asks `"I'll cancel your [date] at [time] booking. Shall I confirm?"` — no course name. For multi-course clubs this is ambiguous. AC2 says the AI must read back "date, time, and course."

**Sub-gap 2b — Cancel-for scope disambiguation happens inside the handler, not before confirmation:**
The current flow goes: confirm ("Shall I confirm?") → call cancel_booking → handler asks "cancel for everyone or just yourself?" This means the caller says "yes" to a confirmation they don't yet fully understand (they haven't been asked the scope question). The scope question must happen BEFORE the final confirmation.

**Fix — Updated CANCEL FLOW in `BASE_SYSTEM_PROMPT`:**

```
CANCEL FLOW:
1. Call get_my_bookings to get the caller's upcoming bookings.
2. Summarise the booking(s) briefly by day, date, and time only (e.g. "You have a booking on Saturday, June 21 at 9:00 AM.").
3. If there are multiple bookings, ask which one to cancel. If only one, proceed to step 4.
4. For bookings with more than 1 player, ask: "Would you like to cancel for everyone, just yourself, or a specific player?" before asking for final confirmation.
   For single-player bookings, skip this step and use cancel_for='everyone'.
5. Ask the caller to confirm:
   "I'll cancel your [day], [date] at [time] booking at [course_name]. Shall I confirm?"
   Include the course name when it was returned by get_my_bookings.
6. On clear confirmation, call cancel_booking IMMEDIATELY with the booking_id, customer_id,
   course_id, and the cancel_for value determined in step 4.
   Do NOT call get_my_bookings again.
```

---

### Gap 3 — AC3: No Cancellation Cutoff Policy Pre-Check

**File:** `tools.py` — `handle_cancel_booking()` lines 366–374

No cutoff check exists. The handler proceeds straight to the POS regardless of how close the tee time is. If a course has a "no phone cancellations within 24 hours" policy, the POS will reject or silently cancel — the caller gets no explanation.

The cutoff policy value must come from somewhere:
- **Option A — Registry JSONB** (`IvrPhoneRegistry.info`): add `"cancellation_cutoff_hours": 24` at provisioning time. This is per-course and configurable without a DB migration.
- **Option B — System settings table**: a global setting `cancellation_cutoff_hours` seeded by migration, overridable per-club via JSONB.

**Recommended: Option A (registry JSONB).** The registry already stores per-course config (`stt_provider`, `tts_provider`, `timezone`, etc.). Adding `cancellation_cutoff_hours` follows the existing pattern with no schema change.

**Fix 3a — Populate `_call_session` with cutoff and timezone at call start:**

**File:** `bot.py` — `run_bot()` (after `ctx = course_context or {}`)

```python
# Store per-call cutoff policy in session for tool use
if _call_session is not None:   # _call_session introduced by Story 017
    _call_session["cancellation_cutoff_hours"] = int(ctx.get("cancellation_cutoff_hours", 0))
    _call_session["timezone"] = ctx.get("timezone", "America/New_York")
```

**Fix 3b — Pre-check in `handle_cancel_booking()` after pre-verification:**

The pre-verification (fetching the booking) already runs before any POS cancellation call. The cutoff check must run after the booking is retrieved (so we have the date/time) but before the cancellation POS call:

```python
async def handle_cancel_booking(
    client: GolflerClient,
    booking_id: int,
    customer_id: int,
    cancel_for: str = "everyone",
    member_name: str = "",
    course_id: int = 0,        # ← new
    _session: dict | None = None,  # ← new (Story 017 infrastructure)
) -> str:
    ...
    # (after pre-verification: booking is fetched and confirmed Reserved)

    # AC3 — Cancellation cutoff check (before any POS call)
    cutoff_hours = (_session or {}).get("cancellation_cutoff_hours", 0)
    if cutoff_hours and booking:
        tz_str = (_session or {}).get("timezone", "America/New_York")
        try:
            tz = zoneinfo.ZoneInfo(tz_str)
            bdate  = datetime.date.fromisoformat(booking["date"])
            bstart = datetime.time.fromisoformat(booking["start_time"] + ":00")
            booking_dt = datetime.datetime.combine(bdate, bstart)
            now_naive  = datetime.datetime.now(tz).replace(tzinfo=None)
            hours_until = (booking_dt - now_naive).total_seconds() / 3600
            if hours_until < cutoff_hours:
                return (
                    f"This booking cannot be cancelled by phone within {cutoff_hours} hours "
                    f"of the tee time. Please contact the pro shop directly to make this change."
                )
        except Exception as exc:
            logger.warning(f"Cutoff check failed ({exc}) — proceeding with cancellation")
```

`cutoff_hours = 0` (the default when the JSONB key is absent) means "no cutoff policy" and the check is skipped. This is the correct default for clubs that have not configured a cutoff.

---

### Gap 4 — AC4: IVR Source Not Sent to POS Cancellation Endpoints

**File:** `golfler_client.py` — `cancel_booking_all()` line 469, `cancel_booking()` line 442, `cancel_booking_member()` line 493

All three PUT cancellation calls send `json={}`:

```python
res = await self._client.put(
    f"{self.web_api_base}/api/CustomerTeeTimes/Cancel",
    headers=self._headers,
    params={"tee_booking_id": booking_id},
    json={},    # ← no source identifier
    timeout=30.0,
)
```

The booking creation uses `"BookingSource": "Web"` (see `_build_booking_body()` line 296). The cancellation endpoints likely accept the same or a similar field. Marking cancellations as `"IVR"` lets POS operators distinguish phone-AI cancellations from web/app/staff cancellations in reporting.

**Fix — Pass IVR source in the JSON body of all three cancellation methods:**

```python
# cancel_booking_all()
json={"BookingSource": "IVR"},

# cancel_booking()
json={"BookingSource": "IVR"},

# cancel_booking_member()
json={"BookingSource": "IVR"},
```

**Note:** The exact accepted field name (`BookingSource`, `Source`, `CancellationSource`) must be verified against the GolferWebAPI contract. `"BookingSource": "IVR"` is the most consistent choice given the create-booking body. If the endpoint ignores unknown body fields (common in REST APIs), adding it is safe even if the field is not yet consumed.

---

### Gap 5 — AC5: Success Message Uses Booking ID, Not Date/Time

**File:** `tools.py` lines 383, 398, 412, 430

Current success messages:

```python
success_msg = f"Booking {booking_id} has been cancelled for all players."
success_msg = f"You have been removed from booking {booking_id}."
success_msg = "One anonymous player slot has been removed from the booking."
success_msg = f"{member_name} has been removed from booking {booking_id}."
```

"Booking 48291" means nothing to a caller. AC5 says the AI confirms the cancellation — it should read back the date, time, and scope in natural language. The booking object is already fetched by the pre-verification step, so date and time are available.

**Fix — Include date and time from the booking in success messages:**

```python
# Build human-readable date/time display from pre-verified booking
_bdate = booking.get("date", "")
_btime = booking.get("start_time", "")
try:
    _d = datetime.date.fromisoformat(_bdate)
    _date_display = _d.strftime("%A, %B %-d")   # "Saturday, June 21"
except Exception:
    _date_display = _bdate
_time_display = _format_time_display(_btime)    # "9:00 AM"  (from Story 015 helper)

# Updated success messages:
if cancel_for == "everyone":
    success_msg = (
        f"Done — your {_date_display} at {_time_display} tee time has been cancelled "
        f"for all players."
    )
elif cancel_for == "me":
    success_msg = (
        f"Done — you have been removed from the {_date_display} at {_time_display} booking."
    )
elif cancel_for == "member" and not member_name:
    success_msg = (
        f"Done — one player slot has been removed from the {_date_display} "
        f"at {_time_display} booking."
    )
elif cancel_for == "member":
    success_msg = (
        f"Done — {member_name} has been removed from the {_date_display} "
        f"at {_time_display} booking."
    )
```

---

### Gap 6 — AC7: No Cancellation Flag in Call Session or Call Log

**File:** `tools.py` — `handle_cancel_booking()`; `services/call_log_service.py`; `models/call_log.py`

Currently, when a cancellation succeeds:
- `call_log_service.update_last_tool(call_sid, "cancel_booking")` is called (via `_TOOL_STAGES` in `_make_pipecat_handler`)
- `call_log_service.update_call_stage(call_sid, "listening")` is called after

There is no dedicated "cancellation occurred" record. The `CallLog` model has no `cancellation_count` column. The live `_call_meta` dict has no such field.

**Fix 6a — Store flag in `_call_session`:**

In `handle_cancel_booking()`, on success:

```python
if result["success"] and _session is not None:
    _session["cancellation_made"] = True
    cancelled = _session.get("cancelled_booking_ids", [])
    cancelled.append(booking_id)
    _session["cancelled_booking_ids"] = cancelled
```

This enables other tools in the same call to know a cancellation was made (e.g., the `end_call` handler could include this in final call log).

**Fix 6b — Add `cancellation_count` column to `CallLog` model:**

**File:** `models/call_log.py`

```python
cancellation_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
```

**Fix 6c — Add `increment_cancellation_count()` to `CallLogService`:**

**File:** `services/call_log_service.py`

In `_call_meta`, add: `"cancellation_count": 0`

```python
def increment_cancellation_count(self, call_sid: str) -> None:
    meta = self._call_meta.get(call_sid)
    if meta:
        meta["cancellation_count"] = meta.get("cancellation_count", 0) + 1
        self._schedule_broadcast()
```

In `finalize_call()`, write the count to DB:

```python
# In finalize_call() — add to update_values:
cancellation_count = self._call_meta.get(call_sid, {}).get("cancellation_count", 0)
if cancellation_count > 0:
    update_values["cancellation_count"] = cancellation_count
```

**Fix 6d — Call from handler:**

In `handle_cancel_booking()`, on success, call `call_log_service.increment_cancellation_count(call_sid)`. But the handler does not currently receive `call_sid` — it only gets `client` and the LLM arguments. `call_sid` is available in `_make_pipecat_handler()` via closure; we can either pass it through `_session` or add it to the bound handler args.

Simplest: add `call_sid` to `_call_session` when it's created in `run_bot()`:

```python
# In run_bot():
_call_session["call_sid"] = call_sid   # available to all handlers
```

Then in the handler:

```python
if result["success"]:
    _csid = (_session or {}).get("call_sid")
    if _csid:
        call_log_service.increment_cancellation_count(_csid)
    if _session is not None:
        _session["cancellation_made"] = True
        ...
```

**Fix 6e — New Alembic migration:**

```python
# alembic/versions/00XX_add_cancellation_count_to_call_log.py
def upgrade():
    op.add_column("call_log", sa.Column("cancellation_count", sa.Integer(), nullable=False, server_default="0"))
```

---

## Current vs Fixed Flow (Annotated)

### Current:
```
CANCEL FLOW (system prompt):
  Confirm: "I'll cancel your 2026-06-21 at 09:00 booking. Shall I confirm?"   ← no course, raw date
  ↓
  cancel_booking(booking_id=48291, customer_id=12345, cancel_for="everyone")
      │
      [no cutoff check]                                            ← AC3 ❌
      │
      Pre-verify: get_customer_bookings(12345) → booking found
      │
      cancel_booking_all(48291)
        PUT /api/CustomerTeeTimes/Cancel
          params: tee_booking_id=48291
          json: {}                                                ← AC4 ❌ no IVR source
      │
      "Booking 48291 has been cancelled for all players."         ← AC5 ⚠️ no date/time
      [no session flag, no DB cancellation_count]                 ← AC7 ❌
```

### After fix:
```
CANCEL FLOW (system prompt):
  "Would you like to cancel for everyone, just yourself, ...?"   ← scope BEFORE confirm
  Confirm: "I'll cancel your Saturday, June 21 at 9:00 AM       ← AC2 ✅ day+date+time
             booking at Pine Valley Golf Club. Shall I confirm?"  ← AC2 ✅ course name
  ↓
  cancel_booking(booking_id=48291, customer_id=12345, course_id=1234, cancel_for="everyone", _session=...)
      │
      Pre-verify: get_customer_bookings(12345) → booking found
      │
      [cutoff check: cutoff_hours=24, hours_until=36 → OK]       ← AC3 ✅
      │
      cancel_booking_all(48291)
        PUT /api/CustomerTeeTimes/Cancel
          params: tee_booking_id=48291
          json: {"BookingSource": "IVR"}                         ← AC4 ✅
      │
      "Done — your Saturday, June 21 at 9:00 AM tee time         ← AC5 ✅ natural date/time
       has been cancelled for all players."
      _session["cancellation_made"] = True                       ← AC7 ✅
      call_log_service.increment_cancellation_count(call_sid)    ← AC7 ✅
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `tools.py` — `FunctionSchema("cancel_booking")` | Add optional `course_id: int` property | AC1 |
| 2 | `bot.py` — `BASE_SYSTEM_PROMPT` CANCEL FLOW | Add scope disambiguation step before confirmation; add course name + day name to confirmation string | AC2 |
| 3 | `bot.py` — `run_bot()` | Populate `_call_session["cancellation_cutoff_hours"]` and `_call_session["timezone"]` and `_call_session["call_sid"]` from `ctx` | AC3, AC7 |
| 4 | `tools.py` — `handle_cancel_booking()` | Add `course_id: int = 0` and `_session: dict \| None = None` parameters | AC1, AC3, AC7 |
| 5 | `tools.py` — `handle_cancel_booking()` | Add cancellation cutoff pre-check using `_session["cancellation_cutoff_hours"]` and `_session["timezone"]` | AC3 |
| 6 | `golfler_client.py` — `cancel_booking_all()` | Change `json={}` to `json={"BookingSource": "IVR"}` | AC4 |
| 7 | `golfler_client.py` — `cancel_booking()` | Change `json={}` to `json={"BookingSource": "IVR"}` | AC4 |
| 8 | `golfler_client.py` — `cancel_booking_member()` | Change `json={}` to `json={"BookingSource": "IVR"}` | AC4 |
| 9 | `tools.py` — `handle_cancel_booking()` | Replace four success message strings with date/time formatted versions using `_date_display` and `_time_display` from pre-fetched booking | AC5 |
| 10 | `models/call_log.py` — `CallLog` | Add `cancellation_count: Mapped[int]` column | AC7 |
| 11 | `services/call_log_service.py` — `_call_meta` init | Add `"cancellation_count": 0` to `_call_meta[call_sid]` in `create_call_log()` | AC7 |
| 12 | `services/call_log_service.py` — `CallLogService` | Add `increment_cancellation_count(call_sid)` method | AC7 |
| 13 | `services/call_log_service.py` — `finalize_call()` | Write `cancellation_count` to DB when > 0 | AC7 |
| 14 | `tools.py` — `handle_cancel_booking()` | On success: set `_session["cancellation_made"] = True`, append to `_session["cancelled_booking_ids"]`, call `call_log_service.increment_cancellation_count()` | AC7 |
| 15 | `alembic/versions/00XX_add_cancellation_count.py` | `op.add_column("call_log", cancellation_count INTEGER NOT NULL DEFAULT 0)` | AC7 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Accepts booking identifier and course identifier | ✅ After item 1 |
| AC2 | AI confirms date, time, and course before cancellation | ✅ After item 2 |
| AC3 | Cutoff policy pre-check; POS not called if within window | ✅ After items 3, 4, 5 (phone number descoped) |
| AC4 | IVR source identifier sent to POS | ✅ After items 6, 7, 8 |
| AC5 | Natural-language cancellation confirmation with date/time | ✅ After item 9 |
| AC6 | Failure → contact pro shop message | ✅ Already done (phone number descoped) |
| AC7 | Cancellation flag in session and call log | ✅ After items 3, 10–15 |
