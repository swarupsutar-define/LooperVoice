# Story 021 — CCAI-369: Unavailable Slot — Suggest Alternatives

**Jira Epic:** [CCAI-342 — EPIC 6: Call Fallback & Edge Cases](https://clubcaddie.atlassian.net/browse/CCAI-342)
**Jira Story:** [CCAI-369 — Unavailable Slot — Suggest Alternatives](https://clubcaddie.atlassian.net/browse/CCAI-369)
**Type:** Story
**Priority:** P2 - Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

When `get_available_slots` returns no results for the caller's requested time, the AI currently says "No available tee times found" and leaves it to the LLM to decide what to do next — which produces inconsistent behaviour. This story implements an automatic cascade search strategy inside the handler itself: widen the time window by 2 hours either side, then check the following day at the same window, then ask the caller about a different date. All candidate slots come from the POS — no times are fabricated.

The cascade is entirely contained in `handle_get_available_slots()` in `tools.py`. No Angular or ASP.NET changes are required.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | If no slots for the exact requested time, search window is widened by 2 hours either side, clamped to course operating hours | ❌ Missing |
| AC2 | Up to 3 alternatives closest to the requested time are offered | ❌ Missing |
| AC3 | If no alternatives on the widened window for the requested date, same preferred time is checked on the following day | ❌ Missing |
| AC4 | If the following day also has no availability, the AI asks the caller if they would like to try a different date | ❌ Missing |
| AC5 | All alternative times come directly from the POS — the AI never suggests times it has not verified | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — `handle_get_available_slots()` lines 221–260; `FunctionSchema("get_available_slots")` lines 61–73 |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — `get_available_slots()` lines 111–160; `get_tee_settings()` lines 80–107 |
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `BASE_SYSTEM_PROMPT` BOOKING FLOW step 2 |

No Angular or ASP.NET changes required.

---

## What Is Done

### AC5 — All slots come from the POS ✅

**File:** `golfler_client.py` lines 111–160

`get_available_slots()` calls `GET /api/TeeTimesV2/Get` and returns only real POS slots. The handler in `tools.py` never constructs or suggests times from anywhere else:

```python
slots = await client.get_available_slots(date, start_time, end_time, players, holes, email)
```

This invariant is preserved through all the changes below — every slot returned by the cascade has been validated by a live POS call.

---

### Current "no slots" path — single-message dead end ⚠️

**File:** `tools.py` lines 246–247

```python
return f"No available tee times found on {date} for {players} player(s) between {start_time} and {end_time}."
```

When the POS returns empty, the handler immediately gives up. The LLM reads this message and improvises — sometimes asking the caller to try a different day, sometimes repeating the same slot search, sometimes guessing alternatives. None of those responses come from verified POS data.

---

## What Is Missing

### Gap 1 — AC1 + AC2: No Window Widening or Proximity Sort

**File:** `tools.py` — `handle_get_available_slots()` lines 221–260

No logic exists to re-query the POS with a wider window when the primary search fails.

**Required helpers — add at module level in `tools.py`:**

```python
def _time_to_mins(t: str) -> int:
    """Convert 'HH:MM' or 'HH:MM:SS' to integer minutes from midnight."""
    parts = t.split(":")
    return int(parts[0]) * 60 + int(parts[1])

def _mins_to_time(m: int) -> str:
    """Convert integer minutes from midnight back to 'HH:MM'."""
    return f"{m // 60:02d}:{m % 60:02d}"

def _closest_to_preferred(slots: list[dict], preferred_mins: int, limit: int = 3) -> list[dict]:
    """Return up to `limit` slots sorted by proximity to the preferred time."""
    return sorted(
        slots,
        key=lambda s: abs(_time_to_mins(s["start_time"]) - preferred_mins),
    )[:limit]
```

**Why `preferred_mins`?** The caller asks for a specific time ("around 9am"), not a range. The LLM currently passes `start_time` and `end_time` to model a window around that preference. The midpoint of those two values gives the caller's true preferred time: `preferred_mins = (_time_to_mins(start_time) + _time_to_mins(end_time)) // 2`.

After Story 015 (CCAI-363) is implemented, the schema changes from `start_time`/`end_time` to a single `preferred_time` spoken string. At that point, `preferred_mins = _parse_time(preferred_time)` replaces the midpoint calculation. The widening logic is otherwise identical.

**Operating hours for clamping (AC1):**

The widened window must not extend beyond the course's operating hours. `get_tee_settings()` already returns `start_time` (opening) and `end_time` (closing). To avoid adding sequential latency, run `get_tee_settings()` and the primary slot search in parallel using `asyncio.gather`:

```python
import asyncio
import datetime

_WIDEN_MINS = 120  # 2 hours

async def handle_get_available_slots(
    client: GolflerClient,
    date: str,
    players: int = 1,
    holes: int = 18,
    start_time: str = "07:00",
    end_time: str = "18:00",
    email: str = "",
) -> str:
    logger.info(f"Tool: get_available_slots(date={date}, players={players}, holes={holes})")
    try:
        if not client.web_api_base:
            settings = await client.get_tee_settings()
            return (
                f"Live availability is not connected. "
                f"Schedule info: slots every {settings['interval_minutes']} minutes, "
                f"from {settings['start_time'][:5]} to {settings['end_time'][:5]}, "
                f"max {settings['max_players']} players per slot. "
                f"Ask the caller what time they'd like."
            )

        # ── Run primary search and settings fetch in parallel ────────────────
        primary_coro  = client.get_available_slots(date, start_time, end_time, players, holes, email)
        settings_coro = client.get_tee_settings()
        primary_result, settings_result = await asyncio.gather(
            asyncio.wait_for(primary_coro,  timeout=5.0),
            asyncio.wait_for(settings_coro, timeout=2.0),
            return_exceptions=True,
        )

        # Parse settings (with safe fallback for timeout/error)
        if isinstance(settings_result, Exception):
            logger.warning(f"get_tee_settings failed during slot search: {settings_result}")
            course_open_mins  = _time_to_mins("07:00")
            course_close_mins = _time_to_mins("19:00")
        else:
            course_open_mins  = _time_to_mins(settings_result.get("start_time", "07:00:00")[:5])
            course_close_mins = _time_to_mins(settings_result.get("end_time",   "19:00:00")[:5])

        slots = primary_result if not isinstance(primary_result, Exception) else []

        # Preferred time = midpoint of the requested window (Story 015: use _parse_time(preferred_time))
        preferred_mins = (_time_to_mins(start_time) + _time_to_mins(end_time)) // 2

        # ── AC Primary: exact requested window has results ───────────────────
        if slots:
            lines = [f"Available tee times on {date} for {players} player(s), {holes} holes:"]
            for s in slots[:6]:
                price = f" — ${s['price']:.2f}" if s.get("price") else ""
                lines.append(
                    f"  • {s['start_time']}{price} "
                    f"(PricingPlanId: {s['tee_pricing_plan_id']}, EndTime: {s['end_time']})"
                )
            return "\n".join(lines)

        # ── AC1: Widen ±2 hours, clamp to operating hours ────────────────────
        widened_start = _mins_to_time(max(course_open_mins,  preferred_mins - _WIDEN_MINS))
        widened_end   = _mins_to_time(min(course_close_mins, preferred_mins + _WIDEN_MINS))

        logger.info(f"No slots for {date} {start_time}–{end_time}; widening to {widened_start}–{widened_end}")
        widened_slots = await asyncio.wait_for(
            client.get_available_slots(date, widened_start, widened_end, players, holes, email),
            timeout=5.0,
        )

        # ── AC2: Up to 3 closest to preferred time ───────────────────────────
        if widened_slots:
            alts = _closest_to_preferred(widened_slots, preferred_mins, limit=3)
            lines = [
                f"Your requested time isn't available, but here are alternatives on {date}:"
            ]
            for s in alts:
                price = f" — ${s['price']:.2f}" if s.get("price") else ""
                lines.append(
                    f"  • {s['start_time']}{price} "
                    f"(PricingPlanId: {s['tee_pricing_plan_id']}, EndTime: {s['end_time']})"
                )
            return "\n".join(lines)

        # ── AC3: Check the following day at the same widened window ──────────
        next_date = (
            datetime.date.fromisoformat(date) + datetime.timedelta(days=1)
        ).isoformat()
        logger.info(f"No widened slots on {date}; checking next day {next_date}")
        next_day_slots = await asyncio.wait_for(
            client.get_available_slots(next_date, widened_start, widened_end, players, holes, email),
            timeout=5.0,
        )

        if next_day_slots:
            alts = _closest_to_preferred(next_day_slots, preferred_mins, limit=3)
            lines = [
                f"Nothing available near your preferred time today. "
                f"Here are the closest options on {next_date} instead:"
            ]
            for s in alts:
                price = f" — ${s['price']:.2f}" if s.get("price") else ""
                lines.append(
                    f"  • {s['start_time']}{price} "
                    f"(PricingPlanId: {s['tee_pricing_plan_id']}, EndTime: {s['end_time']})"
                )
            return "\n".join(lines)

        # ── AC4: Nothing found — prompt AI to ask about a different date ─────
        return (
            f"No available tee times found near your preferred time on {date} or {next_date}. "
            "[ACTION: ask the caller if they would like to try a completely different date.]"
        )

    except Exception as e:
        logger.error(f"get_available_slots error: {e}")
        return "I was unable to retrieve availability at this time. Ask the caller what time they'd prefer."
```

---

### Gap 2 — AC4: No System Prompt Guidance for "Different Date" Ask

**File:** `bot.py` — `BASE_SYSTEM_PROMPT` BOOKING FLOW

The current BOOKING FLOW step 2 is:
```
2. Once you have date + players + holes, call get_available_slots and present up to 3 available times.
```

After this change, `get_available_slots` can return alternatives from a widened window, alternatives from the next day, or an `[ACTION: ask the caller about a different date]` directive. The system prompt step 2 needs to acknowledge the widened-alternative and different-date paths so the AI responds correctly:

```
2. Once you have date + players + holes, call get_available_slots.
   - If it returns available times: present up to 3 to the caller.
   - If it returns alternatives near your preferred time (widened window or next day):
     present those alternatives as options.
   - If it says to ask about a different date: ask once — "Would you like to try
     a different date?" then restart from step 1 with the new date.
```

---

### Gap 3 — AC1: `_TOOL_TIMEOUTS` Must Be Increased for Cascade Calls

**File:** `tools.py` — `_TOOL_TIMEOUTS` (lines 601–604)

Currently:
```python
_TOOL_TIMEOUTS: dict[str, float] = {
    "cancel_booking": 35.0,
    "modify_booking":  35.0,
}
```

`get_available_slots` is not in `_TOOL_TIMEOUTS` — it uses the default 10s. With the cascade (parallel primary + settings fetch, then widened search, then next-day search), the worst-case wall time is:
- `asyncio.gather(primary 5s, settings 2s)` → 5s
- Widened search: 5s
- Next-day search: 5s
- Total worst case: 15s

The Pipecat tool timeout must cover this:

```python
_TOOL_TIMEOUTS: dict[str, float] = {
    "cancel_booking":      35.0,
    "modify_booking":      35.0,
    "get_available_slots": 20.0,   # ← new: cascade can take up to ~15s
}
```

---

## Dependency on Story 015 (CCAI-363)

Story 015 (CCAI-363) plans to change the `get_available_slots` schema from `start_time`/`end_time` parameters to a single `preferred_time` spoken expression, resolved by `_parse_time()` in the handler.

This story (CCAI-369) is documented against the **current schema** (`start_time`/`end_time`). The widening logic uses the midpoint of those two values as `preferred_mins`. When Story 015 is implemented:

1. Replace `preferred_mins = (_time_to_mins(start_time) + _time_to_mins(end_time)) // 2`
   with `preferred_mins = _parse_time(preferred_time)` (the `_parse_time()` helper introduced in Story 015).
2. Replace `widened_start = _mins_to_time(...)` parameters in the cascade calls — they use minutes directly.
3. The widened window becomes the cascade's search range; the initial search uses `preferred_mins ± 30min` (or Story 015's resolved window).

Ordering recommendation: implement Story 015 first, then this story — the combined handler is cleaner and avoids the midpoint approximation.

---

## Current vs Fixed Flow (Annotated)

### Current:
```
Caller: "Do you have anything around 9am on Saturday?"
                                                     ← LLM resolves "Saturday" to date
get_available_slots(date="2026-06-20", start_time="08:30", end_time="09:30")
    → POS: GET /TeeTimesV2/Get → [] (no slots in window)
    → "No available tee times found on 2026-06-20 for 1 player(s) between 08:30 and 09:30."
                                                     ← AC1-AC4 not handled; LLM improvises
```

### After fix:
```
Caller: "Do you have anything around 9am on Saturday?"

get_available_slots(date="2026-06-20", start_time="08:30", end_time="09:30")
    preferred_mins = (510 + 570) // 2 = 540 (= 09:00)
    course_open=420 (07:00), course_close=1140 (19:00)

    [primary search: 08:30–09:30] → []               ← no exact match

    [AC1 widen ±2h → 07:00–11:00]                    ← clamped to course open
    → POS: GET /TeeTimesV2/Get → [08:00, 09:00, 10:30, 11:00]

    [AC2 sort by |slot_mins - 540|]:
      09:00 → |540-540| = 0
      08:00 → |480-540| = 60
      10:30 → |630-540| = 90
      → top 3: [09:00, 08:00, 10:30]

    → "Your requested time isn't available, but here are alternatives on 2026-06-20:
         • 09:00 — $45.00 (PricingPlanId: 12, EndTime: 09:30)
         • 08:00 — $45.00 (PricingPlanId: 12, EndTime: 08:30)
         • 10:30 — $45.00 (PricingPlanId: 12, EndTime: 11:00)"  ← AC2 ✅

--- alternate path: widened also empty ---

    [AC3: check 2026-06-21 at 07:00–11:00] → [09:00, 10:00]
    → "Nothing available near your preferred time today.
       Here are the closest options on 2026-06-21 instead:
         • 09:00 — $45.00 ..."                        ← AC3 ✅

--- alternate path: next day also empty ---

    → "No available tee times near your preferred time on 2026-06-20 or 2026-06-21.
       [ACTION: ask the caller if they would like to try a completely different date.]"
    LLM: "Unfortunately I couldn't find any options near 9am this Saturday or Sunday.
          Would you like to try a different date?"    ← AC4 ✅
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `tools.py` — module level | Add `_time_to_mins(t: str) -> int` helper | AC1, AC2, AC3 |
| 2 | `tools.py` — module level | Add `_mins_to_time(m: int) -> str` helper | AC1, AC3 |
| 3 | `tools.py` — module level | Add `_closest_to_preferred(slots, preferred_mins, limit=3) -> list[dict]` helper | AC2 |
| 4 | `tools.py` — `handle_get_available_slots()` | Run primary search and `get_tee_settings()` in parallel with `asyncio.gather` + `asyncio.wait_for` | AC1 |
| 5 | `tools.py` — `handle_get_available_slots()` | Compute `preferred_mins` as midpoint of `start_time`/`end_time` (or `_parse_time(preferred_time)` after Story 015) | AC2, AC3 |
| 6 | `tools.py` — `handle_get_available_slots()` | On empty primary result: compute `widened_start`/`widened_end` clamped to operating hours; re-query POS | AC1 |
| 7 | `tools.py` — `handle_get_available_slots()` | On non-empty widened result: apply `_closest_to_preferred(..., limit=3)` and return with "alternatives on {date}" prefix | AC2 |
| 8 | `tools.py` — `handle_get_available_slots()` | On empty widened result: compute `next_date = date + 1 day`; re-query POS with widened window | AC3 |
| 9 | `tools.py` — `handle_get_available_slots()` | On non-empty next-day result: apply `_closest_to_preferred(..., limit=3)` and return with "next day" prefix | AC3 |
| 10 | `tools.py` — `handle_get_available_slots()` | On empty next-day result: return no-alternatives message with `[ACTION: ask about different date]` directive | AC4 |
| 11 | `tools.py` — `_TOOL_TIMEOUTS` | Add `"get_available_slots": 20.0` | AC1 |
| 12 | `bot.py` — `BASE_SYSTEM_PROMPT` BOOKING FLOW step 2 | Update to document widened-alternatives and different-date-ask paths | AC4 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Search window widened ±2 hours, clamped to operating hours | ✅ After items 4, 6 |
| AC2 | Up to 3 alternatives closest to requested time | ✅ After items 3, 7, 9 |
| AC3 | Following day checked when widened same-day window is empty | ✅ After items 8, 9 |
| AC4 | AI asks about different date when both day and next day are empty | ✅ After items 10, 12 |
| AC5 | All times come from POS — no fabricated alternatives | ✅ Already done — preserved through all changes |
