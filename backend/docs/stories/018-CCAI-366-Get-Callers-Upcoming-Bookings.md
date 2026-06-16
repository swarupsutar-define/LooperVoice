# Story 018 — CCAI-366: Tool: Get Caller's Upcoming Bookings

**Jira Epic:** [CCAI-341 — EPIC 5: Booking Tools (AI Function Calling)](https://clubcaddie.atlassian.net/browse/CCAI-341)
**Jira Story:** [CCAI-366 — Tool: Get Caller's Upcoming Bookings](https://clubcaddie.atlassian.net/browse/CCAI-366)
**Type:** Story
**Priority:** P2 - Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

`get_my_bookings` is called whenever a golfer asks about their schedule or wants to cancel or modify a booking. It must identify the caller before hitting the POS, enforce a 30-day lookahead window, exclude already-passed slots, return course context alongside each booking, and present results as natural language.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Tool requires customer identifier from call session; if none, AI asks for name or membership number first | ⚠️ Partial |
| AC2 | Fetches upcoming bookings from POS: today through 30 days ahead | ❌ Missing |
| AC3 | Only future, non-cancelled bookings included | ⚠️ Partial |
| AC4 | Each result includes: booking ID, course ID, course name, date, time, player count | ❌ Missing |
| AC5 | Natural-language description of upcoming bookings | ⚠️ Partial |
| AC6 | No bookings → message says so and offers to make a new booking | ⚠️ Partial |
| AC7 | POS failure → user-friendly error and offer to contact pro shop | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — `FunctionSchema("get_my_bookings")` (lines 134–148), `handle_get_my_bookings()` (lines 459–475) |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — `get_customer_bookings()` (lines 514–565) |

No Angular, ASP.NET, or `bot.py` changes required (session infrastructure added by Story 017 is a prerequisite).

---

## What Is Done

### AC7 — POS failure returns user-friendly message ✅

**File:** `tools.py` lines 472–474

```python
except Exception as e:
    logger.error(f"get_my_bookings error: {e}")
    return "I was unable to retrieve your bookings at this time. Please contact the pro shop."
```

The message is user-friendly. "Connect" is descoped — the verbal mention of "contact the pro shop" is the implemented behaviour.

---

### AC3 (partial) — Cancelled bookings excluded ⚠️

**File:** `golfler_client.py` line 546

```python
if b.get("CheckInStatus") != "Reserved":
    continue
```

Only bookings with `CheckInStatus == "Reserved"` are returned — cancelled and checked-in bookings are excluded. The remaining AC3 gap (today's already-passed tee times) is addressed below.

---

## What Is Missing

### Gap 1 — AC1: No Session-Based Customer Identification or Name-Request Fallback

**File:** `tools.py` — `FunctionSchema("get_my_bookings")`, lines 134–148

The schema marks `customer_id` as required:

```python
properties={
    "customer_id": {
        "type": "integer",
        "description": "Customer ID from lookup_customer.",
    },
},
required=["customer_id"],
```

If the auto-lookup at call start found no customer and the AI has not yet called `lookup_customer`, it cannot supply a valid `customer_id`. The tool description says "Requires customer_id from lookup_customer" — instructing the AI to look up first — but there is no in-handler fallback if `customer_id` is unavailable and there's no session identity. Additionally, this story now benefits from the `_call_session` dict introduced by Story 017: the handler should read `customer_id` from the session store instead of depending solely on the LLM argument.

**Fix 1a — Make `customer_id` optional in the schema:**

```python
FunctionSchema(
    name="get_my_bookings",
    description=(
        "Retrieve the caller's upcoming tee time bookings (today through 30 days ahead). "
        "Call this when the caller asks about their schedule or wants to cancel or modify. "
        "Pass customer_id from lookup_customer if known; "
        "the handler will also check the session and ask for identification if needed."
    ),
    properties={
        "customer_id": {
            "type": "integer",
            "description": "Customer ID from lookup_customer. Pass 0 if unknown.",
        },
    },
    required=[],   # ← not required; handler reads from session
),
```

**Fix 1b — Handler reads customer from session and returns identification prompt if absent:**

```python
async def handle_get_my_bookings(
    client: GolflerClient,
    customer_id: int = 0,
    _session: dict | None = None,
) -> str:
    logger.info(f"Tool: get_my_bookings(customer_id={customer_id})")

    # Prefer session-authoritative identity over LLM-passed argument
    if _session and _session.get("customer_id"):
        customer_id = _session["customer_id"]

    if not customer_id:
        return (
            "I need to find your account first. "
            "Could you give me your name, membership number, or the phone number on your account? "
            "[ACTION: call lookup_customer with what they provide, then retry get_my_bookings]"
        )
    ...
```

---

### Gap 2 — AC2: No 30-Day Window Enforced

**File:** `golfler_client.py` lines 519–524; `tools.py` lines 463–467

`get_customer_bookings()` calls `GET /api/CustomerTeeTimes/List` with `view_type="upcoming"`. The POS defines what "upcoming" means — it may return all future bookings regardless of how far out, or it may use a course-configured window. There is no client-side date cap.

The 30-day window must be applied client-side after receiving POS results, using the course's local timezone (available via `client.timezone` added in Story 015):

**Fix — Apply 30-day filter in the handler after fetching:**

```python
import datetime, zoneinfo

tz_str = getattr(client, "timezone", "America/New_York")
try:
    tz = zoneinfo.ZoneInfo(tz_str)
except Exception:
    tz = zoneinfo.ZoneInfo("America/New_York")

now_local   = datetime.datetime.now(tz)
today_local = now_local.date()
cutoff      = today_local + datetime.timedelta(days=30)

bookings = [
    b for b in bookings
    if _booking_is_future(b, today_local, now_local)
    and _booking_within_window(b, cutoff)
]
```

---

### Gap 3 — AC3: Today's Already-Passed Tee Times Not Excluded

**File:** `golfler_client.py` — `get_customer_bookings()`

`view_type="upcoming"` and `CheckInStatus=="Reserved"` filter out past dates and cancelled bookings, but a booking for today at 08:00 that has already teed off (it is now 14:00 local time) will still be `Reserved` and still appear in the results. The caller would hear about a tee time that is already over.

**Fix — Helper to filter past same-day bookings:**

```python
def _booking_is_future(b: dict, today: datetime.date, now: datetime.datetime) -> bool:
    """Return True if the booking starts in the future (including today's future slots)."""
    try:
        bdate = datetime.date.fromisoformat(b["date"])
        if bdate > today:
            return True
        if bdate == today:
            bstart = datetime.time.fromisoformat(b["start_time"] + ":00")
            return datetime.datetime.combine(bdate, bstart) > now.replace(tzinfo=None)
        return False
    except (ValueError, KeyError):
        return True  # include if date cannot be parsed

def _booking_within_window(b: dict, cutoff: datetime.date) -> bool:
    try:
        return datetime.date.fromisoformat(b["date"]) <= cutoff
    except (ValueError, KeyError):
        return True
```

---

### Gap 4 — AC4: `course_id` and `course_name` Not Extracted or Returned

**File:** `golfler_client.py` lines 544–565; `tools.py` lines 465–470

The current mapping in `get_customer_bookings()`:

```python
bookings.append({
    "id":              b.get("ID"),
    "date":            (b.get("TeeDate") or "")[:10],
    "start_time":      start_time,
    "end_time":        end_time,
    "holes":           b.get("Holes"),
    "players":         b.get("Players"),
    "hole_group":      ...,
    "check_in_status": b.get("CheckInStatus", ""),
    "booking_source":  b.get("BookingSource", "Web"),
    "slots":   [...],
    "members": [...],
})
```

No `course_id` or `course_name`. The raw POS booking object `b` likely carries `CourseId` (the booking was created with it) and possibly a `Course.Name` or `CourseName` field. Without live API inspection the exact key is uncertain — the fix extracts the best available value and falls back gracefully.

**Fix 4a — Extend mapping in `get_customer_bookings()`:**

```python
bookings.append({
    "id":          b.get("ID"),
    "course_id":   b.get("CourseId") or self.course_id,       # ← new
    "course_name": (b.get("CourseName") or b.get("Course", {}).get("Name", "") or ""),  # ← new
    "date":        (b.get("TeeDate") or "")[:10],
    ...
})
```

Using `self.course_id` as a fallback for `course_id` ensures the field is always populated for single-course clubs even if the POS omits it from the response.

**Fix 4b — Include `course_id` and `course_name` in the handler output:**

The handler's formatted output must include both fields for the cancellation tool and for the AI's spoken summary. This is covered in the natural-language format fix (Gap 5).

---

### Gap 5 — AC5: Raw Date/Time Format, No Day Names

**File:** `tools.py` lines 465–471

Current output:

```
Upcoming bookings (2):
  • Booking ID 48291: 2026-06-21 at 09:00, 18 holes, 2 player(s)
  • Booking ID 48302: 2026-06-28 at 11:30, 9 holes, 1 player(s)
```

Problems: raw ISO dates, 24h time, bare field names. AC5 requires natural-language description. The AI speaks this directly to the caller so it must sound conversational.

**Fix — Natural-language formatter:**

```python
def _format_booking_line(b: dict) -> str:
    """Format a booking dict as a natural-language bullet line."""
    try:
        d = datetime.date.fromisoformat(b["date"])
        date_display = d.strftime("%A, %B %-d")   # "Saturday, June 21"
    except Exception:
        date_display = b["date"]

    start_display = _format_time_display(b.get("start_time", ""))  # from Story 015 helpers

    players = b.get("players", 1)
    holes   = b.get("holes", 18)
    player_str = "player" if players == 1 else "players"
    hole_str   = f"{holes}-hole"

    course_name = (b.get("course_name") or "").strip()
    course_part = f" at {course_name}" if course_name else ""

    return (
        f"• {date_display} at {start_display}{course_part} — "
        f"{hole_str} round for {players} {player_str} (Booking #{b['id']})"
    )
```

**Updated handler output:**

```
You have 2 upcoming tee times:
• Saturday, June 21 at 9:00 AM — 18-hole round for 2 players (Booking #48291)
• Saturday, June 28 at 11:30 AM — 9-hole round for 1 player (Booking #48302)
```

---

### Gap 6 — AC6: No-Bookings Message Doesn't Offer to Book

**File:** `tools.py` line 465

Current:

```python
if not bookings:
    return "No upcoming tee time bookings found."
```

AC6 says the message should also offer to make a new booking.

**Fix:**

```python
if not bookings:
    return (
        "You have no upcoming tee times in the next 30 days. "
        "Would you like me to check availability and book one for you?"
    )
```

---

## Full Updated `handle_get_my_bookings()` Handler

```python
async def handle_get_my_bookings(
    client: GolflerClient,
    customer_id: int = 0,
    _session: dict | None = None,
) -> str:
    logger.info(f"Tool: get_my_bookings(customer_id={customer_id})")

    # Session identity takes precedence (AC1 / Story 017 infrastructure)
    if _session and _session.get("customer_id"):
        customer_id = _session["customer_id"]

    if not customer_id:
        return (
            "I need to find your account first. "
            "Could you give me your name, membership number, or the phone number on your account? "
            "[ACTION: call lookup_customer with what they provide, then retry get_my_bookings]"
        )

    try:
        bookings = await client.get_customer_bookings(customer_id)
    except Exception as e:
        logger.error(f"get_my_bookings error: {e}")
        return "I was unable to retrieve your bookings at this time. Please contact the pro shop."

    # Apply timezone-aware 30-day window and future-only filter (AC2, AC3)
    tz_str = getattr(client, "timezone", "America/New_York")
    try:
        tz = zoneinfo.ZoneInfo(tz_str)
    except Exception:
        tz = zoneinfo.ZoneInfo("America/New_York")
    now_local   = datetime.datetime.now(tz)
    today_local = now_local.date()
    cutoff      = today_local + datetime.timedelta(days=30)

    bookings = [
        b for b in bookings
        if _booking_is_future(b, today_local, now_local)
        and _booking_within_window(b, cutoff)
    ]

    if not bookings:
        return (
            "You have no upcoming tee times in the next 30 days. "
            "Would you like me to check availability and book one for you?"
        )

    count = len(bookings)
    count_str = "1 upcoming tee time" if count == 1 else f"{count} upcoming tee times"
    lines = [f"You have {count_str}:"]
    for b in bookings[:5]:   # cap at 5 for TTS readability
        lines.append(_format_booking_line(b))

    if count > 5:
        lines.append(f"  (and {count - 5} more — ask me about a specific date to narrow it down)")

    return "\n".join(lines)
```

---

## `get_customer_bookings()` Changes in `golfler_client.py`

```python
bookings.append({
    "id":              b.get("ID"),
    "course_id":       b.get("CourseId") or self.course_id,               # ← new (AC4)
    "course_name":     (
        b.get("CourseName")
        or (b.get("Course") or {}).get("Name", "")
        or ""
    ),                                                                     # ← new (AC4)
    "date":            (b.get("TeeDate") or "")[:10],
    "start_time":      start_time,
    "end_time":        end_time,
    "holes":           b.get("Holes"),
    "players":         b.get("Players"),
    "hole_group":      slots[0].get("HoleGroup", "front") if slots else "front",
    "check_in_status": b.get("CheckInStatus", ""),
    "booking_source":  b.get("BookingSource", "Web"),
    "slots":   [...],
    "members": [...],
})
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `tools.py` — `FunctionSchema("get_my_bookings")` | Remove `required=["customer_id"]`; update description to mention session fallback | AC1 |
| 2 | `tools.py` — `handle_get_my_bookings()` | Add `_session: dict \| None = None`; read `customer_id` from session; return identification prompt if no customer found | AC1 |
| 3 | `tools.py` | Add `_booking_is_future(b, today, now)` helper | AC3 |
| 4 | `tools.py` | Add `_booking_within_window(b, cutoff)` helper | AC2 |
| 5 | `tools.py` — `handle_get_my_bookings()` | After POS fetch, apply timezone-aware 30-day window + future-only filter using `client.timezone` | AC2, AC3 |
| 6 | `golfler_client.py` — `get_customer_bookings()` | Add `course_id` (from `b.get("CourseId")` with `self.course_id` fallback) and `course_name` (from `b.get("CourseName")` or nested `Course.Name`) to booking dict | AC4 |
| 7 | `tools.py` | Add `_format_booking_line(b)` helper: day name, AM/PM time, course name, player/hole labels | AC5 |
| 8 | `tools.py` — `handle_get_my_bookings()` | Replace current bullet format with `_format_booking_line()` calls; add overflow note if > 5 | AC5 |
| 9 | `tools.py` — `handle_get_my_bookings()` | Change no-bookings return to include "Would you like me to check availability and book one?" | AC6 |

**Prerequisite:** Story 017's `_call_session` infrastructure must be in place for items 2 and 5 (session-based customer identity and `client.timezone`).

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Customer ID from call session; identification prompt if absent | ✅ After items 1, 2 |
| AC2 | Today through 30 days ahead | ✅ After items 4, 5 |
| AC3 | Future only, non-cancelled only | ✅ After items 3, 5 (+ existing `Reserved` filter) |
| AC4 | Booking ID, course ID, course name, date, time, player count | ✅ After items 6, 7, 8 |
| AC5 | Natural-language description | ✅ After items 7, 8 |
| AC6 | No bookings → offer to book | ✅ After item 9 |
| AC7 | POS failure → user-friendly error | ✅ Already done (connect descoped) |
