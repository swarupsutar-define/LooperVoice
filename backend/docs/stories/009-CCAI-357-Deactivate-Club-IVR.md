# Story 009 — CCAI-357: Deactivate Entire Club IVR

**Jira Epic:** [CCAI-338 — EPIC 2: Active IVR Management](https://clubcaddie.atlassian.net/browse/CCAI-338)
**Jira Story:** [CCAI-357 — Deactivate Entire Club IVR](https://clubcaddie.atlassian.net/browse/CCAI-357)
**Type:** Story
**Priority:** P2 — Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/CCAI-357-ivr-deactivate`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

Admin fully shuts down LooperVoice for the club. The Twilio number must be released back to Twilio **first** — if that fails, nothing in the POS database should change. Only after a confirmed Twilio release should the POS soft-delete all IVR config and disable all courses. The Voice Agent registry is updated as a best-effort notification.

**Call chain:** Angular → ASP.NET POS → Python (Twilio release) → POS DB soft-delete

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Admin confirms via dialog; dialog displays current phone number and explains all consequences | ⚠️ Partial |
| AC2 | Dialog states: "Your number will be permanently released. If you reactivate LooperVoice in the future, you will receive a different number." | ❌ Missing |
| AC3 | POS releases Twilio number first; if release fails, operation aborts and no DB changes are made | ❌ Critical bug |
| AC4 | On successful Twilio release, all IVR config is soft-deleted and all courses marked IVR-disabled | ✅ Done |
| AC5 | POS notifies Voice Agent registry to deactivate the phone number mapping | ✅ Done |
| AC6 | If Voice Agent registry notification fails, a warning is logged and deactivation continues; background cleanup handles orphaned entries | ⚠️ Partial |
| AC7 | Calls in progress at the time of deactivation complete normally | ✅ Done |
| AC8 | Angular transitions back to the "Not Set Up" screen after success | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Angular Frontend | `D:\project\sgs-cts-angular` | `setting/looper-voice/looper-voice.component.ts` + `.html` |
| ASP.NET PosApi | `D:\project\golfler_asp_2` | `Models/LooperVOiceModel.cs` — `DeactivateViaProxy()` |
| Python LooperVoice | `D:\LooperVoice\server` | `routers/ivr_provision.py` — `deactivate` action |

---

## What Is Done

### AC4 — Soft-delete and course disable (DB writes are correct) ✅

**ASP.NET `DeactivateViaProxy()`** (`LooperVOiceModel.cs` lines 574–608):

```csharp
// Soft-delete: marks IsDeleted=1, Status='released', ReleasedAt=now
UPDATE GF_LooperVOiceIntegration
SET Status='released', ReleasedAt=GETUTCDATE(), IsDeleted=1, UpdatedAt=GETUTCDATE()
WHERE ClubId=@cid AND EnvName=@envName AND IsDeleted=0

// All courses disabled
UPDATE GF_Settings
SET Value='false', ModifyDate=GETUTCDATE(), ModifyBy='IVR_Deactivate'
WHERE Name='IVR_Enabled' AND CourseID IN (SELECT ID FROM GF_CourseInfo WHERE ClubHouseID=@cid)
```

**Python `deactivate` action** (`ivr_provision.py` lines 323–350):
```python
row.info = {**(row.info or {}), "status": "released", "released_at": now, "updated_at": now}
await db.commit()
```

The DB write logic itself is correct — soft-delete pattern with `IsDeleted=1`, all courses set to `false`. The problem (AC3) is in the ordering and error handling around these writes, not in the writes themselves.

---

### AC5 — Voice Agent registry notified ✅

ASP.NET calls `CallPythonSettings({ Action:"deactivate", ClubId, Env })`. Python finds the `number_registered` row and updates `IvrPhoneRegistry.info.status = "released"`. The registry is always updated as part of the deactivate action.

---

### AC7 — In-progress calls complete normally ✅

Twilio does not terminate active call sessions when a number is released. The Python bot's active call sessions hold their own state and do not re-query `enable_course_ids` mid-call. Callers who are already connected continue until their call ends naturally.

---

### AC8 — Angular returns to "Not Set Up" ✅

**`confirmDeactivation()` success handler** (`looper-voice.component.ts` lines 283–288):
```typescript
Swal('Deactivated', msg, 'success').then(() => this.loadStatus());
```

After the Swal success dialog closes, `loadStatus()` calls the status endpoint. Since `GF_LooperVOiceIntegration` is now soft-deleted (`IsDeleted=1`), `GetIvrStatus()` returns `Configured: false` and Angular renders `view = 'not-configured'` — the "Not Set Up" screen.

---

## What Is Missing

### Gap 1 — AC3: Critical Ordering and Error-Swallowing Bug

**This is the most severe gap.** AC3 requires: if Twilio release fails, abort everything and make no DB changes. The current code has two independent failures that both violate this:

---

**Failure 1 — Python swallows the Twilio release error**

**File:** `D:\LooperVoice\server\routers\ivr_provision.py` lines 337–347

```python
if row and row.twilio_sid:
    svc = await _provision_service_from_db(db)
    try:
        svc.release_number(row.twilio_sid)
    except ProvisioningError as exc:
        logger.error(f"Twilio release failed for club {club_id}: {exc}")
        # ← error is caught, logged, and SWALLOWED
        # execution continues to the DB commit below

if row:
    row.info = {..., "status": "released", ...}
    await db.commit()                          # ← always runs even if Twilio failed

return _ok({"Message": f"IVR deactivated for club {club_id}."})  # ← always success
```

Twilio release failure is logged but Python still marks the registry as `released` and returns `_ok()`. The number was never released from Twilio and will keep billing, but the system believes it was.

**Fix — propagate the failure:**
```python
if row and row.twilio_sid:
    svc = await _provision_service_from_db(db)
    try:
        svc.release_number(row.twilio_sid)
    except ProvisioningError as exc:
        logger.error(f"Twilio release failed for club {club_id}: {exc}")
        return _err(f"Twilio number release failed: {exc}. No configuration was changed.")
        # ← abort: return error, skip DB commit entirely

if row:
    row.info = {..., "status": "released", ...}
    await db.commit()

return _ok({"Message": f"IVR deactivated for club {club_id}."})
```

---

**Failure 2 — ASP.NET ignores Python's response**

**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` lines 581–604

```csharp
// Ask Python to release the Twilio number (Python owns Twilio)
CallPythonSettings(new { Action = "deactivate", ClubId = req.ClubId, Env = req.EnvName });
//           ↑ result is discarded — not assigned, not checked

// Update POS DB regardless of Python result    ← explicit comment says "regardless"
using (var conn = OpenConnection())
{
    UPDATE GF_LooperVOiceIntegration SET Status='released', IsDeleted=1 ...
    UPDATE GF_Settings SET Value='false' ...
}
return new Response { Status = 1, ... };
```

Even if Python returns `Status: 0` (Twilio release failed), ASP.NET soft-deletes the POS config anyway.

**Fix — check Python's response before any DB write:**
```csharp
// Ask Python to release the Twilio number (Python owns Twilio)
var pythonResp = CallPythonSettings(new { Action = "deactivate", ClubId = req.ClubId, Env = req.EnvName });

if (pythonResp.Status != 1)
{
    // Twilio release failed — abort; no DB changes
    return new Response
    {
        Status = 0,
        Message = pythonResp.Message ?? "Twilio number release failed. No configuration was changed.",
        Record = null
    };
}

// Only reach here if Twilio release succeeded
using (var conn = OpenConnection())
{
    UPDATE GF_LooperVOiceIntegration SET Status='released', ReleasedAt=GETUTCDATE(), IsDeleted=1 ...
    UPDATE GF_Settings SET Value='false' ...
}
return new Response { Status = 1, Message = $"IVR deactivated for club {req.ClubId}.", Record = null };
```

After both fixes, the operation order becomes:
1. Python → Twilio release — if fails: return error, no DB touched
2. Python → mark IvrPhoneRegistry as released — only reached on success
3. ASP.NET → soft-delete POS config — only reached on Python success

---

### Gap 2 — AC1: Dialog Missing Phone Number

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `confirmDeactivation()` lines 268–279

**Current dialog text:**
```typescript
text: `This will release the shared number and disable all ${enabledCount} course(s). Callers can no longer reach any course via IVR.`
```

The phone number (`statusData.FriendlyNumber`) is not shown. AC1 requires the dialog to display the current phone number.

**Fix:**
```typescript
text: `${this.statusData.FriendlyNumber} will be released and all ${enabledCount} course(s) will be disabled. Callers can no longer reach any course via IVR.`
```

---

### Gap 3 — AC2: "Permanently Released / Different Number" Warning Not in Dialog

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `confirmDeactivation()`

The AC requires this specific text: *"Your number will be permanently released. If you reactivate LooperVoice in the future, you will receive a different number."*

Swal's `text` field is a single string. The `html` field supports multi-line content. Updated dialog:

```typescript
Swal({
  title: 'Deactivate Club IVR?',
  html: `
    <p><strong>${this.statusData.FriendlyNumber}</strong> will be permanently released and all
    ${enabledCount} course(s) will be disabled.</p>
    <p style="margin-top:12px; color:#e74c3c;">
      <strong>Your number will be permanently released.</strong>
      If you reactivate LooperVoice in the future, you will receive a different number.
    </p>
    <p style="margin-top:8px;">Callers can no longer reach any course via IVR.</p>
  `,
  type: 'warning',
  showCancelButton: true,
  confirmButtonColor: '#e74c3c',
  confirmButtonText: 'Yes, Permanently Deactivate',
  cancelButtonText: 'Cancel',
})
```

---

### Gap 4 — AC6: No Background Cleanup Job for Orphaned Registry Entries

**Current state:**

If Python's DB commit to mark `IvrPhoneRegistry` as `released` succeeds but the network call back to ASP.NET times out, or if ASP.NET's POS DB write fails after Python already committed, the two databases can drift out of sync. AC6 requires a background cleanup job to reconcile these cases.

No such job currently exists in the Python server.

**What's needed:**

A scheduled task (or admin endpoint) in Python that:
1. Queries `IvrPhoneRegistry` for rows with `status = "released"` where `released_at > N days ago`
2. Cross-checks with Twilio to confirm the number was actually released (i.e. not in `incoming_phone_numbers`)
3. For any orphaned numbers still in Twilio, logs a warning for manual follow-up or attempts re-release

This is a background operations concern and is separate from the main deactivation flow. The simplest first implementation is an admin endpoint:
```
GET /api/loopervoice/admin/orphaned-numbers
```
that returns numbers where the registry says `released` but Twilio still holds them. Full background job scheduling (cron/celery) is a follow-up implementation detail.

---

## Current Deactivation Flow (Annotated)

```
Angular confirmDeactivation()
    │  Dialog missing: phone number, "permanently released" warning   ← AC1 ⚠️, AC2 ❌
    │
    POST /LooperVOiceIntegration/Settings { Action:"deactivate", ClubId }
    │
    ASP.NET DeactivateViaProxy()
    │   ├─ CallPythonSettings({ Action:"deactivate", ClubId, Env })
    │   │   ← result DISCARDED — not checked                          ← AC3 ❌ bug #2
    │   │
    │   Python deactivate action
    │   │   ├─ svc.release_number(twilio_sid)
    │   │   │   ← ProvisioningError caught + logged, NOT propagated   ← AC3 ❌ bug #1
    │   │   ├─ IvrPhoneRegistry → status="released" (always)
    │   │   └─ return _ok() (always, even if Twilio failed)
    │   │
    │   ├─ UPDATE GF_LooperVOiceIntegration → IsDeleted=1, released   ← AC4 ✅ (writes correct)
    │   └─ UPDATE GF_Settings → IVR_Enabled='false' all courses        ← AC4 ✅
    │
    Angular success → Swal → loadStatus() → view='not-configured'    ← AC8 ✅
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `ivr_provision.py` — `deactivate` | Replace `except ProvisioningError: logger.error(...)` with `return _err(...)` to propagate Twilio failure | AC3 |
| 2 | `LooperVOiceModel.cs` — `DeactivateViaProxy()` | Assign `CallPythonSettings()` result; abort with error if `Status != 1` before any DB writes | AC3 |
| 3 | `looper-voice.component.ts` — `confirmDeactivation()` | Switch `text:` to `html:` in Swal; include `statusData.FriendlyNumber` | AC1 |
| 4 | `looper-voice.component.ts` — `confirmDeactivation()` | Add AC2's "permanently released / different number" warning text to Swal HTML | AC2 |
| 5 | Python admin router | Add `GET /api/loopervoice/admin/orphaned-numbers` endpoint to surface registry/Twilio drift | AC6 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Dialog shows current phone number and consequences | ✅ After items 3, 4 |
| AC2 | "Permanently released / different number next time" language in dialog | ✅ After item 4 |
| AC3 | Twilio release failure aborts entire operation; no DB changes | ✅ After items 1, 2 |
| AC4 | Successful release → soft-delete + all courses disabled | ✅ Already done (writes are correct) |
| AC5 | Voice Agent registry notified | ✅ Already done |
| AC6 | Registry notification failure logged, deactivation continues; cleanup surfaced | ✅ After item 5 (partial — full cron job is follow-up) |
| AC7 | In-progress calls complete normally | ✅ Already done |
| AC8 | Angular shows "Not Set Up" after success | ✅ Already done |
