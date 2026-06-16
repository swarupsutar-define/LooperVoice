# Story 016 — CCAI-364: Tool: Get Slot Pricing

**Jira Epic:** [CCAI-341 — EPIC 5: Booking Tools (AI Function Calling)](https://clubcaddie.atlassian.net/browse/CCAI-341)
**Jira Story:** [CCAI-364 — Tool: Get Slot Pricing](https://clubcaddie.atlassian.net/browse/CCAI-364)
**Type:** Story
**Priority:** P2 - Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

Before the AI calls `book_tee_time`, it must quote an accurate price to the caller and receive explicit confirmation. This story introduces a new `get_slot_pricing` tool that sits between slot selection and booking: it calls the POS `SlotDetails` endpoint with the customer's ID (enabling member rates), returns price per player and total as a natural-language string, and provides the UUID the booking tool needs.

The system prompt's booking flow also needs updating to insert the pricing step and to define what counts as a valid confirmation versus an ambiguous response that needs a reconfirmation prompt.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Tool accepts: slot identifier, date, time details, player count, holes | ❌ Missing |
| AC2 | Customer identifier always included in pricing request if available (member pricing) | ❌ Missing |
| AC3 | Tool requests pricing from POS for the selected slot | ❌ Missing |
| AC4 | Tool returns price per player and total price as a natural-language string | ❌ Missing |
| AC5 | AI quotes price and asks for explicit confirmation before booking | ❌ Missing |
| AC6 | AI requires clear verbal confirmation; ambiguous responses prompt reconfirmation | ⚠️ Partial |
| AC7 | If pricing request fails, AI offers to contact pro shop rather than guessing | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | `tools.py` — new `FunctionSchema`, new handler, `_HANDLER_MAP`, `_TOOL_STAGES`, `_TOOL_TIMEOUTS` |
| Python LooperVoice | `D:\LooperVoice\server` | `bot.py` — `BASE_SYSTEM_PROMPT` booking flow (lines 102–106) |
| Python LooperVoice | `D:\LooperVoice\server` | `golfler_client.py` — `get_slot_details()` already exists; no changes needed |

No Angular or ASP.NET changes required.

---

## What Is Done

### AC6 — Partial: `book_tee_time` description guards against unconfirmed booking ⚠️

**File:** `tools.py` lines 78–79

```python
description=(
    "Book a tee time for the caller. Only call AFTER the caller confirms "
    "the date, time, and player count. ..."
)
```

The "Only call AFTER the caller confirms" instruction prevents GPT-4o from booking without any consent. What's missing: there is no `get_slot_pricing` step in the booking flow, so the AI confirms without having first quoted a price. There is also no explicit list of valid confirmation phrases ("yes", "confirm", "go ahead", "book it") and no reconfirmation rule for ambiguous responses.

---

## What Is Missing

### Gap 1 — AC1 / AC2 / AC3 / AC4: No `get_slot_pricing` Tool Exists

The `get_slot_pricing` tool is absent from:
- `TOOLS_SCHEMA` in `tools.py`
- `_HANDLER_MAP` in `tools.py`
- `_TOOL_STAGES` in `tools.py`

The underlying POS method `GolflerClient.get_slot_details()` (`POST /api/TeeTimesV2/SlotDetails`, `golfler_client.py` lines 164–221) already exists and accepts `customer_id` for member-rate pricing. It returns per-plan dicts with `uuid`, `id`, `hole_rate_9`, `hole_rate_18`, `price_9`, `price_18`. It is currently called **only** inside `handle_book_tee_time()` after the caller has confirmed — too late for a price quote.

---

**Fix 1a — New `FunctionSchema` in `TOOLS_SCHEMA`:**

Insert between `get_available_slots` and `book_tee_time`:

```python
FunctionSchema(
    name="get_slot_pricing",
    description=(
        "Get the price for a specific tee time slot. "
        "ALWAYS call this after the caller selects a slot and BEFORE calling book_tee_time. "
        "Include customer_id from lookup_customer if known — this enables member pricing. "
        "Use the PricingPlanId, start, and end values from get_available_slots."
    ),
    properties={
        "date": {
            "type": "string",
            "description": "Date in YYYY-MM-DD format.",
        },
        "start_time": {
            "type": "string",
            "description": "Slot start time in HH:MM format from get_available_slots.",
        },
        "end_time": {
            "type": "string",
            "description": "Slot end time in HH:MM format from get_available_slots.",
        },
        "players": {
            "type": "integer",
            "description": "Number of players.",
        },
        "holes": {
            "type": "integer",
            "description": "9 or 18 holes. Default 18.",
        },
        "tee_pricing_plan_id": {
            "type": "integer",
            "description": "PricingPlanId from the chosen slot in get_available_slots.",
        },
        "customer_id": {
            "type": "integer",
            "description": "Customer ID from lookup_customer. Pass 0 if unknown.",
        },
    },
    required=["date", "start_time", "end_time", "players", "tee_pricing_plan_id"],
),
```

---

**Fix 1b — New `handle_get_slot_pricing()` handler in `tools.py`:**

```python
async def handle_get_slot_pricing(
    client: GolflerClient,
    date: str,
    start_time: str,
    end_time: str,
    players: int,
    tee_pricing_plan_id: int,
    holes: int = 18,
    customer_id: int = 0,
) -> str:
    """Called after the caller selects a slot, before booking confirmation."""
    logger.info(
        f"Tool: get_slot_pricing(date={date}, start={start_time}, players={players}, "
        f"plan_id={tee_pricing_plan_id}, customer_id={customer_id})"
    )
    try:
        plans = await asyncio.wait_for(
            client.get_slot_details(date, customer_id, start_time, end_time),
            timeout=5.0,
        )
    except asyncio.TimeoutError:
        logger.warning("get_slot_pricing timed out after 5s")
        return (
            "I'm unable to retrieve pricing right now — the request took too long. "
            "Please contact the pro shop directly for an accurate quote before we proceed."
        )
    except Exception as e:
        logger.error(f"get_slot_pricing error: {e}")
        return (
            "Pricing is unavailable at this time. "
            "Please contact the pro shop directly for an accurate quote."
        )

    # Match by plan ID first, then by hole availability, then first plan as fallback
    matched = next((p for p in plans if p["id"] == tee_pricing_plan_id), None)
    if not matched:
        matched = next((p for p in plans if p.get(f"hole_rate_{holes}") is not None), None)
    if not matched:
        matched = plans[0] if plans else None

    if not matched:
        return (
            "Pricing details are not available for this slot. "
            "Please contact the pro shop directly for an accurate quote."
        )

    price_per_player = matched.get(f"price_{holes}") or 0.0
    total = round(float(price_per_player) * players, 2)
    player_str = "player" if players == 1 else "players"
    rate_context = "member rate" if customer_id else "standard rate"

    if price_per_player:
        price_line = (
            f"${price_per_player:.2f} per player — total ${total:.2f} for {players} {player_str} "
            f"({rate_context})"
        )
    else:
        price_line = f"price on request ({rate_context})"

    return (
        f"Pricing for {date} at {start_time}, {holes} holes: {price_line}. "
        f"[PricingPlanId={matched['id']}, uuid={matched['uuid']!r}, "
        f"start={start_time}, end={end_time}]"
    )
```

**Why include `[PricingPlanId=..., uuid=..., ...]` in the pricing response:**

The pricing response embeds the resolved UUID and confirmed `PricingPlanId`. The AI stores these in its context and passes them when calling `book_tee_time`. This means `handle_book_tee_time()` can skip the redundant `get_slot_details()` call for the normal flow — but the existing UUID-resolution fallback in `handle_book_tee_time()` is kept as a safety net for cases where context is lost.

---

**Fix 1c — Register the new handler:**

```python
# _TOOL_STAGES
_TOOL_STAGES = {
    ...
    "get_slot_pricing": "pricing",   # ← new
    ...
}

# _HANDLER_MAP
_HANDLER_MAP = {
    "lookup_customer":       handle_lookup_customer,
    "get_available_slots":   handle_get_available_slots,
    "get_slot_pricing":      handle_get_slot_pricing,   # ← new
    "book_tee_time":         handle_book_tee_time,
    ...
}

# _TOOL_TIMEOUTS
_TOOL_TIMEOUTS: dict[str, float] = {
    "get_slot_pricing": 6.0,   # ← new: 5s asyncio.wait_for + 1s buffer
    "cancel_booking":   35.0,
    "modify_booking":   35.0,
}
```

---

### Gap 2 — AC5: System Prompt Booking Flow Has No Pricing Step

**File:** `bot.py` lines 102–106

Current booking flow:

```
BOOKING FLOW:
1. Ask for the date. If the caller has not mentioned the number of players, ask next.
   If holes (9 or 18) were not mentioned, ask next. Ask ONE question at a time.
2. Once you have date + players + holes, call get_available_slots and present up to 3 available times.
3. Once the caller picks a slot, confirm: "I'll book [time] on [date] for [N] player(s),
   [9/18] holes. Shall I confirm?"
4. On confirmation, call book_tee_time IMMEDIATELY. Do NOT call get_available_slots again.
```

Step 3 skips pricing entirely — the AI confirms a slot without knowing or stating the price. Step 4 calls `book_tee_time` without a prior `get_slot_pricing` call.

**Fix — Updated booking flow in `BASE_SYSTEM_PROMPT`:**

```
BOOKING FLOW:
1. Ask for the date. If the caller has not mentioned the number of players, ask next.
   If holes (9 or 18) were not mentioned, ask next. Ask ONE question at a time.
2. Once you have date + players + holes, call get_available_slots and present up to 3 available times.
3. Once the caller picks a slot, call get_slot_pricing immediately with the PricingPlanId,
   start, end, date, players, holes, and customer_id (from lookup_customer — use 0 if unknown).
4. After get_slot_pricing returns, quote the price exactly:
   "That'll be [price per player] per player — [total] total. Shall I go ahead and book that?"
5. Wait for a clear verbal YES before calling book_tee_time.
   Valid confirmations: "yes", "yeah", "confirm", "go ahead", "book it", "sure", "please", "do it".
   If the response is ambiguous (e.g. "okay", "alright", "fine"), re-ask:
   "Just to confirm — shall I book the [time] slot for [total]?"
6. On clear confirmation, call book_tee_time IMMEDIATELY with the uuid and tee_pricing_plan_id
   from the get_slot_pricing response. Do NOT call get_available_slots again.

PRICING FAILURE: If get_slot_pricing returns an error, tell the caller:
"I'm having trouble getting the price right now. Please contact the pro shop directly
for an accurate quote." Do NOT call book_tee_time if the price is unknown.
```

---

### Gap 3 — AC6: No Reconfirmation Rule for Ambiguous Responses

**File:** `bot.py` lines 102–106 (booking flow) and lines 78–79 (tool description)

The `book_tee_time` tool description says "Only call AFTER the caller confirms" but does not define what counts as confirmation versus ambiguity. "Okay" and "alright" are common ambiguous responses that a golfer might say while still deciding. Without an explicit rule, GPT-4o may treat them as confirmations.

The system prompt fix (Gap 2 step 5) adds the reconfirmation rule. The `book_tee_time` tool description also needs a small update to reference `get_slot_pricing`:

**Current `book_tee_time` description:**
```python
description=(
    "Book a tee time for the caller. Only call AFTER the caller confirms "
    "the date, time, and player count. Use uuid and tee_pricing_plan_id from get_available_slots."
)
```

**Updated:**
```python
description=(
    "Book a tee time for the caller. Only call AFTER the caller gives a clear YES to the price "
    "quoted by get_slot_pricing. Use uuid and tee_pricing_plan_id from get_slot_pricing. "
    "If get_slot_pricing was not called yet, call it first — never book without quoting the price."
)
```

---

## Current Booking Flow (Annotated)

```
Caller: "I'd like to book 9am this Saturday for 2 players"
    │
    get_available_slots(date="2026-06-21", players=2, holes=18)
    │   → returns available slots incl. 09:00 — $45 (PricingPlanId=124)
    │
    AI: "I have 9:00 AM available. Shall I confirm?"        ← AC5 ❌ (no price quoted)
    │
    Caller: "yes"
    │
    book_tee_time(date=..., start_time="09:00", ..., tee_pricing_plan_id=124, price=45)
    │   → handle_book_tee_time calls get_slot_details to resolve UUID   ← pricing happens HERE,
    │                                                                      AFTER confirmation
    → Booking confirmed
```

**After fix:**

```
Caller: "I'd like to book 9am this Saturday for 2 players"
    │
    get_available_slots(date="2026-06-21", players=2, holes=18)
    │   → returns 09:00 (PricingPlanId=124, start=09:00, end=09:30)
    │
    AI picks 09:00 and calls get_slot_pricing(...)           ← new step
    │   → POST /api/TeeTimesV2/SlotDetails with customer_id  ← member pricing (AC2 ✅)
    │   → "$45.00 per player — total $90.00 for 2 players"   ← AC4 ✅ natural-language
    │   → [PricingPlanId=124, uuid="abc-123", start=09:00, end=09:30]
    │
    AI: "That'll be $45 per player — $90 total.              ← AC5 ✅
         Shall I go ahead and book that?"
    │
    Caller: "okay"  (ambiguous)
    │
    AI: "Just to confirm — shall I book 9:00 AM for $90?"   ← AC6 ✅ reconfirmation
    │
    Caller: "yes"
    │
    book_tee_time(uuid="abc-123", tee_pricing_plan_id=124, price=45, ...)
    → Booking confirmed
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `tools.py` — `TOOLS_SCHEMA` | Add `FunctionSchema("get_slot_pricing", ...)` with 7 properties | AC1, AC2 |
| 2 | `tools.py` | Add `handle_get_slot_pricing()` handler calling `client.get_slot_details()` with `customer_id`; `asyncio.wait_for(..., timeout=5.0)`; natural-language price string + booking metadata | AC2, AC3, AC4, AC7 |
| 3 | `tools.py` — `_TOOL_STAGES` | Add `"get_slot_pricing": "pricing"` | AC1 |
| 4 | `tools.py` — `_HANDLER_MAP` | Add `"get_slot_pricing": handle_get_slot_pricing` | AC1 |
| 5 | `tools.py` — `_TOOL_TIMEOUTS` | Add `"get_slot_pricing": 6.0` | AC3 |
| 6 | `tools.py` — `book_tee_time` description | Update to reference `get_slot_pricing` as prerequisite; change UUID source from `get_available_slots` to `get_slot_pricing` | AC5, AC6 |
| 7 | `bot.py` — `BASE_SYSTEM_PROMPT` | Replace booking flow steps 3–4 with 6-step flow: pick slot → `get_slot_pricing` → quote price → wait for YES → reconfirm if ambiguous → `book_tee_time` | AC5, AC6 |
| 8 | `bot.py` — `BASE_SYSTEM_PROMPT` | Add `PRICING FAILURE` paragraph: if `get_slot_pricing` errors, tell caller to contact pro shop directly; do NOT call `book_tee_time` | AC7 (descoped portion) |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Tool accepts slot identifier, date, time details, players, holes | ✅ After items 1, 4 |
| AC2 | Customer ID always sent to pricing request if available | ✅ After item 2 (`customer_id` param + passed to `get_slot_details`) |
| AC3 | Tool requests pricing from POS (`POST /api/TeeTimesV2/SlotDetails`) | ✅ After items 2, 5 |
| AC4 | Natural-language price per player + total price | ✅ After item 2 |
| AC5 | AI quotes price and asks for confirmation | ✅ After items 6, 7 |
| AC6 | Clear verbal YES required; ambiguous → reconfirmation | ✅ After items 6, 7 |
| AC7 | Pricing failure → contact pro shop (no transfer) | ✅ Partial after item 8 — "connect" mechanism descoped; verbal redirect implemented |
