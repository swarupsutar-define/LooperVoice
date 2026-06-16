# Story 003 — Use Same TeeSheet APIs as PHP Customer Portal

**Jira Epic:** [CCAI-309 — Looper Voice](https://clubcaddie.atlassian.net/browse/CCAI-309)
**Jira Task:** [CCAI-315 — Use the same TeeSheet API which are being used in PHP Customer Portal](https://clubcaddie.atlassian.net/browse/CCAI-315)
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/teesheet-customer-portal-api`)
**Date Documented:** 2026-06-13

---

## What This Ticket Is Saying

The PHP Customer Portal (the public-facing online booking site) talks to `GolferWebAPI` using a specific set of TeeSheet APIs. The LooperVoice IVR bot should use **the same endpoints, the same flow, and the same request shape** — not internal/admin variants.

This ensures:
- The bot sees the same availability the customer sees online
- Bookings made by the bot are tagged and processed identically to web bookings
- Concurrency protection (hold system) prevents double-booking under simultaneous calls

---

## Where the Code Lives

| Component | Location | Role |
|---|---|---|
| Bot tee API client | `D:\LooperVoice\server\golfler_client.py` | All HTTP calls to GolferWebAPI |
| Bot tool handlers | `D:\LooperVoice\server\tools.py` | LLM-facing functions that call golfler_client |
| GolferWebAPI controllers | `D:\project\golfler_asp_2\GolferWebAPI\Controllers\` | The actual API endpoints |
| TeeTimesV2 controller | `GolferWebAPI\Controllers\TeeTimesV2Controller.cs` | Primary customer-facing booking API |
| TeeTimesV3 controller | `GolferWebAPI\Controllers\TeeTimesV3Controller.cs` | Wrapper: calls V2 with `holegroup="all"` |

---

## The PHP Customer Portal Booking Flow

The PHP portal uses this sequence when a customer books online:

```
1. GET  /api/TeeTimesV2/Get
        ?courseId=&Date=&Players=&holes=&holegroup=all
        → Returns available slots (UUIDs may be null here)

2. GET  /api/TeeTimesV2/GetRateConfiguration
        ?courseId=
        → Returns minimum group size (min players per booking)

3. POST /api/TeeTimesV2/SlotDetails
        { Date, CourseId, CustomerID, StartTime, EndTime, ... }
        → Resolves real UUIDs + pricing for selected slot

4. POST /api/TeeTimesV2/CreateTeeTimeHold     ← CONCURRENCY LOCK
        → Returns TeeTimeHoldId (TTL-based slot reservation)

5. POST /api/TeeTimesV2/TeeBookingIntention
        { ..., TeeTimeHoldId }
        → Validates booking (payment, availability check)

6. POST /api/TeeTimesV2/TeeBookingOrder
        { ..., TeeTimeHoldId }
        → Confirms booking; releases hold internally

   If any step fails after step 4:
   POST /api/TeeTimesV2/CancelTeeTimeHold
        { TeeTimeHoldId }
        → Releases the hold so slot is available again
```

---

## Current LooperVoice Bot API Flow

**File:** `D:\LooperVoice\server\golfler_client.py`

The bot's current booking flow:

```
1. GET  /api/TeeTimesV2/Get
        ?courseId=&Date=&startTime=&endTime=&Players=&holes=
        (missing: holegroup, lowestPrice, highestPrice)

2. POST /api/TeeTimesV2/SlotDetails
        (if UUID was null from step 1)

   ← MISSING: GetRateConfiguration
   ← MISSING: CreateTeeTimeHold

3. POST /api/TeeTimesV2/TeeBookingIntention
        (missing TeeTimeHoldId)

4. POST /api/TeeTimesV2/TeeBookingOrder
        (missing TeeTimeHoldId)

   ← MISSING: CancelTeeTimeHold on failure
```

**Authentication:** Bot sends `ApiKey` header on all calls. `TeeTimesV2` and `CustomerTeeTimes` controllers have no authentication filter in their class definition — they rely on per-method authorization or none at all. The PHP portal also sends `ApiKey`. This part is aligned.

**BookingSource:** Bot sends `"Web"` in `_build_booking_body()`. PHP portal also sends `"Web"`. Aligned.

---

## What Is Done

| Item | Status | Notes |
|---|---|---|
| Bot calls `TeeTimesV2/Get` for availability | ✅ Done | Same endpoint as PHP portal |
| Bot calls `TeeTimesV2/SlotDetails` to resolve UUIDs | ✅ Done | Same endpoint |
| Bot calls `TeeTimesV2/TeeBookingIntention` before confirming | ✅ Done | Same endpoint |
| Bot calls `TeeTimesV2/TeeBookingOrder` to finalize | ✅ Done | Same endpoint |
| Bot calls `TeeTimesV2/SlotDetailsForEdit` for modify | ✅ Done | Same endpoint |
| Bot calls `TeeTimesV2/EditTeeBooking` for modify | ✅ Done | Same endpoint |
| Bot calls `CustomerTeeTimes/List` for "my bookings" | ✅ Done | Same endpoint |
| Bot calls `CustomerTeeTimes/CancelTeeBooking` for cancel | ✅ Done | Same endpoint |
| `BookingSource = "Web"` in all booking requests | ✅ Done | Matches PHP portal |
| `ApiKey` header on all requests | ✅ Done | Same auth as PHP portal |

---

## What Is Remaining

### R1 — Add `TeeTimeHold` Flow to Booking (Critical — Prevents Double-Booking)
**File:** `D:\LooperVoice\server\golfler_client.py`
**Priority: High — data integrity**

The PHP portal creates a time-limited hold before `TeeBookingIntention`. Without this, two callers reaching the booking step simultaneously can both receive a confirmation number for the same slot.

**New methods to add to `GolflerClient`:**

```python
async def create_tee_time_hold(self, date: str, start_time: str, end_time: str,
                                 players: int, hole_group: str = "all") -> str | None:
    """Reserve a slot for ~5 minutes to prevent race conditions.
    Returns TeeTimeHoldId string, or None on failure."""
    resp = await self._client.post(
        f"{self.web_api_base}/api/TeeTimesV2/CreateTeeTimeHold",
        headers=self._headers,
        json={
            "CourseId": self.course_id,
            "Date": date,
            "StartTime": start_time,
            "EndTime": end_time,
            "Players": players,
            "HoleGroup": hole_group,
        },
    )
    data = resp.json()
    if data.get("Status") == 1:
        return str(data.get("Record", {}).get("TeeTimeHoldId") or "")
    return None

async def cancel_tee_time_hold(self, hold_id: str) -> None:
    """Release a hold early — call on booking failure or user abandonment."""
    await self._client.post(
        f"{self.web_api_base}/api/TeeTimesV2/CancelTeeTimeHold",
        headers=self._headers,
        json={"TeeTimeHoldId": hold_id},
    )
```

**Update `create_booking()` to use the hold:**

```python
async def create_booking(self, ...) -> dict:
    # 1. Create hold
    hold_id = await self.create_tee_time_hold(tee_date, start_time, end_time, players, hole_group)

    try:
        # 2. Validate intention (pass hold_id)
        body = self._build_booking_body(..., tee_time_hold_id=hold_id)
        ok, err = await self._validate_booking_intention(body)
        if not ok:
            return {"success": False, "message": err}

        # 3. Confirm order (pass same hold_id)
        body["TeeTimeHoldId"] = hold_id
        resp = await self._client.post(
            f"{self.web_api_base}/api/TeeTimesV2/TeeBookingOrder",
            headers=self._headers, json=body
        )
        ...
    except Exception:
        # 4. Release hold on any failure
        if hold_id:
            await self.cancel_tee_time_hold(hold_id)
        raise
```

**Update `_build_booking_body()` to accept `tee_time_hold_id`:**

```python
def _build_booking_body(self, ..., tee_time_hold_id: str = "") -> dict:
    body = { ... }
    if tee_time_hold_id:
        body["TeeTimeHoldId"] = tee_time_hold_id
    return body
```

---

### R2 — Add `holegroup="all"` to Availability Search
**File:** `D:\LooperVoice\server\golfler_client.py` — `get_available_slots()`
**Priority: Medium**

The PHP portal uses `TeeTimesV3` which is a wrapper that always passes `holegroup="all"` to `TeeTimesV2/Get`. The bot currently omits `holegroup`.

Without `holegroup`, the API defaults to returning slots for one specific hole configuration only. With `"all"`, it returns front 9, back 9, and 18-hole slots together, giving the caller more options.

**Current (line ~90 in golfler_client.py):**
```python
params = {
    "courseId": self.course_id,
    "Date": date,
    "startTime": start_time,
    "endTime": end_time,
    "Players": players,
    "holes": holes,
    "emailId": email or "",
}
```

**Fix:**
```python
params = {
    "courseId": self.course_id,
    "Date": date,
    "startTime": start_time,
    "endTime": end_time,
    "Players": players,
    "holes": holes,
    "holegroup": "all",          # ← add this
    "emailId": email or "",
}
```

---

### R3 — Add `GetRateConfiguration` Check Before Showing Availability
**File:** `D:\LooperVoice\server\golfler_client.py` + `D:\LooperVoice\server\tools.py`
**Priority: Medium**

The PHP portal calls `GET /api/TeeTimesV2/GetRateConfiguration?courseId=` to get the **minimum number of players** required per booking before showing slots. If the caller says "just me" but the course requires 2-player minimum, the bot should say so upfront.

**New method in `GolflerClient`:**

```python
async def get_rate_configuration(self) -> dict:
    """Returns min_players, max_players for this course."""
    resp = await self._client.get(
        f"{self.web_api_base}/api/TeeTimesV2/GetRateConfiguration",
        params={"courseId": self.course_id},
        headers={"ApiKey": self.api_key},
    )
    data = resp.json()
    record = (data.get("Record") or data.get("record") or {})
    return {
        "min_players": record.get("MinGroupSize", 1),
        "max_players": record.get("MaxGroupSize", 4),
    }
```

**Update `handle_get_available_slots()` in tools.py** to call this first and validate `players` against `min_players` before fetching slots.

---

### R4 — Release TeeTimeHold on Call Abandonment
**File:** `D:\LooperVoice\server\routers\ivr_webhook.py`
**Priority: Medium**

If a caller hangs up after a hold was created but before the booking completes, the hold times out naturally (server-side TTL), but it temporarily blocks the slot for other callers.

The bot should explicitly call `CancelTeeTimeHold` when:
- The call ends (already handled by the `POST /ivr/status/{pos_course_id}` callback)
- The user says "never mind" or the booking flow is abandoned mid-way

The `cancel_tee_time_hold()` call should be integrated into the call-end cleanup path in the bot pipeline or the `handle_book_tee_time` error path.

---

### R5 — Add `lowestPrice` / `highestPrice` Filters to `TeeTimesV2/Get`
**File:** `D:\LooperVoice\server\golfler_client.py` — `get_available_slots()`
**Priority: Low**

The PHP portal passes `lowestPrice` and `highestPrice` to filter results by price range. The bot doesn't expose this today. This can be added as an optional filter parameter to the `get_available_slots` tool so the caller can say "show me slots under $80."

**Schema addition for `get_available_slots` tool:**
```python
{
    "name": "lowest_price",
    "description": "Minimum price filter (optional). Only show slots at or above this price.",
    "type": "number",
    "required": False,
},
{
    "name": "highest_price",
    "description": "Maximum price filter (optional). Only show slots at or below this price.",
    "type": "number",
    "required": False,
},
```

---

### R6 — Create Sub-Tasks in CCAI-315

| Suggested Sub-Task | File | Priority |
|---|---|---|
| Add `create_tee_time_hold()` + `cancel_tee_time_hold()` to `GolflerClient` | `golfler_client.py` | High |
| Wire `TeeTimeHoldId` into `create_booking()` (`TeeBookingIntention` + `TeeBookingOrder`) | `golfler_client.py` | High |
| Add `holegroup="all"` to `get_available_slots()` | `golfler_client.py` | Medium |
| Add `get_rate_configuration()` + validate player count in `handle_get_available_slots` | `golfler_client.py` + `tools.py` | Medium |
| Release hold on call abandonment / bot error | `ivr_webhook.py` | Medium |
| Add `lowestPrice` / `highestPrice` filter params | `golfler_client.py` + `tools.py` | Low |
| Integration test booking under concurrent calls (hold prevents double-book) | — | High |

---

## Architecture — Current vs Target

```
CURRENT BOOKING FLOW (missing hold):

  handle_book_tee_time()
    │
    ├─ get_slot_details()  →  POST TeeTimesV2/SlotDetails  (resolve UUID)
    │
    ├─ TeeBookingIntention →  POST TeeTimesV2/TeeBookingIntention
    │                                 (no TeeTimeHoldId)
    │
    └─ TeeBookingOrder    →   POST TeeTimesV2/TeeBookingOrder
                                      (no TeeTimeHoldId)
    ← Race condition: two calls can book same slot simultaneously


TARGET BOOKING FLOW (matches PHP portal):

  handle_book_tee_time()
    │
    ├─ get_slot_details()  →  POST TeeTimesV2/SlotDetails
    │
    ├─ create_tee_time_hold() → POST TeeTimesV2/CreateTeeTimeHold
    │                           ← returns TeeTimeHoldId
    │
    ├─ TeeBookingIntention → POST TeeTimesV2/TeeBookingIntention
    │                                { TeeTimeHoldId }
    │
    ├─ TeeBookingOrder    →   POST TeeTimesV2/TeeBookingOrder
    │                                 { TeeTimeHoldId }
    │                         ← hold released internally on success
    │
    └─ on any failure:
         cancel_tee_time_hold() → POST TeeTimesV2/CancelTeeTimeHold
                                         ← slot available again immediately
```

---

## Summary Checklist

| # | Item | Status |
|---|---|---|
| — | Bot uses `TeeTimesV2/Get` for availability | ✅ Done |
| — | Bot uses `TeeTimesV2/SlotDetails` to resolve UUIDs | ✅ Done |
| — | Bot uses `TeeTimesV2/TeeBookingIntention` + `TeeBookingOrder` for booking | ✅ Done |
| — | Bot uses `TeeTimesV2/SlotDetailsForEdit` + `EditTeeBooking` for modify | ✅ Done |
| — | Bot uses `CustomerTeeTimes/List` + `CancelTeeBooking` for cancel | ✅ Done |
| — | `BookingSource = "Web"`, `ApiKey` auth — aligned with PHP portal | ✅ Done |
| R1 | Add `CreateTeeTimeHold` → pass `TeeTimeHoldId` → `CancelTeeTimeHold` on failure | ⬜ Remaining — **most critical** |
| R2 | Add `holegroup="all"` to `TeeTimesV2/Get` params | ⬜ Remaining |
| R3 | Add `GetRateConfiguration` — validate min player count before availability | ⬜ Remaining |
| R4 | Release hold on call abandonment / mid-flow error | ⬜ Remaining |
| R5 | Add optional `lowestPrice` / `highestPrice` price filter params | ⬜ Remaining (low) |
| R6 | Create sub-tasks in CCAI-315 | ⬜ Remaining |
