# Story 004 — CCAI-352: IVR Status Check on Settings Panel Load

**Jira Epic:** [CCAI-337 — EPIC 1: IVR Provisioning & Setup](https://clubcaddie.atlassian.net/browse/CCAI-337)
**Jira Story:** [CCAI-352 — IVR Status Check on Settings Panel Load](https://clubcaddie.atlassian.net/browse/CCAI-352)
**Type:** Story
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/CCAI-352-ivr-status-panel`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

When a club admin opens the LooperVoice settings panel in ClubCaddie Angular, the panel must immediately query the POS for the club's current IVR state and render the correct view — setup wizard if never configured, or the active management panel if already live. The admin must never see a blank screen, must see a loading indicator, and must get a retry option if the call fails or hangs.

---

## Acceptance Criteria (from Jira)

| # | Criterion | Status |
|---|---|---|
| AC1 | POS queried with CourseId on panel load; response within 3 seconds | ⚠️ Partial |
| AC2 | Response indicates "not configured" if never activated | ✅ Done |
| AC3 | Response includes phone number, club name, all courses with on/off status | ✅ Done |
| AC4 | Course list includes every course regardless of IVR enabled | ✅ Done |
| AC5 | Pro shop phone number included in status response | ❌ Missing |
| AC6 | Angular shows loading skeleton while fetching — no blank screen | ✅ Done |
| AC7 | Angular renders "Not Set Up" screen if POS returns not-configured | ✅ Done |
| AC8 | Angular renders Active Panel if POS returns configured status | ✅ Done |
| AC9 | If POS call fails or exceeds 5 seconds → inline error with retry button | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| ASP.NET PosApi | `D:\project\golfler_asp_2` | Fix N+1 query in `GetCourseDtos()` |
| Angular Frontend | `D:\project\sgs-cts-angular` | Add 5-second timeout + error view + retry button |

---

## Current Implementation — What Is Done

### POS — `GetIvrStatus()` (AC2, AC3, AC4 covered)

**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs`
**Triggered by:** `POST /LooperVOiceIntegration/Settings { Action: "status", CourseId, EnvName }`

The method runs 5 DB queries:
1. `GF_CourseInfo WHERE ID = @courseId` → resolves CourseId to ClubId
2. `GF_LooperVOiceIntegration WHERE ClubId = @clubId AND IsDeleted = 0` → reads IVR config (phone, SID, webhook)
3. `GF_Courses WHERE ID = @clubId` → reads club name
4. `GF_CourseInfo WHERE ClubHouseID = @clubId` → **all courses** for the club (no IVR filter)
5. Per course: `GF_Settings WHERE Name = 'IVR_Enabled' AND CourseID = @cid` → on/off flag per course

Returns `IvrStatusDto`:

```csharp
public class IvrStatusDto
{
    public bool   Configured            { get; set; }   // false when PhoneNumber is null
    public bool   IvrEnabled            { get; set; }   // IVR on/off for THIS specific course
    public string PhoneNumber           { get; set; }   // E.164 Twilio number
    public string FriendlyNumber        { get; set; }   // (408) 555-1234 format
    public string TwilioSid             { get; set; }
    public string StripeSubscriptionId  { get; set; }
    public long   ClubId                { get; set; }
    public string ClubName              { get; set; }
    public List<IvrCourseDto> EnabledCourses { get; set; }  // ALL courses despite the name
}

public class IvrCourseDto
{
    public long   CourseId   { get; set; }
    public string CourseName { get; set; }
    public bool   IvrEnabled { get; set; }  // per-course on/off
    public string TimeZone   { get; set; }
}
```

`Configured = !string.IsNullOrEmpty(PhoneNumber)` — returns `false` when the club has never activated.

`EnabledCourses` is misnamed — it contains **all courses** for the club, each with their individual `IvrEnabled` flag. AC4 is satisfied.

---

### Angular — `loadStatus()` and View States (AC6, AC7, AC8 covered)

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts`

```typescript
loadStatus() {
  this.view = 'loading';                                         // AC6 ✅
  this.looperVoiceService.settings('status', { CourseId: this.posCourseId }).subscribe(
    res => {
      const data = res.Record;
      this.statusData = data || null;
      if (!data || !data.Configured) {
        this.view = 'not-configured';                            // AC7 ✅
        return;
      }
      this.view = 'status';                                      // AC8 ✅
      this.loadRegistry();
    },
    () => { this.view = 'not-configured'; }                     // AC9 ❌ silent — no error shown
  );
}
```

**Loading state** (`view === 'loading'`): spinning icon + "Loading IVR status…" text. Covers AC6.

**Not Set Up state** (`view === 'not-configured'`): "IVR Not Set Up" with a "SET UP IVR FOR THIS COURSE" button. Covers AC7.

**Active panel state** (`view === 'status'`): club shared number card, FriendlyNumber, ClubName, $29/mo, per-course toggle list, registry details. Covers AC8.

**All view states:**

| State | When shown |
|---|---|
| `loading` | Immediately on panel open |
| `not-configured` | POS returns `Configured = false` — or on any error (currently) |
| `pick-number` | User starts activation flow |
| `billing` | User selects a number and proceeds |
| `success` | Activation complete |
| `status` | Club has active IVR |

---

## What Is Missing

### Gap 1 — AC9: No Timeout, No Error View, No Retry Button

**Files:**
- `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts`
- `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.html`

**Three problems in the current error handler:**

1. **No 5-second timeout** — `fetch()` in `HttpNetworkUtil` has no timeout set. Browser default is 30-120 seconds. If POS is slow the admin sits on a spinner indefinitely.

2. **Error falls back silently to `not-configured`** — `() => { this.view = 'not-configured'; }` means a POS failure shows the "IVR Not Set Up" screen with a "SET UP IVR" button. An already-configured club admin would see the setup wizard and could accidentally re-trigger activation.

3. **No retry button** — no `'error'` view state exists and no retry mechanism.

**Fix 1 — Add 5-second timeout + error state:**

```typescript
import { timeout, catchError } from 'rxjs/operators';
import { throwError } from 'rxjs';

loadStatus() {
  this.view = 'loading';
  this.looperVoiceService.settings('status', { CourseId: this.posCourseId })
    .pipe(
      timeout(5000),
      catchError(err => {
        this.view = 'error';
        return throwError(() => err);
      })
    )
    .subscribe(
      res => {
        const data = res.Record;
        this.statusData = data || null;
        if (!data || !data.Configured) {
          this.view = 'not-configured';
          return;
        }
        this.view = 'status';
        this.loadRegistry();
      },
      () => {}
    );
}

retryLoadStatus() {
  this.loadStatus();
}
```

**Fix 2 — Add error view to the template:**

```html
<div *ngIf="view === 'error'" class="input-container">
  <div class="lv-empty-state">
    <i class="fa fa-exclamation-triangle fa-3x lv-icon-warning" aria-hidden="true"></i>
    <h3>Could Not Load IVR Status</h3>
    <p>The request timed out or failed. Check your connection and try again.</p>
    <button
      class="ico-btn lv-btn-secondary"
      (click)="retryLoadStatus()"
      style="margin-top:16px;"
    >
      <i class="fa fa-refresh" aria-hidden="true"></i>
      RETRY
    </button>
  </div>
</div>
```

---

### Gap 2 — AC1: N+1 Query Slows POS Response

**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` — `GetCourseDtos()`

`GetIvrStatus()` runs one `GF_Settings` query per course to check `IVR_Enabled`. For a club with 5 courses that is 5 separate round-trips. AC1 requires a response within 3 seconds.

**Current (N+1):**
```sql
-- Runs once per course:
SELECT Value FROM GF_Settings
WHERE Name = 'IVR_Enabled' AND CourseID = @cid
```

**Fix — single batch query:**
```sql
SELECT CourseID, Value
FROM GF_Settings
WHERE Name = 'IVR_Enabled'
  AND CourseID IN (SELECT ID FROM GF_CourseInfo WHERE ClubHouseID = @clubId)
```

Load all course flags in one round-trip, build the `IvrCourseDto` list in memory.

---

## Implementation Checklist

| File | Change | AC |
|---|---|---|
| `LooperVOiceModel.cs` — `GetCourseDtos()` | Batch IVR_Enabled lookup (single IN query, not N+1) | AC1 |
| `looper-voice.component.ts` — `loadStatus()` | Add RxJS `timeout(5000)` + `catchError` → `view = 'error'` | AC9 |
| `looper-voice.component.ts` | Add `retryLoadStatus()` method | AC9 |
| `looper-voice.component.html` | Add `*ngIf="view === 'error'"` block with message + retry button | AC9 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | POS responds within 3 seconds | ✅ After Gap 2 N+1 fix; Angular 5s timeout enforces client-side SLA |
| AC2 | Not-configured response if never activated | ✅ Already done |
| AC3 | Phone number, club name, all courses with on/off | ✅ Already done |
| AC4 | All courses regardless of IVR status | ✅ Already done |
| AC6 | Loading spinner — no blank screen | ✅ Already done |
| AC7 | "Not Set Up" view when not configured | ✅ Already done |
| AC8 | Active panel when configured | ✅ Already done |
| AC9 | 5-second timeout + inline error + retry button | ✅ After Gap 1 fix |
