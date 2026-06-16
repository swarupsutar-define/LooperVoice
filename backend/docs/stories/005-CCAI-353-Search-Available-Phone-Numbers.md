# Story 005 — CCAI-353: Search Available Phone Numbers by Area Code

**Jira Epic:** [CCAI-337 — EPIC 1: IVR Provisioning & Setup](https://clubcaddie.atlassian.net/browse/CCAI-337)
**Jira Story:** [CCAI-353 — Search Available Phone Numbers by Area Code](https://clubcaddie.atlassian.net/browse/CCAI-353)
**Type:** Story
**Priority:** P3 — Important
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/CCAI-353-phone-number-search`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

When a club admin starts the IVR setup wizard, they need to pick a local phone number from a list of Twilio-available numbers. This story covers the search step only — the admin enters a 3-digit area code and gets back a list of available local voice-enabled numbers to choose from. No number is purchased here; this is discovery and preview.

The full provisioning chain is: **Angular → POS (ASP.NET) → Python → Twilio API (search only)**

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Admin submits an area code and gets a list of available local phone numbers | ✅ Done |
| AC2 | Area code must be exactly 3 numeric digits; invalid input returns a clear validation error | ⚠️ Partial |
| AC3 | Each result includes the number in dial format (E.164) and display format (friendly) | ✅ Done |
| AC4 | If no numbers are available for that area code, empty list is returned — not an error | ✅ Done |
| AC5 | If Twilio is unavailable, a service-unavailable error with a user-friendly message is returned; Twilio error is logged | ⚠️ Partial |
| AC6 | The number is NOT purchased at this step — search and preview only | ✅ Done |
| AC7 | Count defaults to 6 and does not exceed 10 | ⚠️ Partial |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Angular Frontend | `D:\project\sgs-cts-angular` | `setting/looper-voice/looper-voice.component.ts` + `.html` |
| ASP.NET PosApi | `D:\project\golfler_asp_2` | `Models/LooperVOiceModel.cs` — `SearchNumbersViaProxy()` |
| Python LooperVoice | `D:\LooperVoice\server` | `routers/ivr_provision.py` + `services/provision_service.py` |

---

## Call Chain for searchNumbers

```
Angular searchNumbers()
    │
    POST /LooperVOiceIntegration/Settings { Action:"searchNumbers", AreaCode, Count:6, ClubId, ClubName }
    │
    ASP.NET SearchNumbersViaProxy()
    │   ├─ Write/update GF_LooperVOiceIntegration → status="search_initiated"
    │   └─ POST /api/loopervoice/settings { Action:"searchNumbers", AreaCode, Count, ClubId, ClubName, Env, BaseUrl }
    │
    Python provision_settings() [action == "searchnumbers"]
    │   ├─ Upsert IvrPhoneRegistry → status="search_initiated"
    │   └─ svc.search_available_numbers(area_code, count)
    │
    Twilio available_phone_numbers("US").local.list(area_code=..., voice_enabled=True, limit=count)
    │
    Returns [{PhoneNumber, FriendlyNumber}] up the chain
```

---

## What Is Done

### AC1 — Full search flow implemented end-to-end

**Angular — `looper-voice.component.ts` lines 105–134**

```typescript
searchNumbers() {
  this.searchingNumbers = true;
  this.availableNumbers = [];

  this.looperVoiceService.settings('searchNumbers', {
    AreaCode: this.areaCodeInput,
    Count: 6,
    ClubId: this.clubId,
    ClubName: this.getClubName(),
  }).subscribe(
    res => {
      this.searchingNumbers = false;
      const numbers = (res.Record && res.Record.Numbers) ? res.Record.Numbers : [];
      this.availableNumbers = numbers;
      if (numbers.length === 0) {
        this.noNumbersMessage = `No numbers available in area code ${this.areaCodeInput || '800'}.`;
      } else {
        this.selectedNumber = numbers[0].PhoneNumber;
        this.selectedNumberFriendly = numbers[0].FriendlyNumber;
      }
    },
    () => {
      this.searchingNumbers = false;
      this.noNumbersMessage = 'Could not fetch numbers. Check that the POS server is running.';
    }
  );
}
```

**Angular template — pick-number view**
- Text input `[(ngModel)]="areaCodeInput"` with `maxlength="3"` and `(keyup.enter)="searchNumbers()"`
- Search button calls `searchNumbers()`, disabled while `searchingNumbers === true`
- Spinner shown while searching
- Number list rendered as radio-button items: clicking sets `selectedNumber` (E.164) + `selectedNumberFriendly` (display)
- "NEXT: REVIEW BILLING" button appears when numbers are available

**ASP.NET — `SearchNumbersViaProxy()`** (`LooperVOiceModel.cs` ~line 341)
- Writes `search_initiated` to `GF_LooperVOiceIntegration` (INSERT or UPDATE)
- If existing row has no phone number, revives it as a clean `search_initiated` row (clears phone/SID/webhook so old data doesn't leak)
- Calls `CallPythonSettings({ Action:"searchNumbers", AreaCode, Count, ClubId, ClubName, Env, BaseUrl })`

**Python — `provision_settings()` action `searchnumbers`** (`ivr_provision.py` lines 139–192)
- Upserts `IvrPhoneRegistry` row with `status="search_initiated"`
- Calls `svc.search_available_numbers(area_code, req.Count)`
- Returns `_ok({ AreaCode, Numbers: [{PhoneNumber, FriendlyNumber}] })` on success
- Returns `_err(str(exc))` on `ProvisioningError`

**Python — `ProvisionService.search_available_numbers()`** (`provision_service.py` lines 48–93)
- Calls `self._client.available_phone_numbers("US").local.list(area_code=..., voice_enabled=True, exclude_all_address_required=True, limit=count)`
- Formats each result with `_format_number()` — converts E.164 `+14805550101` → display `(480) 555-0101`
- Catches `TwilioRestException` and `TwilioException`, logs internally, raises `ProvisioningError`
- Mock mode returns fake numbers without Twilio credentials (for local dev)

---

### AC3 — Both formats returned ✅

Python returns each number as:
```json
{ "PhoneNumber": "+14805550101", "FriendlyNumber": "(480) 555-0101" }
```

Angular stores and displays both: `selectedNumber` holds the E.164 (sent to activate), `selectedNumberFriendly` holds the display string.

---

### AC4 — Empty list on no results, not an error ✅

Twilio returns an empty list when no numbers exist for an area code. Python returns `_ok({ Numbers: [] })` with `Status: 1`. Angular checks `numbers.length === 0` and shows `noNumbersMessage` — a warning, not an error state. The `suggestedAreaCodes` array is also wired up (populated by `ProvisionService.suggest_area_codes()`) but the Angular `searchNumbers()` currently does not call `suggest_area_codes()` to populate it. The template renders suggestion chips when `suggestedAreaCodes.length > 0`, but the list is never filled today.

---

### AC6 — No purchase at search step ✅

`search_available_numbers()` calls `available_phone_numbers("US").local.list()` — a read-only Twilio API. The purchase call (`incoming_phone_numbers.create()`) is only in `provision_number()`, which is called exclusively by the `activate` action.

---

## What Is Missing

### Gap 1 — AC2: No Area Code Validation

**Files:**
- `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `searchNumbers()`
- `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` — `SearchNumbersViaProxy()`

**Current state:**
- The HTML input has `maxlength="3"` which prevents more than 3 characters, but `type="text"` allows letters, symbols, and spaces — typing "AB!" passes `maxlength` and goes straight to the API
- `searchNumbers()` in TypeScript has no guard before calling the service
- `SearchNumbersViaProxy()` in ASP.NET has no validation — passes the area code directly to Python
- Python's `search_available_numbers()` passes it straight to Twilio — Twilio may return an empty list or a vague error for non-numeric input
- No "3 numeric digits required" error message is ever shown to the user for invalid input

**Fix 1 — Angular pre-call validation:**

```typescript
searchNumbers() {
  const code = (this.areaCodeInput || '').trim();
  if (!/^\d{3}$/.test(code)) {
    this.noNumbersMessage = 'Please enter a valid 3-digit area code (digits only).';
    this.availableNumbers = [];
    return;
  }
  // ... existing call
}
```

**Fix 2 — Server-side guard in Python (defensive):**

In `ivr_provision.py` `searchnumbers` branch, add before the Twilio call:
```python
import re
if not re.fullmatch(r"\d{3}", area_code):
    return _err("AreaCode must be exactly 3 numeric digits.")
```

This guards against any direct API call that bypasses Angular.

---

### Gap 2 — AC7: No Server-Side Cap at 10 Results

**File:** `D:\LooperVoice\server\routers\ivr_provision.py` — `searchnumbers` action

**Current state:**
- Angular hardcodes `Count: 6` — the default is satisfied
- BUT `req.Count` is passed directly to `svc.search_available_numbers(area_code, req.Count)` with no ceiling check
- If any client sends `Count: 50`, Python calls `twilio.local.list(limit=50)` — AC7's "does not exceed 10" is violated

**Fix — cap the count in Python:**

```python
count = max(1, min(req.Count or 6, 10))  # clamp: 1 ≤ count ≤ 10
numbers = svc.search_available_numbers(area_code, count)
```

Add this one line before the `svc.search_available_numbers()` call.

---

### Gap 3 — AC5: Error Message Misleads User When Twilio Is Down

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `searchNumbers()` error handler

**Current state:**
```typescript
() => {
  this.searchingNumbers = false;
  this.noNumbersMessage = 'Could not fetch numbers. Check that the POS server is running.';
}
```

This error fires on any failure — including when Twilio is unavailable. The message "Check that the POS server is running" is misleading if POS is fine but Twilio is down.

Python already logs the Twilio error internally (AC5's logging requirement is met). The gap is only the user-facing message.

**Fix — use a more accurate generic message:**

```typescript
() => {
  this.searchingNumbers = false;
  this.noNumbersMessage = 'Could not retrieve available numbers. Please try again in a moment.';
}
```

Or, better — the Python response already has `Status: 0, Message: "Number search failed: ..."` for Twilio errors. The Angular subscription could read `res.Message` from a non-error HTTP 200 with `Status: 0`:

```typescript
res => {
  this.searchingNumbers = false;
  if (!res || res.Status !== 1 || !res.Record) {
    this.noNumbersMessage = res?.Message || 'Could not retrieve available numbers. Please try again.';
    return;
  }
  const numbers = res.Record.Numbers || [];
  // ...
}
```

---

### Gap 4 — Suggested Area Codes Not Wired to Search

**Files:**
- `D:\LooperVoice\server\services\provision_service.py` — `suggest_area_codes()` exists (line 216)
- `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `suggestedAreaCodes` array exists but is never populated
- Angular template renders suggestion chips when `suggestedAreaCodes.length > 0` — the UI is already built

**Current state:** `suggest_area_codes()` is implemented in Python but is never called. Python doesn't include suggestions in the `searchnumbers` response. Angular's `suggestedAreaCodes = []` is never populated.

**Fix — include suggestions in the Python response:**

In `ivr_provision.py`, after the Twilio search:
```python
suggestions = ProvisionService.suggest_area_codes(area_code) if not numbers else []
return _ok({
    "AreaCode": area_code,
    "Numbers": [...],
    "SuggestedAreaCodes": suggestions,
})
```

In Angular `searchNumbers()`:
```typescript
this.suggestedAreaCodes = (res.Record.SuggestedAreaCodes || []);
```

This is not in the AC list but is a complete feature that is half-built and half-wired — worthwhile to finish.

---

## Implementation Checklist

| File | Change | AC |
|---|---|---|
| `looper-voice.component.ts` — `searchNumbers()` | Add `^\d{3}$` guard before API call; show validation message if invalid | AC2 |
| `ivr_provision.py` — `searchnumbers` | Add `re.fullmatch(r"\d{3}", area_code)` guard; return `_err` if invalid | AC2 |
| `ivr_provision.py` — `searchnumbers` | Cap `count = max(1, min(req.Count or 6, 10))` before Twilio call | AC7 |
| `looper-voice.component.ts` — `searchNumbers()` error handler | Update error message to not blame POS when Twilio may be the issue | AC5 |
| `ivr_provision.py` — `searchnumbers` response | Include `SuggestedAreaCodes` in response when `Numbers` is empty | — |
| `looper-voice.component.ts` — `searchNumbers()` success | Populate `this.suggestedAreaCodes` from response | — |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Admin submits area code → list of available numbers returned | ✅ Already done |
| AC2 | Exactly 3 numeric digits; clear validation error otherwise | ✅ After Gap 1 fix |
| AC3 | Each result: E.164 dial format + display format | ✅ Already done |
| AC4 | Empty area code returns empty list, not an error | ✅ Already done |
| AC5 | Twilio failure → user-friendly message + internal logging | ✅ After Gap 3 fix (logging already done) |
| AC6 | Search only — no purchase happens | ✅ Already done |
| AC7 | Default 6, max 10 results | ✅ After Gap 2 server-side cap fix |
