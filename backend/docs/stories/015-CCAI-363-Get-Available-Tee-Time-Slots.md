# Story 015 — CCAI-363: Tool: Get Available Tee Time Slots

**Jira Epic:** [CCAI-341 — EPIC 5: Booking Tools (AI Function Calling)](https://clubcaddie.atlassian.net/browse/CCAI-341)
**Jira Story:** [CCAI-363 — Tool: Get Available Tee Time Slots](https://clubcaddie.atlassian.net/browse/CCAI-363)
**Type:** Story
**Priority:** P3 - Important
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

When a golfer asks "what times are available?" or begins the booking flow, the AI calls `get_available_slots`. The tool receives what the caller said (date expressions like "tomorrow" or "this Saturday", player count, holes, and an optional preferred time), resolves the spoken date to a real calendar date using the course's local timezone, optionally restricts the search window to ±2 hours around the preferred time, fetches live slot availability from the POS, and returns a human-readable list of times — with the booking identifiers the AI will need when the caller confirms a slot.

This story covers: spoken date resolution, timezone-aware calendar math, advance booking window pre-check (no POS call if out of range), ±2h preferred-time windowing, slot sorting and capping at 8, response formatting, and timeout/error handling.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Tool accepts: date expression (spoken), players, holes, optional preferred time | ⚠️ Partial |
| AC2 | A deterministic date resolution function — not the AI — converts spoken date expressions using the course's local timezone | ❌ Missing |
| AC3 | All times returned in course's local timezone with timezone label | ⚠️ Partial |
| AC4 | If date is beyond max advance booking window, inform AI without contacting POS | ❌ Missing |
| AC5 | Tool requests available slots from POS for resolved date and time window | ✅ Done |
| AC6 | If preferred time provided, search window is ±2h; if not, full operating day | ❌ Missing |
| AC7 | Maximum 8 slots returned — the 8 closest to the golfer's preferred time | ⚠️ Partial |
| AC8 | Tool returns natural-language description, not raw data | ⚠️ Partial |
| AC9 | If no slots available, clear message including date and player count | ✅ Done |
| AC10 | If POS request fails or exceeds 3 seconds, user-friendly error message | ⚠️ Partial |
| AC11 | Each slot result includes the slot identifier needed by pricing and booking tools | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — `FunctionSchema("get_available_slots")`, `handle_get_available_slots()` |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — `GolflerClient.get_available_slots()`, `get_tee_settings()` |
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `run_bot()` provides `ctx.get("timezone")`; passes `golfler_client` to `register_tools()` |

No Angular or ASP.NET changes required.

---

## What Is Done

### AC5 — Live slot availability fetched from POS ✅

**File:** `golfler_client.py` lines 111–160

`GolflerClient.get_available_slots()` calls `GET /api/TeeTimesV2/Get` with `courseId`, `Date`, `startTime`, `endTime`, `Players`, `holes`, `emailId`. It parses `SlotsSchedule[]`, keeps only slots where `PlayersAvailable > 0`, and maps each to a result dict:

```python
result.append({
    "start_time":          s.get("StartTime", "")[:5],
    "end_time":            s.get("EndTime", "")[:5],
    "hole_group":          s.get("HoleGroup") or s.get("HoleGroupAlias") or "front",
    "uuid":                pp.get("UUID", ""),
    "tee_pricing_plan_id": pp.get("ID", 0),
    "price":               pp.get("HoleRate_18") or s.get("LowestPrice") or 0,
    "available":           (s.get("PlayersAvailable") or 0) > 0,
})
```

The method caps at `slots[:10]` and filters to available only. The tool handler in `tools.py` calls this correctly.

---

### AC9 — No-slots message includes date and player count ✅

**File:** `tools.py` line 247

```python
return f"No available tee times found on {date} for {players} player(s) between {start_time} and {end_time}."
```

Includes the resolved date and player count as required.

---

### AC11 — Slot identifiers for booking included in response ✅

**File:** `tools.py` lines 240–246

Each slot line includes `PricingPlanId` and `EndTime` which are what `book_tee_time` needs. Even though `uuid` is not in the response text, `handle_book_tee_time()` always resolves the UUID fresh via `get_slot_details()` (lines 285–308 of `tools.py`) — so the absence of UUID in the slot response is not a blocker. `tee_pricing_plan_id` + `start_time` + `end_time` are sufficient for the booking tool to proceed.

---

## What Is Missing

### Gap 1 — AC2: No Date Resolution Function; AI Resolves the Date Itself

**File:** `tools.py` — current schema, lines 63–65

```python
"date": {"type": "string", "description": "Date in YYYY-MM-DD format."},
```

The description `"Date in YYYY-MM-DD format."` means GPT-4o must interpret and resolve the caller's spoken expression ("tomorrow", "this Saturday") **before** calling the tool. AC2 explicitly says "A deterministic date resolution function — not the AI — converts spoken date expressions." The AI's date arithmetic is unreliable: it can miscalculate "this Saturday" depending on how it counts days from the conversation start, or resolve "tomorrow" based on its training-data date rather than the course's local date.

There is also no timezone handling — `ctx.get("timezone")` is available in `run_bot()` (e.g., `"America/Chicago"`) but is never passed to the tool handler.

**Fix 1a — Add `timezone` attribute to `GolflerClient`:**

**File:** `golfler_client.py` — `GolflerClient.__init__`

```python
def __init__(
    self,
    api_key: str,
    course_id: int,
    web_api_base: str = "",
    club_id: int = 0,
    timezone: str = "America/New_York",   # ← new
):
    ...
    self.timezone = timezone
```

**File:** `golfler_client.py` — `golfler_from_course()`

```python
def golfler_from_course(course) -> "GolflerClient":
    return GolflerClient(
        api_key=course.pos_api_key or settings.GOLFLER_API_KEY,
        course_id=course.pos_course_id or settings.GOLFLER_COURSE_ID,
        web_api_base=course.pos_web_api_url or settings.GOLFER_WEB_API_BASE,
        club_id=getattr(course, "pos_club_id", None) or settings.GOLFLER_CLUB_ID,
        timezone=getattr(course, "timezone", "America/New_York"),   # ← new
    )
```

**Fix 1b — Add `_resolve_date()` to `tools.py`:**

```python
import re
import zoneinfo
import datetime

_WEEKDAY_MAP = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
    # Common abbreviations
    "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6,
}

def _resolve_date(expression: str, timezone_str: str = "America/New_York") -> str:
    """Convert a spoken date expression to YYYY-MM-DD in the course's local timezone.

    Handles: today, tomorrow, day after tomorrow, this/next <weekday>,
    month+day expressions ("June 15"), and passthrough of already-resolved YYYY-MM-DD.
    Returns the original expression as a fallback (handler will get an empty POS response).
    """
    try:
        tz = zoneinfo.ZoneInfo(timezone_str)
    except Exception:
        tz = zoneinfo.ZoneInfo("America/New_York")

    today = datetime.datetime.now(tz).date()
    expr = expression.strip().lower()

    # Passthrough: already YYYY-MM-DD
    if re.match(r"^\d{4}-\d{2}-\d{2}$", expr):
        return expr

    # Relative keywords
    if expr in ("today", "tonight", "this evening"):
        return today.strftime("%Y-%m-%d")
    if expr == "tomorrow":
        return (today + datetime.timedelta(days=1)).strftime("%Y-%m-%d")
    if expr in ("day after tomorrow", "the day after tomorrow"):
        return (today + datetime.timedelta(days=2)).strftime("%Y-%m-%d")

    # Weekday expressions: "this Saturday", "next Monday", "Saturday"
    for day_name, day_num in _WEEKDAY_MAP.items():
        if day_name in expr:
            days_ahead = (day_num - today.weekday()) % 7
            if "next" in expr:
                # "next Saturday" → always next week's Saturday, not today even if today is Saturday
                days_ahead = days_ahead if days_ahead > 0 else 7
                days_ahead += 7   # force to the following week
            elif days_ahead == 0:
                # "this Saturday" when today is Saturday → today (nearest upcoming = today)
                pass  # days_ahead == 0 → today
            return (today + datetime.timedelta(days=days_ahead)).strftime("%Y-%m-%d")

    # Month+day: "June 15", "Jun 15", "6/15"
    for fmt in ("%B %d", "%b %d", "%m/%d"):
        try:
            parsed = datetime.datetime.strptime(expression.strip(), fmt)
            candidate = parsed.date().replace(year=today.year)
            if candidate < today:
                candidate = candidate.replace(year=today.year + 1)
            return candidate.strftime("%Y-%m-%d")
        except ValueError:
            continue

    # Fallback: return raw expression; POS will return empty slots
    logger.warning(f"_resolve_date: unrecognised expression {expression!r}, passing through")
    return expression
```

**Fix 1c — Update `date` parameter description in the schema:**

```python
"date": {
    "type": "string",
    "description": (
        "Date or date expression as spoken by the caller. "
        "Examples: 'today', 'tomorrow', 'this Saturday', 'next Monday', 'June 15', '2026-06-15'. "
        "Pass exactly what the caller said — do not resolve the date yourself."
    ),
},
```

---

### Gap 2 — AC1 / AC6: No `preferred_time` Parameter; ±2h Windowing Not in Handler

**File:** `tools.py` — current schema, lines 67–70

The schema exposes `start_time` and `end_time` as direct parameters:

```python
"start_time": {"type": "string", "description": "Earliest time HH:MM. Default 07:00."},
"end_time":   {"type": "string", "description": "Latest time HH:MM. Default 18:00."},
```

This means GPT-4o is expected to compute the ±2h window and pass the resulting `start_time`/`end_time`. AC6 says the ±2h windowing must happen **inside the tool** based on a `preferred_time` parameter. The AI should pass what the caller said ("around 9", "morning", "9am") and the tool computes the window.

The current handler signature also lacks timezone awareness for computing the operating-day window (uses hardcoded `"07:00"` / `"18:00"` defaults rather than fetching from `get_tee_settings()`).

**Fix 2a — Add `_parse_time()` helper:**

```python
def _parse_time(expr: str) -> int | None:
    """Convert a time expression to minutes-from-midnight. Returns None if not parseable."""
    expr = expr.strip().lower()
    if "morning" in expr or "early" in expr:
        return 9 * 60     # 9:00 AM
    if "afternoon" in expr or "lunch" in expr:
        return 13 * 60    # 1:00 PM
    if "evening" in expr or "sunset" in expr or "late" in expr:
        return 17 * 60    # 5:00 PM
    # HH:MM
    m = re.match(r"^(\d{1,2}):(\d{2})$", expr)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    # 9am / 9:30pm
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)$", expr)
    if m:
        h, mins, period = int(m.group(1)), int(m.group(2) or 0), m.group(3)
        if period == "pm" and h != 12:
            h += 12
        if period == "am" and h == 12:
            h = 0
        return h * 60 + mins
    return None
```

**Fix 2b — Replace `start_time`/`end_time` schema params with `preferred_time`:**

```python
FunctionSchema(
    name="get_available_slots",
    description=(
        "Get available tee time slots for a given date. "
        "Use when the caller asks what times are open or wants to book. "
        "Pass the caller's email from lookup_customer if available."
    ),
    properties={
        "date": {
            "type": "string",
            "description": (
                "Date or date expression as spoken by the caller. "
                "Examples: 'today', 'tomorrow', 'this Saturday', 'next Monday', 'June 15'. "
                "Pass exactly what the caller said — do not resolve the date yourself."
            ),
        },
        "players": {
            "type": "integer",
            "description": "Number of players. Default 1.",
        },
        "holes": {
            "type": "integer",
            "description": "9 or 18 holes. Default 18.",
        },
        "preferred_time": {
            "type": "string",
            "description": (
                "Preferred tee time as spoken by the caller. "
                "Examples: '9am', '9:30', 'morning', 'afternoon', 'around noon'. "
                "Omit if the caller expressed no time preference."
            ),
        },
        "email": {
            "type": "string",
            "description": "Caller's email address from lookup_customer. Pass empty string if unknown.",
        },
    },
    required=["date"],
)
```

**Fix 2c — Update `handle_get_available_slots()` signature and windowing logic:**

```python
async def handle_get_available_slots(
    client: GolflerClient,
    date: str,
    players: int = 1,
    holes: int = 18,
    preferred_time: str = "",   # replaces start_time / end_time
    email: str = "",
) -> str:
    logger.info(
        f"Tool: get_available_slots(date={date!r}, players={players}, "
        f"holes={holes}, preferred_time={preferred_time!r})"
    )

    # Step 1 — Resolve spoken date → YYYY-MM-DD in course's local timezone
    timezone_str = getattr(client, "timezone", "America/New_York")
    date_str = _resolve_date(date, timezone_str)

    # Step 2 — Fetch operating hours for window computation (and advance-booking check)
    tee_settings = await client.get_tee_settings()
    op_start_str = tee_settings["start_time"][:5]   # "HH:MM"
    op_end_str   = tee_settings["end_time"][:5]
    op_start_min = _parse_time(op_start_str) or (7 * 60)
    op_end_min   = _parse_time(op_end_str)   or (19 * 60)

    # Step 3 — Compute search window
    preferred_min = _parse_time(preferred_time) if preferred_time else None
    if preferred_min is not None:
        window_start = max(op_start_min, preferred_min - 120)  # ±2h clamped to operating hours
        window_end   = min(op_end_min,   preferred_min + 120)
    else:
        window_start = op_start_min
        window_end   = op_end_min

    def _mins_to_hhmm(m: int) -> str:
        return f"{m // 60:02d}:{m % 60:02d}"

    start_time = _mins_to_hhmm(window_start)
    end_time   = _mins_to_hhmm(window_end)

    # Step 4 — Fetch slots from POS (with 3s timeout per AC10)
    if client.web_api_base:
        try:
            slots = await asyncio.wait_for(
                client.get_available_slots(date_str, start_time, end_time, players, holes, email),
                timeout=3.0,
            )
        except asyncio.TimeoutError:
            logger.warning("get_available_slots POS request timed out after 3s")
            return (
                "I'm unable to check availability right now — the request took too long. "
                "Please try again in a moment."
            )
        except Exception as e:
            logger.error(f"get_available_slots error: {e}")
            return "I was unable to retrieve availability at this time. Please try again or contact the pro shop."

        # Step 5 — Sort by proximity to preferred time, cap at 8 (AC7)
        if preferred_min is not None:
            slots.sort(key=lambda s: abs((_parse_time(s["start_time"]) or 0) - preferred_min))
        slots = slots[:8]

        # Step 6 — Format response (AC8 + AC11)
        tz_label = _get_tz_label(timezone_str)

        if slots:
            date_display = _format_date_display(date_str, timezone_str)
            player_str = f"{players} player" if players == 1 else f"{players} players"
            lines = [
                f"Available tee times on {date_display} for {player_str}, {holes} holes"
                + (f" (all times {tz_label})" if tz_label else "") + ":"
            ]
            for s in slots:
                price_str = f" — ${s['price']:.0f} per player" if s.get("price") else ""
                start_display = _format_time_display(s["start_time"])
                lines.append(
                    f"  • {start_display}{price_str} "
                    f"[PricingPlanId={s['tee_pricing_plan_id']}, "
                    f"start={s['start_time']}, end={s['end_time']}]"
                )
            return "\n".join(lines)

        player_str = f"{players} player" if players == 1 else f"{players} players"
        return (
            f"No available tee times found on {date_str} for {player_str} "
            f"between {start_time} and {end_time}."
        )

    # Fallback — web_api_base not configured
    return (
        f"Live availability is not connected. "
        f"Schedule info: slots every {tee_settings['interval_minutes']} minutes, "
        f"from {op_start_str} to {op_end_str}, max {tee_settings['max_players']} players per slot. "
        f"Ask the caller what time they'd like and I'll attempt to book it."
    )
```

**Required helper functions:**

```python
def _get_tz_label(timezone_str: str) -> str:
    """Return the timezone abbreviation (e.g. 'EDT', 'CST') for the given timezone string."""
    try:
        tz = zoneinfo.ZoneInfo(timezone_str)
        return datetime.datetime.now(tz).strftime("%Z")
    except Exception:
        return ""

def _format_date_display(date_str: str, timezone_str: str) -> str:
    """Format 'YYYY-MM-DD' as 'Sunday, June 14' in the given timezone."""
    try:
        tz = zoneinfo.ZoneInfo(timezone_str)
        d = datetime.date.fromisoformat(date_str)
        return d.strftime("%A, %B %-d")   # "Sunday, June 14"
    except Exception:
        return date_str

def _format_time_display(hhmm: str) -> str:
    """Format '09:00' as '9:00 AM', '13:30' as '1:30 PM'."""
    try:
        h, m = int(hhmm[:2]), int(hhmm[3:5])
        period = "AM" if h < 12 else "PM"
        h12 = h % 12 or 12
        return f"{h12}:{m:02d} {period}"
    except Exception:
        return hhmm
```

---

### Gap 3 — AC4: No Advance Booking Window Check

**File:** `tools.py` — `handle_get_available_slots()`; `golfler_client.py` — `get_tee_settings()`

No check exists. If a caller asks about a date 6 months out but the course only allows 30-day advance booking, the tool still sends a full POS request, which either returns empty results or an error — with no explanation to the caller.

The `GET /api/TeeTimesV2/Get` POS call will return an empty `SlotsSchedule` for out-of-window dates, but the error message ("No available tee times found...") does not explain **why**. AC4 requires a clear, proactive message before the POS call: `"Bookings open [X] days in advance. The earliest available date is [date]."`

**Fix 3a — Extend `get_tee_settings()` to parse `max_advance_days`:**

The POS `POST /api/Course/TeeSettings` response includes a `Settings` name-value list. One of the entries is likely `"MaxAdvancedBookingDays"` (exact key name TBD — varies by POS configuration). Extend the parser:

```python
return {
    "interval_minutes":  int(smap.get("Interval", 30) or 30),
    "start_time":        smap.get("Start Time") or smap.get("StartTime") or "07:00:00",
    "end_time":          smap.get("End Time") or smap.get("EndTime") or "19:00:00",
    "max_players":       int(tss.get("MaxNumber") or 4),
    "max_advance_days":  int(smap.get("MaxAdvancedBookingDays") or smap.get("MaxAdvanceBookingDays") or 0) or None,
    # None means "unknown" — skip the pre-check rather than blocking incorrectly
}
```

**Fix 3b — Pre-check in `handle_get_available_slots()` after `get_tee_settings()` call:**

```python
# Advance booking window check (AC4)
max_advance_days = tee_settings.get("max_advance_days")
if max_advance_days:
    try:
        tz = zoneinfo.ZoneInfo(timezone_str)
        today_local = datetime.datetime.now(tz).date()
        requested_date = datetime.date.fromisoformat(date_str)
        days_out = (requested_date - today_local).days
        if days_out > max_advance_days:
            earliest = (today_local + datetime.timedelta(days=1)).strftime("%A, %B %-d")
            return (
                f"Bookings open {max_advance_days} days in advance. "
                f"The earliest available date is {earliest}. "
                f"Would you like to check availability for a date closer to today?"
            )
    except Exception:
        pass  # date parse failure — continue to POS call
```

**Note on `max_advance_days = None`:** If the POS settings list does not include the advance-booking key (or the course has no restriction), `max_advance_days` will be `None` and the pre-check is skipped — the POS call proceeds as normal. This is the safe default.

---

### Gap 4 — AC3: No Timezone Label in Response

**File:** `tools.py` lines 238–246

Current response:

```
Available tee times on 2026-06-14 for 2 player(s), 18 holes:
  • 09:00 — $45.00 (PricingPlanId: 124, EndTime: 09:30)
```

AC3 says all times must include the timezone label. The fix is in the `_get_tz_label()` helper (already defined in Gap 2) and the updated response format in Gap 2's fix. The response header becomes:

```
Available tee times on Sunday, June 14 for 2 players, 18 holes (all times EDT):
  • 9:00 AM — $45 per player [PricingPlanId=124, start=09:00, end=09:30]
```

This is handled entirely by the updated `handle_get_available_slots()` — no changes to `golfler_client.py`.

---

### Gap 5 — AC7: Returns 6 Slots Not 8; No Proximity Sorting

**File:** `tools.py` line 239

```python
for s in slots[:6]:   # ← should be 8
```

The Jira AC says "the 8 closest to the golfer's preferred time" — implying:
1. Cap at 8 (not 6)
2. Sort by proximity to preferred time when one is given

The `golfler_client.get_available_slots()` already returns up to 10 available slots (`slots[:10]`, line 146 of `golfler_client.py`) — so there's headroom. The fix (sorting + `[:8]` cap) is included in the updated handler in Gap 2's fix.

---

### Gap 6 — AC8: Response Mixes Raw Field Names With Natural Language

**File:** `tools.py` lines 240–245

Current format:

```python
f"  • {s['start_time']}{price} "
f"(PricingPlanId: {s['tee_pricing_plan_id']}, "
f"EndTime: {s['end_time']})"
```

Output example: `• 09:00 — $45.00 (PricingPlanId: 124, EndTime: 09:30)` — the field names `PricingPlanId` and `EndTime` are raw API field names, not natural language.

The Jira AC says the response should be a "natural-language description of available times, not raw data." However, AC11 requires slot identifiers for the booking tool — so we cannot remove the metadata. The fix is to make the metadata compact and bracket-delimited so the LLM can extract it, while the display text is human-readable:

```
  • 9:00 AM — $45 per player [PricingPlanId=124, start=09:00, end=09:30]
```

The metadata in `[...]` is machine-readable for the LLM but does not appear in the spoken response (the LLM speaks the natural language portion and stores the metadata in context for booking).

This is handled by the updated handler in Gap 2's fix.

---

### Gap 7 — AC10: POS Timeout Is 8 Seconds, Not 3 Seconds

**File:** `golfler_client.py` line 130

```python
res = await self._client.get(
    f"{self.web_api_base}/api/TeeTimesV2/Get",
    ...
    timeout=8.0,   # ← AC10 requires 3 seconds
)
```

The 8-second timeout is appropriate for write operations (booking, cancel, modify) but too long for slot availability — a caller asking "what times are open?" should not wait 8 seconds for an error. AC10 specifies 3 seconds.

**Do NOT change `golfler_client.py`.** The httpx `timeout=8.0` on `get_available_slots` serves as a lower-level network fallback. The 3-second AC10 requirement is enforced at the handler layer via `asyncio.wait_for`, which cancels the coroutine cleanly and gives an immediate user-friendly message. The httpx client's own timeout is never hit in practice because `asyncio.wait_for` fires first.

The fix is already shown in Gap 2's updated handler:

```python
slots = await asyncio.wait_for(
    client.get_available_slots(date_str, start_time, end_time, players, holes, email),
    timeout=3.0,
)
```

Also add `get_available_slots` to `_TOOL_TIMEOUTS` with a slightly higher value to ensure Pipecat doesn't cancel the handler before `asyncio.wait_for` has a chance to fire:

```python
_TOOL_TIMEOUTS: dict[str, float] = {
    "get_available_slots": 5.0,   # ← new: 3s asyncio.wait_for + 2s buffer for formatting
    "cancel_booking":      35.0,
    "modify_booking":      35.0,
}
```

---

## Current Flow (Annotated)

```
Caller: "What times are available this Saturday for 2 people?"
    │
    GPT-4o resolves "this Saturday" → YYYY-MM-DD                ← AC2 ❌ (should be tool's job)
    GPT-4o calculates start_time/end_time for the whole day      ← AC6 ❌ (no preferred_time concept)
    │
    Tool: get_available_slots(date="2026-06-20", players=2, holes=18, start_time="07:00", end_time="18:00")
    │
    GolflerClient.get_available_slots()                          ← AC5 ✅
      → GET /api/TeeTimesV2/Get, timeout=8s                     ← AC10 ⚠️ (should be 3s)
      → Returns up to 10 available slots
    │
    Handler returns first 6 slots                               ← AC7 ⚠️ (should be 8, no proximity sort)
      "Available tee times on 2026-06-20..."                    ← AC3 ⚠️ (no timezone label)
      "• 09:00 (PricingPlanId: 124, EndTime: 09:30)"           ← AC8 ⚠️ (raw field names)
    │
    No advance booking check before POS call                    ← AC4 ❌
    No _resolve_date() function                                 ← AC2 ❌
    No preferred_time parameter                                 ← AC1/AC6 ❌
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `golfler_client.py` — `GolflerClient.__init__` | Add `timezone: str = "America/New_York"` parameter + `self.timezone = timezone` | AC2, AC3 |
| 2 | `golfler_client.py` — `golfler_from_course()` | Pass `timezone=getattr(course, "timezone", "America/New_York")` to constructor | AC2, AC3 |
| 3 | `golfler_client.py` — `get_tee_settings()` | Parse `max_advance_days` from settings list (key `MaxAdvancedBookingDays` or `MaxAdvanceBookingDays`); return as `"max_advance_days"` key | AC4 |
| 4 | `tools.py` — module level | Add `_resolve_date(expression, timezone_str)` function | AC2 |
| 5 | `tools.py` — module level | Add `_parse_time(expr)` function | AC1, AC6, AC7 |
| 6 | `tools.py` — module level | Add `_get_tz_label(timezone_str)` function | AC3 |
| 7 | `tools.py` — module level | Add `_format_date_display(date_str, timezone_str)` function | AC8 |
| 8 | `tools.py` — module level | Add `_format_time_display(hhmm)` function | AC8 |
| 9 | `tools.py` — `TOOLS_SCHEMA` | Replace `start_time`/`end_time` params with `preferred_time`; update `date` description to accept spoken expressions | AC1, AC2, AC6 |
| 10 | `tools.py` — `handle_get_available_slots()` | Replace `start_time`/`end_time` params with `preferred_time`; call `_resolve_date()`; compute window from `get_tee_settings()` + ±2h | AC1, AC2, AC6 |
| 11 | `tools.py` — `handle_get_available_slots()` | Add advance booking window pre-check (AC4); return early if date beyond window | AC4 |
| 12 | `tools.py` — `handle_get_available_slots()` | Wrap POS call in `asyncio.wait_for(..., timeout=3.0)` | AC10 |
| 13 | `tools.py` — `handle_get_available_slots()` | Sort slots by proximity to `preferred_min`; cap at `[:8]` not `[:6]` | AC7 |
| 14 | `tools.py` — `handle_get_available_slots()` | Update response format: date display, `(all times TZ)` header, AM/PM times, bracket-delimited metadata | AC3, AC8 |
| 15 | `tools.py` — `_TOOL_TIMEOUTS` | Add `"get_available_slots": 5.0` | AC10 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Tool accepts date expression, players, holes, preferred time | ✅ After items 9, 10 |
| AC2 | Deterministic date resolution function using course timezone | ✅ After items 1, 2, 4, 9, 10 |
| AC3 | Times returned with timezone label | ✅ After items 1, 2, 6, 14 |
| AC4 | Advance booking window check before POS call | ✅ After items 3, 11 |
| AC5 | Live slots fetched from POS | ✅ Already done |
| AC6 | ±2h window if preferred time given; full day otherwise | ✅ After items 5, 9, 10 |
| AC7 | Max 8 slots, sorted by proximity to preferred time | ✅ After items 5, 13 |
| AC8 | Natural-language response with readable times | ✅ After items 7, 8, 14 |
| AC9 | No-slots message includes date and player count | ✅ Already done |
| AC10 | POS fail or 3s timeout → user-friendly error | ✅ After items 12, 15 |
| AC11 | Slot identifier included for pricing/booking tools | ✅ Already done (format improved in item 14) |
