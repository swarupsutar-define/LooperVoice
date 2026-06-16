# Story 007 — CCAI-355: Activate IVR — Purchase Number & Save Configuration

**Jira Epic:** [CCAI-337 — EPIC 1: IVR Provisioning & Setup](https://clubcaddie.atlassian.net/browse/CCAI-337)
**Jira Story:** [CCAI-355 — Activate IVR — Purchase Number & Save Configuration](https://clubcaddie.atlassian.net/browse/CCAI-355)
**Type:** Story
**Priority:** P3 — Important
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/CCAI-355-ivr-activate`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

The admin has selected a phone number and reviewed billing. When they click "Confirm & Activate", the system must purchase the Twilio number for the club, register the configuration, persist all IVR config to the POS, and enable the selected courses — all as a single transactional operation with full rollback if any step fails.

**Call chain:** Angular → ASP.NET POS → Python (Twilio purchase) → POS DB writes

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Admin submits: selected phone number and list of courses to enable | ⚠️ Partial |
| AC2 | POS sends registration request to Voice Agent; Voice Agent handles Twilio purchase | ✅ Done |
| AC3 | POS saves IVR config to DB only after Voice Agent success: phone number, Twilio SID, active status, timestamp | ⚠️ Partial |
| AC4 | POS registers a webhook route for inbound calls to the Voice Agent | ✅ Done |
| AC5 | Each selected course is marked as IVR-enabled in the POS | ✅ Done |
| AC6 | If Voice Agent registration fails or returns failure, activation is aborted; no POS config written | ✅ Done |
| AC7 | If any POS-side step fails after Voice Agent confirmation, POS deregisters with Voice Agent to release the number, then rolls back | ❌ Missing |
| AC8 | If deregistration itself fails during rollback, record in audit log; activation still aborted | ❌ Missing |
| AC9 | Angular shows success screen with activated phone number on completion | ✅ Done |
| AC10 | Activation button disabled after first click; only re-enabled on error — prevents double submission | ✅ Done |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Angular Frontend | `D:\project\sgs-cts-angular` | `setting/looper-voice/looper-voice.component.ts` + `.html` |
| ASP.NET PosApi | `D:\project\golfler_asp_2` | `Models/LooperVOiceModel.cs` — `ActivateViaProxy()` |
| Python LooperVoice | `D:\LooperVoice\server` | `routers/ivr_provision.py` — `activate` action |

---

## What Is Done

### AC1 — Admin submits phone number and courses ✅

**Angular `confirmActivation()`** (`looper-voice.component.ts` lines 183–217):
```typescript
this.looperVoiceService.settings('activate', {
  PosCourseId: this.posCourseId,
  PhoneNumber: this.selectedNumber,
  EnableCourseIds: this.selectedEnableCourseIds,
  ClubId: this.clubId,
  ClubName: this.getClubName(),
}).subscribe(...)
```

`selectedNumber` is the E.164 phone number selected in the pick-number step. `selectedEnableCourseIds` is the array of course IDs chosen on the billing/confirm screen.

---

### AC2 — POS → Python → Twilio purchase chain ✅

**ASP.NET `ActivateViaProxy()`** (`LooperVOiceModel.cs` lines 420–505):

```csharp
var pythonResp = CallPythonSettings(new
{
    Action = "activate",
    PhoneNumber = req.PhoneNumber,
    ClubId = req.ClubId,
    PosCourseId = req.PosCourseId,
    EnableCourseIds = req.EnableCourseIds,
    Env = req.EnvName,
    ClubName = req.ClubName,
});
```

**Python `activate` action** (`ivr_provision.py` lines 195–277):
- Finds or creates an `IvrPhoneRegistry` row for the club+env
- Calls `svc.provision_number(course_id, phone_number, club_name, webhook_base_url)`
- `ProvisionService.provision_number()` calls `self._client.incoming_phone_numbers.create(phone_number=..., voice_url=..., voice_method="POST")`
- Returns `{ PhoneNumber, FriendlyNumber, TwilioSid, WebhookUrl, MonthlyCost }`

---

### AC3 — POS saves config after Voice Agent success ✅

**ASP.NET `ActivateViaProxy()`** lines 441–487 — on `pythonResp.Status == 1`:

```csharp
UPDATE GF_LooperVOiceIntegration SET
    PhoneNumber=@phone,
    FriendlyNumber=@friendly,
    TwilioSid=@sid,
    WebhookUrl=@webhookUrl,
    CourseId=@courseId,
    Status='number_registered',
    ActivatedAt=GETUTCDATE(),
    UpdatedAt=GETUTCDATE()
WHERE ClubId=@clubId AND EnvName=@envName AND IsDeleted=0
```

Then a second UPDATE saves `EnableCourseIds` as JSON. Python simultaneously upserts `IvrPhoneRegistry` with `status="number_registered"`.

---

### AC4 — Webhook registered at purchase time ✅

**Python `provision_service.py` — `provision_number()`** (lines 95–145):
```python
create_kwargs["voice_url"] = f"{base}/ivr/club-call"
create_kwargs["voice_method"] = "POST"
number = self._client.incoming_phone_numbers.create(**create_kwargs)
```

The webhook is wired to Twilio at the moment of number purchase. ASP.NET saves the returned `WebhookUrl` to `GF_LooperVOiceIntegration.WebhookUrl`. No separate registration step is needed.

---

### AC5 — Selected courses enabled in POS ✅

**ASP.NET `ActivateViaProxy()`** lines 484–486:
```csharp
foreach (var cid in courseIds)
    ToggleCourse(new ToggleCourseRequest { PosCourseId = cid, Enabled = true });
```

`ToggleCourse()` writes `IVR_Enabled = 'true'` to `GF_Settings` for each selected course. Falls back to `[req.PosCourseId]` if `EnableCourseIds` is empty.

---

### AC6 — Python failure aborts; no config written ✅

**ASP.NET `ActivateViaProxy()`** lines 488–500 — on `pythonResp.Status != 1`:

```csharp
else
{
    UPDATE GF_LooperVOiceIntegration
    SET Status='registration_failed', UpdatedAt=GETUTCDATE()
    WHERE ClubId=@clubId AND EnvName=@envName AND IsDeleted=0
}
```

On Python failure: only the status field is updated to `registration_failed`. Phone number, TwilioSid, WebhookUrl, and enabled courses are never written. AC6 is satisfied.

---

### AC9 — Angular success screen ✅

**Angular `confirmActivation()`** (`looper-voice.component.ts` lines 204–208):
```typescript
this.activatedFriendly = data.FriendlyNumber;
this.successMessage = data.Message || `Your club's shared IVR number is now live...`;
this.view = 'success';
```

HTML success view shows a check-circle icon, `{{ activatedFriendly }}` in display format, and a "BACK TO IVR SETTINGS" button.

---

### AC10 — Double-submission prevention ✅

```typescript
this.spinnerStatus = true;   // disables button
this.spinner.show();
// ...subscribe:
//   success: view changes to 'success' (button no longer rendered)
//   error:   spinnerStatus = false → button re-enabled, Swal error shown
```

Confirm button: `[disabled]="spinnerStatus"`. Disabled while the request is in flight, re-enabled if the call fails.

---

## What Is Missing

### Gap 1 — AC7: No Rollback if POS-Side DB Step Fails After Python Purchase

**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` — `ActivateViaProxy()` lines 439–501

**Current state:**

After Python returns `Status == 1` (number purchased and billed by Twilio), all POS DB writes run inside a single `using (var conn = OpenConnection())` block with NO nested try/catch and NO rollback path:

```csharp
if (pythonResp.Status == 1)
{
    // ① UPDATE GF_LooperVOiceIntegration — phone, SID, webhook
    // ② UPDATE GF_LooperVOiceIntegration — EnableCourseIds
    // ③ foreach course: ToggleCourse() → GF_Settings
    // ← If any of ①②③ throws, outer catch returns an error
    //   but the Twilio number is already purchased and billing
}
```

If any SQL step fails after Twilio purchase, the outer `catch (Exception ex)` returns an error to Angular — but the Twilio number has been purchased and will keep billing. No attempt is made to call Python to release it.

**Fix — wrap POS writes in try/catch with deregistration on failure:**

```csharp
if (pythonResp.Status == 1)
{
    var record = pythonResp.Record as JObject;
    string phone      = record?["PhoneNumber"]?.ToString() ?? req.PhoneNumber;
    string friendly   = record?["FriendlyNumber"]?.ToString() ?? "";
    string sid        = record?["TwilioSid"]?.ToString() ?? "";
    string webhookUrl = record?["WebhookUrl"]?.ToString() ?? "";

    try
    {
        using (var conn = OpenConnection())
        {
            // ① UPDATE phone/SID/webhook/status
            // ② UPDATE EnableCourseIds
            // ③ Enable courses in GF_Settings
        }
    }
    catch (Exception dbEx)
    {
        // AC7 — POS write failed after Twilio purchase: deregister the number
        var deregResp = CallPythonSettings(new
        {
            Action = "deactivate",
            ClubId = req.ClubId,
            Env = req.EnvName,
        });

        if (deregResp.Status != 1)
        {
            // AC8 — Deregistration also failed: write to audit log for manual cleanup
            LogActivationRollbackFailure(req.ClubId, req.EnvName, phone, sid,
                                         dbEx.Message, deregResp.Message);
        }

        return new Response { Status = 0, Message = $"Activation rolled back: {dbEx.Message}", Record = null };
    }
}
```

---

### Gap 2 — AC8: No Audit Log for Deregistration Failure

No audit log table or mechanism exists. When rollback itself fails (Gap 1 fix calls `deactivate` but Python also fails), there is nowhere to record the orphaned Twilio number for manual cleanup.

**Suggested SQL Server migration:**
```sql
CREATE TABLE GF_IvrAuditLog (
    Id          BIGINT        IDENTITY(1,1) PRIMARY KEY,
    ClubId      BIGINT        NOT NULL,
    EnvName     NVARCHAR(50)  NULL,
    EventType   NVARCHAR(50)  NOT NULL,   -- 'rollback_failed', 'manual_cleanup_required'
    PhoneNumber NVARCHAR(30)  NULL,
    TwilioSid   NVARCHAR(100) NULL,
    Details     NVARCHAR(MAX) NULL,
    CreatedAt   DATETIME2     NOT NULL DEFAULT GETUTCDATE()
);
```

**`LogActivationRollbackFailure()` method on `IVRIntegration`:**
```csharp
private void LogActivationRollbackFailure(long clubId, string envName, string phone,
                                           string sid, string dbError, string deregError)
{
    try
    {
        using (var conn = OpenConnection())
        using (var cmd = new SqlCommand(
            "INSERT INTO GF_IvrAuditLog (ClubId,EnvName,EventType,PhoneNumber,TwilioSid,Details,CreatedAt) " +
            "VALUES (@clubId,@envName,'rollback_failed',@phone,@sid,@details,GETUTCDATE())", conn))
        {
            cmd.Parameters.AddWithValue("@clubId", clubId);
            cmd.Parameters.AddWithValue("@envName", (object)envName ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@phone", (object)phone ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@sid", (object)sid ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@details", $"DB error: {dbError} | Dereg error: {deregError}");
            cmd.ExecuteNonQuery();
        }
    }
    catch { /* audit log failure must not mask the original error */ }
}
```

---

## Current Activation Flow (Annotated)

```
Angular confirmActivation()
    │  sends: PhoneNumber, EnableCourseIds, ClubId, ClubName
    │
    POST /LooperVOiceIntegration/Settings { Action:"activate" }
    │
    ASP.NET ActivateViaProxy()
    │   ├─ CallPythonSettings({ Action:"activate", PhoneNumber, ClubId, ... })
    │   │
    │   Python activate action
    │   │   ├─ Finds IvrPhoneRegistry row (from searchNumbers step)
    │   │   ├─ svc.provision_number() → Twilio purchases number + sets VoiceUrl   ← AC4 ✅
    │   │   ├─ _fetch_enable_courses() → enriches course IDs with names/timezones
    │   │   └─ Upserts IvrPhoneRegistry → status="number_registered"              ← AC2 ✅
    │   │
    │   if pythonResp.Status == 1:
    │   │   ├─ UPDATE GF_LooperVOiceIntegration (phone, SID, webhook, status)     ← AC3 ✅
    │   │   ├─ UPDATE GF_LooperVOiceIntegration (EnableCourseIds)
    │   │   └─ foreach course: ToggleCourse(IVR_Enabled=true)                     ← AC5 ✅
    │   │       (no rollback if any of these throw)                                ← AC7 ❌
    │   else:
    │       UPDATE status='registration_failed' only                               ← AC6 ✅
    │
    Angular: view = 'success', show activatedFriendly                              ← AC9 ✅
    (spinner prevents re-click)                                                    ← AC10 ✅
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | SQL Server migration | Create `GF_IvrAuditLog` table | AC8 |
| 2 | `LooperVOiceModel.cs` — `ActivateViaProxy()` | Wrap POS DB writes in try/catch; call `deactivate` on Python if write fails | AC7 |
| 3 | `LooperVOiceModel.cs` | Add `LogActivationRollbackFailure()` method + audit log INSERT | AC8 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Admin submits phone number and courses to enable | ✅ Already done |
| AC2 | POS → Python → Twilio purchase | ✅ Already done |
| AC3 | POS saves all config after Voice Agent success | ✅ Already done |
| AC4 | Webhook registered at purchase time | ✅ Already done |
| AC5 | Selected courses enabled in GF_Settings | ✅ Already done |
| AC6 | Python failure aborts; no config written | ✅ Already done |
| AC7 | POS DB failure triggers deregistration + rollback | ✅ After item 2 |
| AC8 | Deregistration failure recorded in audit log | ✅ After items 1, 3 |
| AC9 | Angular success screen with phone number | ✅ Already done |
| AC10 | Button disabled after click, re-enabled on error | ✅ Already done |
