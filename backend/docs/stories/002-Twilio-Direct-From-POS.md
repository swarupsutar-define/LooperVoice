# Story 002 — Twilio Phone Number Generated from POS/ASP, Sent to LooperVoice as Update

**Jira Epic:** [CCAI-309 — Looper Voice](https://clubcaddie.atlassian.net/browse/CCAI-309)
**Jira Task:** [CCAI-314 — Twilio Phone number should be directly generated from POS/ASP and sent to Looper Voice as an update](https://clubcaddie.atlassian.net/browse/CCAI-314)
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/pos-driven-twilio-registration`)
**Date Documented:** 2026-06-13
**Depends on:** Story 001 (`feature/stateless-pos-migration`) merged first

---

## What This Ticket Is Saying

The canonical call chain must be:

```
Angular → POS (ASP.NET) → Python LooperVoice → Twilio API
```

**Python owns all Twilio SDK calls.** POS/ASP is the orchestration layer that:
1. Receives the request from Angular
2. Instructs Python to execute the Twilio operation
3. Gets the result back from Python
4. Stores the result in its own SQL Server DB (`GF_LooperVOiceIntegration`)
5. **Sends the purchased number back to LooperVoice as an explicit "update"** (the part that is currently missing)

The ticket title breaks down as:
- **"directly generated from POS/ASP"** = POS/ASP is the initiator that drives the entire number lifecycle — not Angular calling Python directly, and not Python self-initiating
- **"sent to Looper Voice as an update"** = after POS confirms and stores the number, it sends a registration update to Python so both datastores stay in sync

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| ASP.NET PosApi | `D:\project\golfler_asp_2` | `ActivateViaProxy()` — add post-purchase `/register` call to Python |
| Python IVR Server | `D:\LooperVoice\server` | Split `activate` action into pure-Twilio purchase; harden `/register` endpoint |
| Angular Frontend | `D:\project\sgs-cts-angular` | No changes |

---

## Current State — What's Already Working

Reading the actual code in `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs`, the Angular→POS→Python→Twilio chain is **already wired**. The `Settings()` dispatcher comments confirm the intended design:

```csharp
// Angular → POS → Python → Twilio
case "searchnumbers":
    return SearchNumbersViaProxy(req);

// Angular → POS → Python → Twilio (purchase)
case "activate":
    return ActivateViaProxy(req);

// Angular → POS (GF_Settings + EnableCourseIds) → Python (enable_course_ids)
case "togglecourse":
    return ToggleCourseWithPythonSync(req);

// Angular → POS → Python (Twilio release) → POS DB update
case "deactivate":
    return DeactivateViaProxy(req);
```

### `SearchNumbersViaProxy()` — Working

1. Writes `status='search_initiated'` row to `GF_LooperVOiceIntegration` (SQL Server)
2. Calls Python `POST /api/loopervoice/settings {action:"searchNumbers", AreaCode, Count, ClubId, ...}`
3. Python calls Twilio `available_phone_numbers("US").local.list(area_code=...)`
4. Returns number list to POS → Angular

### `ActivateViaProxy()` — Partially Working

1. Calls Python `POST /api/loopervoice/settings {action:"activate", PhoneNumber, ClubId, PosCourseId, EnableCourseIds, Env, ClubName}`
2. Python calls Twilio `incoming_phone_numbers.create(phone_number=..., voice_url=webhook_url)`
3. **Python also writes to its own `IvrPhoneRegistry` (PostgreSQL) immediately during this call**
4. Python returns `{PhoneNumber, FriendlyNumber, TwilioSid, WebhookUrl}` to POS
5. POS writes these values into `GF_LooperVOiceIntegration` (SQL Server) ✅
6. POS updates `EnableCourseIds` JSON in SQL ✅
7. POS sets `GF_Settings.IVR_Enabled = true` for each enabled course ✅
8. **MISSING: POS does NOT send an explicit "update" back to Python after this** ❌

### `DeactivateViaProxy()` — Working with a Fragility

1. Calls Python `POST /api/loopervoice/settings {action:"deactivate", ClubId, Env}`
2. Python calls Twilio `incoming_phone_numbers(sid).delete()`
3. Python updates its `IvrPhoneRegistry` to `status='released'`
4. **POS updates SQL regardless of Python's result** (fire-and-forget — no response check)
5. POS disables all courses in `GF_Settings`

The fragility: if Python fails to release the Twilio number, POS still marks the row as `released` in SQL, creating a diverged state between Twilio (number still active), Python's registry (unknown), and POS SQL (marked released).

### `ToggleCourseWithPythonSync()` — Working

1. Updates `GF_Settings.IVR_Enabled` for the course
2. Reads and updates `EnableCourseIds` JSON in `GF_LooperVOiceIntegration`
3. Notifies Python to sync its `enable_course_ids` (fire-and-forget)

---

## What Is Missing — The "Sent to Looper Voice as an Update" Part

The core gap in the current implementation:

**After `ActivateViaProxy()` succeeds**, POS has purchased a Twilio number (via Python) and stored it in SQL Server. Python stored its own copy in `IvrPhoneRegistry` during the `activate` call. But:

1. **There is no explicit post-purchase registration update from POS to Python.** Python wrote to `IvrPhoneRegistry` as a side effect of the Twilio purchase. POS never explicitly tells Python "here is the final registered number with all course context."

2. **Python enriches course data by calling POS back** during the `activate` action (via `golfler_client.py` / `pos_client.get_club_courses()`). This creates a circular dependency: POS→Python→POS→Python. The course names and timezones POS already has in SQL Server should be sent directly TO Python in the registration update.

3. **`DeactivateViaProxy()` does not check Python's response.** If Twilio release fails, POS SQL is still marked as `released` and Python's registry is in an unknown state.

4. **The `EnabledCourses` in Python's `IvrPhoneRegistry`** stores objects `{course_id, course_name, timezone}`, but POS currently only sends a flat list of course IDs (`EnableCourseIds: [123, 456]`). Python must call back to POS to get `course_name` and `timezone` — this should be sent by POS upfront.

---

## Architecture — Target State

```
Angular (LooperVoiceComponent)
    │
    │  POST /LooperVOiceIntegration/Settings
    │  { Action, AreaCode/PhoneNumber, ClubId, PosCourseId,
    │    EnableCourseIds, EnvName, BaseUrl, ClubName }
    ▼
ASP.NET PosApi (LooperVOiceIntegrationController)
    │
    ├─ action: searchNumbers
    │       POS writes search_initiated to SQL
    │       → Python /api/loopervoice/settings {action:"searchNumbers"}
    │               → Twilio search API
    │       ← returns number list
    │
    ├─ action: activate
    │       → Python /api/loopervoice/settings {action:"activate", PhoneNumber, ...}
    │               → Twilio purchase API (creates number, sets webhook)
    │       ← Python returns {PhoneNumber, FriendlyNumber, TwilioSid, WebhookUrl}
    │       POS writes to GF_LooperVOiceIntegration (SQL Server) ✅ (already done)
    │       POS enriches EnableCourseIds with names+timezones from SQL Server  ← NEW
    │       → Python /api/loopervoice/register                                 ← NEW
    │           { phone_number, twilio_sid, club_id, course_id,
    │             club_name, env_name,
    │             enable_course_ids: [{course_id, course_name, timezone}, ...] }
    │       (Python updates IvrPhoneRegistry with enriched data)               ← NEW
    │
    ├─ action: deactivate
    │       → Python /api/loopervoice/settings {action:"deactivate", ...}
    │               → Twilio release API
    │       ← check Python response before updating SQL                        ← NEW
    │       POS updates GF_LooperVOiceIntegration (SQL Server)
    │       POS disables courses in GF_Settings
    │
    └─ action: toggleCourse  (no Twilio — unchanged)
            POS updates GF_Settings + EnableCourseIds in SQL
            → Python sync (fire-and-forget)
```

---

## What Is Done

| Item | Status |
|---|---|
| Angular→POS→Python→Twilio chain for all 4 actions | ✅ Done |
| POS writes purchased number result to `GF_LooperVOiceIntegration` after activate | ✅ Done |
| `GF_LooperVOiceIntegration` table with all required columns | ✅ Done (Story 001) |
| Python `POST /api/loopervoice/register` — upsert to `IvrPhoneRegistry` | ✅ Done |
| `/register` accepts `phone_number`, `twilio_sid`, `club_id`, `course_id`, `club_name`, `env_name`, `enable_course_ids` | ✅ Done |
| `/register` upserts: updates existing row if found, inserts new if not | ✅ Done |
| Python `activate` action enriches course IDs with names+timezones via `_fetch_enable_courses()` (calls POS back) | ✅ Done |

---

## What Is Remaining

### R1 — Add Explicit `/register` "Update" Call in `ActivateViaProxy()` After SQL Write
**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` — `ActivateViaProxy()`
**Priority: High — this is the core of the ticket**

`ActivateViaProxy()` already:
- Calls Python to purchase via Twilio ✅
- Writes the result (`PhoneNumber`, `TwilioSid`, `WebhookUrl`) to SQL Server ✅

What it **does not do**: after the SQL write, call Python's `/register` to send the confirmed registration as the explicit "update to Looper Voice."

Add this after the existing SQL writes at line ~480:

```csharp
if (pythonResp.Status == 1)
{
    // ... existing SQL writes (already in place) ...

    // NEW: send explicit registration update to Python as the "sent to Looper Voice" step
    var registerPayload = new
    {
        phone_number      = phone,
        twilio_sid        = sid,
        club_id           = req.ClubId,
        course_id         = req.PosCourseId,
        club_name         = req.ClubName,
        env_name          = req.EnvName,
        base_url          = req.BaseUrl,
        enable_course_ids = courseIds   // list<long> already computed above
    };
    // POST to /api/loopervoice/register — fire alongside; log failure but don't fail the response
    CallPythonEndpoint("POST", "/api/loopervoice/register", registerPayload);
}
```

> Note: Python's `activate` action already enriches `enable_course_ids` with names/timezones from POS during its own call (`_fetch_enable_courses()`). The `/register` call from POS here is the **confirmation/sync** step, not the primary write. Python receives flat IDs — see R2 for why this needs the `/register` schema update.

---

### R2 — Fix `/register` env_name Filter Bug
**File:** `D:\LooperVoice\server\routers\ivr_provision.py` — `register_existing_number()` line 378
**Priority: High — silent data bug**

The `/register` endpoint's existing-row lookup only filters by `club_id`:

```python
# CURRENT (line 378-383) — BUG: missing env_name
existing = (await db.execute(
    select(IvrPhoneRegistry)
    .where(IvrPhoneRegistry.info["club_id"].astext == str(req.club_id))
    .order_by(IvrPhoneRegistry.registered_at.desc())
    .limit(1)
)).scalars().first()
```

Every other endpoint in this file uses `_club_env_filter(club_id, env_name)` which includes `env_name` in the WHERE clause. Without it, if Club 100 has rows for both `"Local"` and `"CC17"`, `/register` will silently match and overwrite the **wrong environment's row**.

Fix:

```python
# FIXED — use same filter helper as all other endpoints
existing = (await db.execute(
    select(IvrPhoneRegistry)
    .where(*_club_env_filter(req.club_id, req.env_name))
    .order_by(IvrPhoneRegistry.registered_at.desc())
    .limit(1)
)).scalars().first()
```

---

### R3 — Fix `/register` Overwriting Enriched Course Objects with Flat IDs
**File:** `D:\LooperVoice\server\routers\ivr_provision.py` — `RegisterExistingRequest` / `register_existing_number()`
**Priority: Medium**

The `RegisterExistingRequest` schema declares:
```python
enable_course_ids: list[int] | None = None
```

But Python's `activate` action stores enriched objects in `IvrPhoneRegistry`:
```python
enable_course_ids: [{course_id: 123, course_name: "Pine Course", timezone: "America/Chicago"}, ...]
```

When POS calls `/register` with flat IDs, line 403-404 overwrites those enriched objects:
```python
if req.enable_course_ids is not None:
    info["enable_course_ids"] = req.enable_course_ids  # ← replaces [{...}] with [123, 456]
```

The `toggleCourse` and IVR call routing handlers already handle the legacy flat-int format (line 302-306 in `toggleCourse`), but the enriched format is preferred. Fix `/register` to preserve existing enriched entries when only flat IDs are provided:

```python
if req.enable_course_ids is not None:
    # Preserve enrichment if existing data is already enriched
    existing_courses = info.get("enable_course_ids", [])
    if existing_courses and isinstance(existing_courses[0], dict):
        # Keep enriched objects; just filter to the provided IDs
        id_set = set(req.enable_course_ids)
        info["enable_course_ids"] = [c for c in existing_courses if c["course_id"] in id_set]
    else:
        info["enable_course_ids"] = req.enable_course_ids
```

---

### R4 — Add Response Check to `DeactivateViaProxy()`
**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` — `DeactivateViaProxy()` line 582
**Priority: Medium**

Currently the deactivate result from Python is discarded:

```csharp
// Ask Python to release the Twilio number (Python owns Twilio)
CallPythonSettings(new { Action = "deactivate", ClubId = req.ClubId, Env = req.EnvName });

// Update POS DB regardless of Python result  ← the comment admits it's fragile
```

If Python's Twilio release fails, POS still marks the row as `released` in SQL and soft-deletes it (`IsDeleted=1`). The Twilio number stays active but POS thinks it's gone.

Fix:

```csharp
var deactivateResp = CallPythonSettings(
    new { Action = "deactivate", ClubId = req.ClubId, Env = req.EnvName });

if (deactivateResp.Status != 1)
    return deactivateResp;   // Return Python's error — do not touch SQL

// Python confirmed release — now update SQL
```

---

### R5 — Create Sub-Tasks in CCAI-314
**Priority: Do this before development starts**

| Suggested Sub-Task | File | Codebase |
|---|---|---|
| Add `/register` call in `ActivateViaProxy()` after SQL write | `LooperVOiceModel.cs` | ASP.NET |
| Fix `/register` env_name filter bug | `ivr_provision.py` line 378 | Python |
| Fix `/register` enriched course overwrite | `ivr_provision.py` line 403 | Python |
| Add response check to `DeactivateViaProxy()` | `LooperVOiceModel.cs` line 582 | ASP.NET |
| Integration test all 4 actions end-to-end | — | QA |

---

### R6 — Integration Test Plan

| Scenario | Expected Result |
|---|---|
| Activate — new number, 2 courses | Python purchases; POS writes SQL; POS calls `/register`; Python `IvrPhoneRegistry` confirmed with correct env |
| Activate — Club has rows for both `Local` and `CC17` | `/register` updates only the matching env row (R2 fix verified) |
| Activate — then call `/register` again for same club+env | Upsert updates existing row, does not insert duplicate |
| Toggle course off | `GF_Settings.IVR_Enabled` false; `EnableCourseIds` updated in SQL; Python `enable_course_ids` synced |
| Deactivate — Python succeeds | SQL marked `released`; all courses disabled |
| Deactivate — Python Twilio release fails | POS returns error; SQL is NOT marked `released`; state stays consistent |
| `/register` with flat IDs when enriched data already in IvrPhoneRegistry | Enriched objects preserved; not overwritten with flat IDs (R3 fix verified) |

---

## Summary Checklist

| # | Item | Status |
|---|---|---|
| — | Angular→POS→Python→Twilio chain for all 4 actions | ✅ Done |
| — | POS writes purchased number to `GF_LooperVOiceIntegration` after activate | ✅ Done |
| — | Python `POST /api/loopervoice/register` implemented (upsert, returns result) | ✅ Done |
| — | Python `activate` enriches course IDs with names+timezones from POS | ✅ Done |
| R1 | Add explicit `/register` call in `ActivateViaProxy()` after SQL write | ⬜ Remaining — **core of ticket** |
| R2 | Fix `/register` missing env_name in WHERE filter (silent data bug) | ⬜ Remaining |
| R3 | Fix `/register` overwriting enriched course objects with flat IDs | ⬜ Remaining |
| R4 | Add Python response check to `DeactivateViaProxy()` before SQL update | ⬜ Remaining |
| R5 | Create sub-tasks in CCAI-314 | ⬜ Remaining |
| R6 | End-to-end integration test (7 scenarios) | ⬜ Remaining |
