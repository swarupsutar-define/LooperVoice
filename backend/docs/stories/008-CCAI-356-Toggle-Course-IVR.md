# Story 008 — CCAI-356: Toggle Individual Course IVR On / Off

**Jira Epic:** [CCAI-338 — EPIC 2: Active IVR Management](https://clubcaddie.atlassian.net/browse/CCAI-338)
**Jira Story:** [CCAI-356 — Toggle Individual Course IVR On / Off](https://clubcaddie.atlassian.net/browse/CCAI-356)
**Type:** Story
**Priority:** P2 — Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/CCAI-356-course-toggle`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

From the Active Panel, a club admin can enable or disable LooperVoice for individual courses without releasing the shared club phone number. The change takes effect on the next new inbound call — calls already in progress are not interrupted. At least one course must always remain active while LooperVoice is enabled.

**Call chain:** Angular → ASP.NET POS (GF\_Settings + EnableCourseIds) → Python (enable\_course\_ids in IvrPhoneRegistry)

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Admin toggles a course on or off and the POS updates that course's IVR status | ✅ Done |
| AC2 | Status change persisted immediately; takes effect on next new inbound call; in-progress calls not interrupted | ✅ Done |
| AC3 | Disabling removes course from caller menu but does not delete any configuration | ✅ Done |
| AC4 | Disabling the last remaining active course is rejected with a clear message | ❌ Missing |
| AC5 | Angular updates the toggle only after receiving a success response — not optimistically | ✅ Done |
| AC6 | If the save fails, the toggle reverts to its previous state and an inline error is shown | ⚠️ Partial |
| AC7 | A brief 'Saved ✓' confirmation appears next to the toggle for 2 seconds on success | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Key File |
|---|---|---|
| Angular Frontend | `D:\project\sgs-cts-angular` | `setting/looper-voice/looper-voice.component.ts` + `.html` |
| ASP.NET PosApi | `D:\project\golfler_asp_2` | `Models/LooperVOiceModel.cs` — `ToggleCourseWithPythonSync()` |
| Python LooperVoice | `D:\LooperVoice\server` | `routers/ivr_provision.py` — `togglecourse` action |

---

## What Is Done

### AC1 — Full toggle chain implemented ✅

**Angular `toggleCourse()`** (`looper-voice.component.ts` lines 246–263):
```typescript
toggleCourse(courseId: number, currentEnabled: boolean) {
  const action = currentEnabled ? 'disable' : 'enable';
  Swal({
    title: `${currentEnabled ? 'Disable' : 'Enable'} course?`,
    text: currentEnabled
      ? 'Callers will no longer be offered this course when they dial the IVR.'
      : 'Callers will be able to select this course when they dial the IVR.',
    type: 'warning',
    showCancelButton: true,
    confirmButtonText: currentEnabled ? 'Yes, Disable' : 'Yes, Enable',
    confirmButtonColor: currentEnabled ? '#e74c3c' : '#27ae60',
  }).then(result => {
    if (!result.value) return;
    this.looperVoiceService.settings('toggleCourse', {
      PosCourseId: courseId,
      Enabled: !currentEnabled
    }).subscribe(
      () => this.loadStatus(),
      () => Swal('Error', `Failed to ${action} course.`, 'error')
    );
  });
}
```

**ASP.NET `ToggleCourseWithPythonSync()`** (`LooperVOiceModel.cs` lines 507–572):
1. Calls `ToggleCourse()` — writes `IVR_Enabled = 'true'/'false'` to `GF_Settings`
2. Resolves `clubId` from `courseId` via `GF_CourseInfo`
3. Reads `EnableCourseIds` JSON from `GF_LooperVOiceIntegration`, adds or removes the course ID, writes it back
4. Calls `CallPythonSettings({ Action:"toggleCourse", PosCourseId, ClubId, Enabled, Env })`

**Python `togglecourse` action** (`ivr_provision.py` lines 279–321):
- Finds the `number_registered` row for the club+env
- Normalises `enable_course_ids` (handles legacy int list and new enriched dict list)
- On enable: calls `_fetch_enable_courses()` to enrich the new course with name/timezone, appends to list
- On disable: `courses = [c for c in courses if c["course_id"] != course_id]`
- Saves updated `enable_course_ids` back to `IvrPhoneRegistry`

---

### AC2 — Immediate persistence; no in-progress call disruption ✅

All three writes (GF\_Settings, GF\_LooperVOiceIntegration, IvrPhoneRegistry) happen synchronously in the request cycle. Python's call router reads `enable_course_ids` when a new call arrives — not cached mid-call — so a course disabled during an active call will already have been routed to that course. New calls after the toggle see the updated list immediately.

---

### AC3 — Disable removes from menu, config intact ✅

Python: `courses = [c for c in courses if c["course_id"] != course_id]` removes the course from the active routing list without touching any course record in the POS. ASP.NET sets `IVR_Enabled = 'false'` in `GF_Settings` — a flag, not a deletion. `GF_CourseInfo` rows and all booking config are untouched. Re-enabling restores the course to the menu via `_fetch_enable_courses()`.

---

### AC5 — Non-optimistic toggle update ✅

The success handler is `() => this.loadStatus()` — it reloads the full status from POS before re-rendering the course list. The toggle button's `IvrEnabled` state is never modified client-side; it comes from `statusData.EnabledCourses` which is only updated after the full round-trip completes.

---

## What Is Missing

### Gap 1 — AC4: No Guard Against Disabling the Last Active Course

**Files:**
- `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `toggleCourse()`
- `D:\LooperVoice\server\routers\ivr_provision.py` — `togglecourse` action

**Current state:**

Angular's `toggleCourse()` shows a Swal confirmation and calls the API without checking how many courses are currently enabled. Python's `togglecourse` action removes the course without checking whether it was the last one. A club can end up with an active Twilio number and zero courses in the call menu, leaving callers with a live number that routes to nothing.

**Fix 1 — Angular pre-flight guard (UX layer):**

```typescript
toggleCourse(courseId: number, currentEnabled: boolean) {
  if (currentEnabled) {
    const enabledCount = (this.statusData.EnabledCourses || [])
      .filter((c: any) => c.IvrEnabled).length;
    if (enabledCount <= 1) {
      Swal(
        'Cannot Disable',
        'At least one course must remain active while LooperVoice is enabled.',
        'warning'
      );
      return;
    }
  }
  // ... existing Swal confirmation + API call
}
```

**Fix 2 — Python enforcement (server layer):**

In `ivr_provision.py`, `togglecourse` branch, before removing the course:

```python
elif not enabled:
    if len([c for c in courses if c["course_id"] != course_id]) == 0:
        return _err(
            "At least one course must remain active while LooperVoice is enabled."
        )
    courses = [c for c in courses if c["course_id"] != course_id]
```

The Angular guard provides immediate UX feedback. The Python guard prevents the constraint from being bypassed by direct API calls.

---

### Gap 2 — AC6: Error Is a Modal Dialog, Not Inline

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `toggleCourse()` error handler

**Current state:**
```typescript
() => Swal('Error', `Failed to ${action} course.`, 'error')
```

The error opens a full Swal modal dialog. The toggle state does not change (AC5's non-optimistic approach means the revert is implicit), but the AC specifies an **inline error** next to the toggle — not a blocking modal.

**Fix — per-course inline error state:**

Add to the component class:
```typescript
courseErrors: { [courseId: number]: string } = {};
courseSaving: { [courseId: number]: boolean } = {};
```

Update `toggleCourse()`:
```typescript
this.courseErrors[courseId] = '';
this.courseSaving[courseId] = true;

this.looperVoiceService.settings('toggleCourse', { PosCourseId: courseId, Enabled: !currentEnabled })
  .subscribe(
    () => {
      this.courseSaving[courseId] = false;
      this.loadStatus();
    },
    () => {
      this.courseSaving[courseId] = false;
      this.courseErrors[courseId] = `Failed to ${action} course. Please try again.`;
    }
  );
```

Update the course row template:
```html
<div class="lv-course-toggle">
  <span class="lv-badge" [ngClass]="c.IvrEnabled ? 'lv-badge-active' : 'lv-badge-inactive'">
    {{ c.IvrEnabled ? 'ENABLED' : 'DISABLED' }}
  </span>
  <button
    class="ico-btn lv-toggle-btn"
    [ngClass]="c.IvrEnabled ? 'lv-btn-muted' : 'lv-btn-primary'"
    [disabled]="courseSaving[c.CourseId]"
    (click)="toggleCourse(c.CourseId, c.IvrEnabled)"
  >
    <i *ngIf="courseSaving[c.CourseId]" class="fa fa-circle-o-notch fa-spin" aria-hidden="true"></i>
    {{ courseSaving[c.CourseId] ? '' : (c.IvrEnabled ? 'DISABLE' : 'ENABLE') }}
  </button>
  <span *ngIf="courseErrors[c.CourseId]" class="lv-toggle-error">
    {{ courseErrors[c.CourseId] }}
  </span>
</div>
```

---

### Gap 3 — AC7: No 'Saved ✓' Transient Confirmation

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` + `.html`

**Current state:** On success, `loadStatus()` reloads the whole panel. No transient "Saved ✓" message appears.

**Fix — per-course saved flag with 2-second auto-clear:**

Add to the component class:
```typescript
courseSavedFlags: { [courseId: number]: boolean } = {};
```

In the success handler of `toggleCourse()`:
```typescript
() => {
  this.courseSaving[courseId] = false;
  this.courseSavedFlags[courseId] = true;
  setTimeout(() => { this.courseSavedFlags[courseId] = false; }, 2000);
  this.loadStatus();
}
```

Note: `loadStatus()` re-renders the list, which resets the DOM. The `courseSavedFlags` map survives the re-render (it's on the component, not in `statusData`), so the "Saved ✓" badge remains visible for its 2-second window even after the list refreshes.

Add to the course row template (alongside the inline error span):
```html
<span *ngIf="courseSavedFlags[c.CourseId]" class="lv-toggle-saved">
  <i class="fa fa-check" aria-hidden="true"></i> Saved
</span>
```

Suggested CSS (add to `looper-voice.component.css`):
```css
.lv-toggle-error {
  color: #e74c3c;
  font-size: 12px;
  margin-left: 8px;
}

.lv-toggle-saved {
  color: #27ae60;
  font-size: 12px;
  margin-left: 8px;
  font-weight: 600;
}
```

---

## Current Toggle Flow (Annotated)

```
Angular toggleCourse(courseId, currentEnabled)
    │  no last-course guard                          ← AC4 ❌
    │
    Swal confirmation dialog
    │
    POST /LooperVOiceIntegration/Settings { Action:"toggleCourse", PosCourseId, Enabled }
    │
    ASP.NET ToggleCourseWithPythonSync()
    │   ├─ ToggleCourse() → GF_Settings IVR_Enabled = 'true'/'false'   ← AC1 ✅
    │   ├─ Read + update EnableCourseIds in GF_LooperVOiceIntegration   ← AC1 ✅
    │   └─ CallPythonSettings({ Action:"toggleCourse", ... })
    │
    Python togglecourse action
    │   ├─ Find number_registered row for club+env
    │   ├─ Normalise enable_course_ids (dict or legacy int)
    │   ├─ Add or remove course (no last-course guard)                  ← AC4 ❌
    │   └─ Save updated enable_course_ids → IvrPhoneRegistry
    │
    Angular success: () => this.loadStatus()                            ← AC5 ✅ (non-optimistic)
    Angular error:   () => Swal('Error', ...)                          ← AC6 ⚠️ (modal not inline)
    (no 'Saved ✓' flash)                                               ← AC7 ❌
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `looper-voice.component.ts` — `toggleCourse()` | Add enabled-count guard before Swal; show warning if last course | AC4 |
| 2 | `ivr_provision.py` — `togglecourse` | Add server-side last-course guard before removing | AC4 |
| 3 | `looper-voice.component.ts` | Add `courseErrors`, `courseSaving`, `courseSavedFlags` maps to class | AC6, AC7 |
| 4 | `looper-voice.component.ts` — `toggleCourse()` | Replace Swal error with inline `courseErrors[courseId]`; add `courseSaving` flag | AC6 |
| 5 | `looper-voice.component.ts` — `toggleCourse()` | On success: set `courseSavedFlags[courseId] = true`, clear after 2s via `setTimeout` | AC7 |
| 6 | `looper-voice.component.html` — course row | Add `[disabled]="courseSaving[c.CourseId]"`, inline error span, "Saved ✓" span | AC6, AC7 |
| 7 | `looper-voice.component.css` | Add `.lv-toggle-error` and `.lv-toggle-saved` styles | AC6, AC7 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Toggle persisted across POS + Python | ✅ Already done |
| AC2 | Immediate persistence; next call sees change; in-progress unaffected | ✅ Already done |
| AC3 | Disable removes from menu, config intact | ✅ Already done |
| AC4 | Last-course disable rejected with clear message | ✅ After items 1, 2 |
| AC5 | Non-optimistic toggle update | ✅ Already done |
| AC6 | Save failure: toggle reverts + inline error shown | ✅ After items 3, 4, 6 |
| AC7 | 'Saved ✓' for 2 seconds on success | ✅ After items 3, 5, 6, 7 |
