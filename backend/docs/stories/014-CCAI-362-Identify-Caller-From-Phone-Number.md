# Story 014 — CCAI-362: Tool — Identify Caller from Phone Number

**Jira Epic:** [CCAI-339 — EPIC 3: Call Handling](https://clubcaddie.atlassian.net/browse/CCAI-339)
**Jira Story:** [CCAI-362 — Tool: Identify Caller from Phone Number](https://clubcaddie.atlassian.net/browse/CCAI-362)
**Type:** Story
**Priority:** Not specified
**Status:** To Do — No sub-tasks yet
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## What This Story Is About

At the very start of every call — before the AI speaks a single word — the system silently looks up the caller's phone number in the POS customer database. If the caller is recognised, they are greeted by name. If not, they get a generic welcome. The lookup must never block the call: it must time out after 2 seconds on failure and always fall through to a guest greeting.

This story is **Python-only**. Angular and ASP.NET are not involved. The lookup lives in `bot.py` (`on_client_connected` handler) backed by `golfler_client.py` (`search_customer()`).

**Primary files:**
- `D:\LooperVoice\server\bot.py` — lines 385–421 (`on_client_connected`)
- `D:\LooperVoice\server\golfler_client.py` — lines 42–76 (`search_customer`)

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | At call start, caller's phone number is used to search for a matching customer in the POS | ✅ Done |
| AC2 | Unavailable, withheld, private, or invalid-format number → skip lookup entirely; no search sent to POS | ❌ Missing |
| AC3 | Single customer match → name, customer ID, and golfer ID stored in call session | ✅ Done |
| AC4 | Multiple matches → use only exact phone match; if no exact match, treat caller as guest | ❌ Missing |
| AC5 | Matched caller greeted by first name: "Welcome back, [Name]" | ⚠️ Partial |
| AC6 | Unmatched or skipped lookup → generic greeting: "Welcome to [Course Name]" | ⚠️ Partial |
| AC7 | POS lookup fails or exceeds 2 seconds → call continues with guest greeting; never blocks | ⚠️ Partial |

---

## Repositories Involved

| Codebase | Location | Key Lines |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server\bot.py` | Lines 385–421 — `on_client_connected` lookup + seed message |
| Python LooperVoice | `D:\LooperVoice\server\golfler_client.py` | Lines 42–76 — `search_customer()` |

---

## What Is Done

### AC1 — Lookup at call start ✅

**File:** `bot.py` lines 385–421

`search_customer(caller_number)` is called inside `on_client_connected`, which fires the moment Twilio's WebSocket connects. The call happens before `context.add_message()` and before `task.queue_frames([LLMRunFrame()])`, so the lookup completes before the AI speaks its first word:

```python
@transport.event_handler("on_client_connected")
async def on_client_connected(transport, _ws_client):
    ...
    seed_message = "Please greet the caller warmly and ask how you can help."
    try:
        customers = await client.search_customer(caller_number) if caller_number else []
        ...
    except Exception as e:
        logger.warning(f"Auto-lookup failed: {e}")

    context.add_message({"role": "user", "content": seed_message})
    await task.queue_frames([LLMRunFrame()])    # ← AI speaks after lookup completes
```

---

### AC3 — Single match: name, customer ID, golfer ID in session ✅

**File:** `bot.py` lines 398–409, `golfler_client.py` lines 63–76

`search_customer()` returns a list of dicts. Each entry maps the raw POS response to:

```python
{
    "customer_id":   r.get("CustomerId"),
    "golfer_id":     r.get("GolferId") or 0,
    "first_name":    (r.get("FirstName") or m.get("FirstName", "")).strip(),
    "last_name":     (r.get("LastName") or m.get("LastName", "")).strip(),
    "email":         r.get("Email") or m.get("Email", ""),
    "phone":         r.get("MobileNo", ""),        # ← stored phone number in POS
    "membership_id": m.get("MemberShipId", ""),
}
```

When a match is found, `bot.py` extracts and injects into the LLM seed message:

```python
c = customers[0]
first_name  = c.get("first_name", "").strip()
customer_id = c.get("customer_id")
golfer_id   = c.get("golfer_id", 0)
email       = c.get("email", "")

seed_message = (
    f"The caller is identified as {first_name} "
    f"(customer_id={customer_id}, golfer_id={golfer_id}, email={email}). "
    f"Say exactly: 'Welcome to {course_name}, {first_name}! How can I help you today?'"
)
```

`customer_id`, `golfer_id`, and `first_name` are passed to GPT-4o in the seed context. The LLM carries them through the conversation and uses `customer_id`/`golfer_id` when calling booking tools (e.g., `get_my_bookings`, `book_tee_time`).

---

## What Is Missing

### Gap 1 — AC2: No Validation of Caller Number Before Searching

**File:** `bot.py` line 389

```python
customers = await client.search_customer(caller_number) if caller_number else []
```

The only guard is `if caller_number` — this skips the lookup only when `caller_number` is an empty string or `None`. It does NOT handle:

| Scenario | Current Behaviour | AC2 Requires |
|---|---|---|
| `caller_number = ""` or `None` | ✅ Skips lookup | ✅ Skip |
| `caller_number = "anonymous"` | ❌ Sends "anonymous" to POS | Skip |
| `caller_number = "blocked"` | ❌ Sends "blocked" to POS | Skip |
| `caller_number = "+266696687"` (Twilio withheld) | ❌ Sends invalid to POS | Skip |
| `caller_number = "abc1234"` (malformed) | ❌ Sends to POS | Skip |
| `caller_number = "+14085551234"` (valid E.164) | ✅ Searches correctly | ✅ Search |

Twilio sends `"anonymous"` or similar strings for blocked/withheld numbers. The current code passes these through to `GET /api/Customer/Search?searchText=anonymous`, which wastes a POS API call and may return unexpected results.

**Fix — validate with `phonenumbers` before searching:**

```python
import phonenumbers

def _is_valid_caller_number(number: str | None) -> bool:
    """Return True only for dialable E.164 or national numbers from Twilio."""
    if not number:
        return False
    # Reject known anonymous/withheld patterns Twilio sends
    if number.lower() in {"anonymous", "blocked", "unavailable", "unknown", "restricted"}:
        return False
    # Reject Twilio's withheld number placeholder
    if number.strip("+") in {"266696687", "2666"}:
        return False
    # Validate as a real phone number
    try:
        parsed = phonenumbers.parse(number, "US")    # US default for unqualified national numbers
        return phonenumbers.is_valid_number(parsed)
    except phonenumbers.NumberParseException:
        return False
```

Replace the existing guard:
```python
# Before (only checks truthiness)
customers = await client.search_customer(caller_number) if caller_number else []

# After (validates format and known anonymous patterns)
customers = []
if _is_valid_caller_number(caller_number):
    customers = await asyncio.wait_for(
        client.search_customer(caller_number),
        timeout=2.0,   # AC7 — see Gap 3
    )
```

---

### Gap 2 — AC4: Multiple Matches — No Exact Phone Number Filtering

**File:** `bot.py` line 399, `golfler_client.py` line 51

`search_customer()` requests up to 5 results (`pageSize=5`) sorted alphabetically by `FirstName`. When the POS search returns multiple customers (e.g., two members with similar or shared numbers), the current code always takes the first alphabetical result:

```python
if customers:
    c = customers[0]    # ← always first alphabetically, no exact-match check
```

The Jira requires: if there are multiple matches, check which one has a `phone` field that exactly matches `caller_number`. Use that customer. If no exact match exists, treat as a guest.

Critically, `search_customer()` already returns the `phone` field from `MobileNo` (line 73 of `golfler_client.py`). So the data needed for exact matching is already in the response.

The phone matching must be format-tolerant: the POS typically stores numbers as national format (`"4085551234"`) while Twilio sends E.164 (`"+14085551234"`). Both refer to the same number.

**Fix — exact-match filter helper and updated selection logic:**

```python
def _last_n_digits(phone: str, n: int = 10) -> str:
    """Extract last N digits from any phone format — normalises E.164 vs national."""
    digits = "".join(c for c in phone if c.isdigit())
    return digits[-n:] if len(digits) >= n else digits

def _exact_phone_match(customer: dict, caller_number: str) -> bool:
    stored = customer.get("phone", "")
    return bool(stored) and _last_n_digits(stored) == _last_n_digits(caller_number)
```

Updated selection logic (replaces the `if customers: c = customers[0]` block):

```python
matched_customer = None

if len(customers) == 1:
    # AC3 — single match: use it directly
    matched_customer = customers[0]
elif len(customers) > 1:
    # AC4 — multiple matches: require exact phone number match
    exact_matches = [c for c in customers if _exact_phone_match(c, caller_number)]
    if len(exact_matches) == 1:
        matched_customer = exact_matches[0]
    else:
        # Zero or ambiguous exact matches → treat as guest
        logger.info(
            f"Multiple customers found for {caller_number} but "
            f"{'no' if not exact_matches else 'ambiguous'} exact phone match — treating as guest"
        )

if matched_customer:
    first_name  = matched_customer.get("first_name", "").strip()
    customer_id = matched_customer.get("customer_id")
    golfer_id   = matched_customer.get("golfer_id", 0)
    email       = matched_customer.get("email", "")
    seed_message = ...   # AC5 greeting (see Gap 3)
else:
    seed_message = ...   # AC6 greeting (see Gap 4)
```

---

### Gap 3 — AC5, AC6: Greeting Phrasing Differs from Specification

**File:** `bot.py` lines 405–416

**AC5 — Known caller greeting (current):**
```python
f"Say exactly: 'Welcome to {course_name}, {first_name}! How can I help you today?'"
```

**AC5 — Jira requires:**
```
'Welcome back, [Name]'
```

The current version addresses the caller by first name ✅, but does not say "Welcome back" — the phrase that signals recognition. "Welcome to {course_name}" is the generic arrival phrasing; "Welcome back" is the returning-customer phrasing. They convey different things. A frequent golfer greeted with "Welcome to Pebble Beach" sounds like they've never been there before.

**AC6 — Unknown caller greeting (current):**
```python
f"Say exactly: 'Thank you for calling {course_name}. I'm your golf assistant. Could I get your name or email to pull up your account?'"
```

**AC6 — Jira requires:**
```
'Welcome to [Course Name]'
```

The current version includes the course name ✅, but says "Thank you for calling" instead of "Welcome to" and appends a prompt for name/email. The Jira's shorter version is crisper; the name/email follow-up is reasonable behaviour but not part of the specified greeting phrase.

**Fix — update both seed message strings:**

```python
if matched_customer:
    # AC5 — returning caller, greeted by first name with "Welcome back"
    seed_message = (
        f"The caller is identified as {first_name} "
        f"(customer_id={customer_id}, golfer_id={golfer_id}, email={email}). "
        f"Say exactly: 'Welcome back, {first_name}! How can I help you today?'"
    )
else:
    # AC6 — guest caller, generic greeting with course name
    seed_message = (
        f"The caller's phone number was not found in the system. "
        f"Say exactly: 'Welcome to {course_name}. "
        f"I'm your golf assistant — could I get your name or email to pull up your account?'"
    )
```

Note: the full sentence continues after "Welcome to {course_name}" so the AI's first response is still useful and asks for identification — this is intentionally kept in the seed instruction even though the Jira spec only shows the greeting fragment.

---

### Gap 4 — AC7: Lookup Timeout Is 8 Seconds, Not 2 Seconds

**File:** `golfler_client.py` line 56, `bot.py` line 389

The Jira requires the lookup to give up after **2 seconds**. The current implementation has two timeout layers, both too long:

1. `httpx.AsyncClient(timeout=10.0)` set in `GolflerClient.__init__` — 10-second socket timeout
2. `search_customer()` passes `timeout=8.0` to the individual `.get()` call — 8-second timeout per request

If the GolferWebAPI is slow or unreachable, the bot will wait up to 8 seconds before the caller hears anything. For a phone call, 8 seconds of silence at the start is unacceptable.

The failure path is handled correctly — the `except Exception` catches the timeout and the call continues with the generic seed message ✅. The problem is only the duration.

**Fix — apply a 2-second asyncio-level timeout at the bot layer:**

This is the correct layer to enforce the AC7 timeout. Changing `search_customer()`'s own timeout to 2s would be too aggressive (it's also used by other callers in `tools.py`). The asyncio timeout wraps the entire awaitable:

```python
# Replace:
customers = await client.search_customer(caller_number) if caller_number else []

# With (combined with AC2 validation from Gap 1):
customers = []
if _is_valid_caller_number(caller_number):
    try:
        customers = await asyncio.wait_for(
            client.search_customer(caller_number),
            timeout=2.0,       # AC7 — 2-second hard limit; never blocks the call
        )
    except asyncio.TimeoutError:
        logger.warning(f"Customer lookup timed out after 2s for {caller_number}")
        # customers remains [] → falls through to guest greeting
```

The existing outer `except Exception` then also catches `asyncio.TimeoutError` if the `wait_for` is inside the try block — or the inner `except asyncio.TimeoutError` catches it before the outer handler. Both produce the same result: `customers = []` and a guest greeting.

---

## Current Lookup Flow (Annotated)

```
on_client_connected
    │
    caller_number = "+14085551234"  (from Twilio 'From' field)
    │
    if caller_number:               ← AC2 ❌ only checks truthiness; "anonymous" passes
        │
        search_customer(caller_number)
        │   GET /api/Customer/Search?searchText=+14085551234&pageSize=5
        │   timeout=8.0 seconds      ← AC7 ⚠️ should be 2s
        │
        if not customers:
            search_customer(national_number)   ← E.164 fallback strip
        │
        if customers:
            c = customers[0]         ← AC4 ❌ no exact-match filter for multiple results
            → seed: "Welcome to {course_name}, {first_name}!"  ← AC5 ⚠️ "Welcome back" missing
        else:
            → seed: "Thank you for calling {course_name}..."   ← AC6 ⚠️ phrasing differs
    │
    context.add_message(seed_message)
    task.queue_frames([LLMRunFrame()])    ← AI speaks
```

---

## Fixed Lookup Flow

```
on_client_connected
    │
    caller_number = "+14085551234"
    │
    _is_valid_caller_number(caller_number)
    │   ├─ empty / None          → False → skip lookup entirely  ← AC2 ✅
    │   ├─ "anonymous"           → False → skip                  ← AC2 ✅
    │   ├─ "+266696687"          → False → skip                  ← AC2 ✅
    │   ├─ "xyz123"              → False (NumberParseException)  ← AC2 ✅
    │   └─ valid E.164/national  → True → proceed
    │
    asyncio.wait_for(search_customer(...), timeout=2.0)          ← AC7 ✅
    │   TimeoutError → customers = []  → guest greeting
    │
    customers = [c1, c2, ...]    (may have 0–5 entries)
    │
    if len == 0:     matched = None                              ← guest
    if len == 1:     matched = customers[0]                      ← AC3 ✅
    if len > 1:
        exact = [c for c if last_10_digits match]
        if len(exact) == 1: matched = exact[0]                  ← AC4 ✅
        else:               matched = None (ambiguous → guest)  ← AC4 ✅
    │
    if matched:
        → seed: "Welcome back, {first_name}! ..."               ← AC5 ✅
    else:
        → seed: "Welcome to {course_name}. ..."                 ← AC6 ✅
    │
    context.add_message(seed_message)
    task.queue_frames([LLMRunFrame()])
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `bot.py` | Add `_is_valid_caller_number()` helper using `phonenumbers.is_valid_number()` + anonymous pattern check | AC2 |
| 2 | `bot.py` | Add `_last_n_digits()` and `_exact_phone_match()` helpers for format-tolerant phone comparison | AC4 |
| 3 | `bot.py` — `on_client_connected` | Wrap `search_customer()` in `asyncio.wait_for(..., timeout=2.0)` with `TimeoutError` catch | AC7 |
| 4 | `bot.py` — `on_client_connected` | Replace `if caller_number else []` with `if _is_valid_caller_number(caller_number)` guard | AC2 |
| 5 | `bot.py` — `on_client_connected` | Replace `c = customers[0]` with single/multi/exact-match selection logic | AC4 |
| 6 | `bot.py` — `on_client_connected` | Change known-caller seed to `"Welcome back, {first_name}!"` | AC5 |
| 7 | `bot.py` — `on_client_connected` | Change guest seed to `"Welcome to {course_name}."` | AC6 |

All changes are in `bot.py` only. `golfler_client.py` does not need to change — the 8s timeout there is acceptable for other uses (like mid-call tool invocations); the 2s constraint is specifically for the non-blocking call-start lookup.

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Phone number searched at call start before AI speaks | ✅ Already done |
| AC2 | Anonymous / withheld / invalid format → lookup skipped; no POS search sent | ✅ After items 1, 4 |
| AC3 | Single match → name, customer_id, golfer_id in session context | ✅ Already done |
| AC4 | Multiple matches → exact phone match only; otherwise guest | ✅ After items 2, 5 |
| AC5 | Matched caller greeted: "Welcome back, [Name]" | ✅ After item 6 |
| AC6 | Guest caller greeted: "Welcome to [Course Name]" | ✅ After item 7 |
| AC7 | Failure or >2s timeout → guest greeting; call never blocked | ✅ After item 3 |
