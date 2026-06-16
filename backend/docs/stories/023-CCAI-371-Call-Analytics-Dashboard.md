# Story 023 — CCAI-371: Call Analytics Dashboard

**Jira Story:** [CCAI-371 — Call Analytics Dashboard](https://clubcaddie.atlassian.net/browse/CCAI-371)
**Type:** Story
**Priority:** TBD
**Status:** To Do
**Branch:** TBD (recommend `feature/CCAI-371-analytics-dashboard`)
**Date Documented:** 2026-06-13
**Depends on:** Story 022 (CCAI-370) — `GF_IVR_CallLog` table and outcome fields must exist

---

## What This Story Is About

A reporting view inside the Angular LooperVoice settings panel gives club admins visibility into how their IVR is performing. Admins choose a date range (today / this week / this month / custom), see headline metrics (calls, bookings, cancellations, average duration, booking conversion rate), browse a recent calls table, and review a ranked list of unanswered questions to identify AI training gaps.

**Architecture:** Angular → POS (`POST /LooperVOiceIntegration/Settings`) → GolferWebAPI queries `GF_IVR_CallLog` (created by Story 022). The existing LooperVoice Python `/admin/calls/*` endpoints are ops-internal only (JWT-gated) and are not used by the club-admin Angular path.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | Admin can view for a selected date range: total calls, bookings completed via IVR, cancellations via IVR, transfers to staff, and average call duration | ❌ Missing |
| AC2 | Booking conversion rate shown as percentage of calls where a booking attempt was made | ❌ Missing |
| AC3 | Table of recent calls: date/time, duration, masked caller number, and outcome | ❌ Missing |
| AC4 | List of unanswered questions grouped by frequency | ❌ Missing |
| AC5 | Date range presets: today, this week, this month, custom range | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| ASP.NET GolferWebAPI | `D:\project\golfler_asp_2` | New `action = "analytics"` handler in `LooperVOiceModel.cs`, querying `GF_IVR_CallLog` |
| Angular Frontend | `D:\project\sgs-cts-angular` | New `'analytics'` view state in `looper-voice.component.ts` + `.html`, with date picker, metric cards, call table, and unanswered questions list |
| Python LooperVoice | `D:\LooperVoice\server` | Minor: add `booking_attempted` field to `CallLog` + `_call_session` tracking (AC2 prerequisite) |

---

## What Is Done

### Nothing in Angular ❌

The Angular `looper-voice.component.ts` has these view states:
`loading` → `not-configured` → `pick-number` → `billing` → `success` → `status`

No `'analytics'` view, no date picker, no metric cards, no recent call table, no unanswered questions section exist anywhere in the component or its template.

---

### LooperVoice Python — Internal admin analytics endpoints exist (but not usable here)

**File:** `D:\LooperVoice\server\routers\admin_calls.py`

These JWT-protected ops-internal endpoints exist and work correctly:

| Endpoint | What it returns |
|---|---|
| `GET /admin/calls` | Paginated list filterable by `club_id`, `course_id`, `date_from`, `date_to` |
| `GET /admin/calls/stats` | All-time totals: total_calls, prompt_tokens, costs, avg_duration |
| `GET /admin/calls/{call_sid}` | Single call detail with full transcript |
| `GET /admin/calls/cost-by-provider` | Cost breakdown by TTS/STT/Twilio provider |
| `GET /admin/dashboard/summary` | Live active_calls, calls_today, recent activity |

**Why they can't be used here:** All require a `Bearer` JWT issued by `/admin/auth/login`. The Angular POS does not acquire a LooperVoice admin JWT — it proxies all IVR operations through the POS API (`POST /LooperVOiceIntegration/Settings`). The POS is the correct intermediary for club-admin requests.

Additionally, these endpoints have no IVR-specific outcome fields (`booking_made`, `cancellation_made`, `transferred_to_staff`, `booking_attempted`) because those columns are being added in Story 022.

---

## What Is Missing

### Gap 1 — AC2 prerequisite: No `booking_attempted` tracking

AC2 requires a conversion rate = bookings completed / calls where a booking attempt was made. A "booking attempt" means `get_available_slots` was called — the caller tried to search for a slot, regardless of whether they confirmed.

**Currently:** `_call_session` tracks `booking_made` (Story 022 adds this). There is no `booking_attempted` flag.

**Fix — `bot.py` / `tools.py` / `call_log_service.py`:**

In `tools.py`, inside `handle_get_available_slots()`, set the session flag:

```python
# In handle_get_available_slots(), before returning results:
_call_session["booking_attempted"] = True
```

In `bot.py`, pass it through `record_call_outcome()` (Story 022's method):

```python
await call_log_service.record_call_outcome(
    call_sid,
    booking_attempted=_call_session.get("booking_attempted", False),
    booking_made=_call_session.get("booking_made", False),
    ...
)
```

**Fix — New `booking_attempted` column on `CallLog`** (extend Story 022 migration `0016`):

```python
op.add_column("call_log", sa.Column("booking_attempted", sa.Boolean(), nullable=False, server_default="false"))
```

**Fix — Include `booking_attempted` in `golfler_client.log_call_to_pos()` payload** and in the `GF_IVR_CallLog` table (Story 022 table schema):

```sql
BookingAttempted BIT NOT NULL DEFAULT 0,   -- add to GF_IVR_CallLog
```

---

### Gap 2 — AC1 + AC3 + AC4: No POS analytics endpoints

`GF_IVR_CallLog` (Story 022) will contain all the data needed. The POS must expose it to Angular via new `action` handlers.

**Fix — New action: `"analytics"` in `LooperVOiceModel.cs`**

```csharp
case "analytics":
    return GetIvrAnalytics(req);
```

```csharp
private Response GetIvrAnalytics(SettingsRequest req)
{
    // req.ClubId, req.CourseId (optional), req.DateFrom, req.DateTo
    DateTime from = string.IsNullOrEmpty(req.DateFrom)
        ? DateTime.UtcNow.Date
        : DateTime.Parse(req.DateFrom).ToUniversalTime();
    DateTime to = string.IsNullOrEmpty(req.DateTo)
        ? DateTime.UtcNow
        : DateTime.Parse(req.DateTo).ToUniversalTime().AddDays(1).AddTicks(-1);

    long clubId = req.ClubId;
    long? courseId = req.CourseId > 0 ? (long?)req.CourseId : null;

    object analytics;
    using (var conn = OpenConnection())
    {
        // ── Headline metrics (AC1 + AC2) ──────────────────────────────
        using (var cmd = new SqlCommand(@"
            SELECT
                COUNT(*)                          AS TotalCalls,
                SUM(CAST(BookingMade AS INT))     AS BookingsMade,
                SUM(CAST(BookingAttempted AS INT))AS BookingsAttempted,
                SUM(CAST(CancellationMade AS INT))AS Cancellations,
                SUM(CAST(TransferredToStaff AS INT)) AS Transfers,
                AVG(CAST(DurationSecs AS FLOAT))  AS AvgDurationSecs
            FROM GF_IVR_CallLog
            WHERE ClubId = @clubId
              AND (@courseId IS NULL OR CourseId = @courseId)
              AND EndedAt >= @from
              AND EndedAt <= @to
        ", conn))
        {
            cmd.Parameters.AddWithValue("@clubId",   clubId);
            cmd.Parameters.AddWithValue("@courseId", (object)courseId ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@from",     from);
            cmd.Parameters.AddWithValue("@to",       to);

            using (var reader = cmd.ExecuteReader())
            {
                reader.Read();
                int totalCalls       = reader.GetInt32(0);
                int bookingsMade     = reader.GetInt32(1);
                int bookingsAttempted= reader.GetInt32(2);
                int cancellations    = reader.GetInt32(3);
                int transfers        = reader.GetInt32(4);
                double? avgDuration  = reader.IsDBNull(5) ? (double?)null : reader.GetDouble(5);

                double conversionRate = bookingsAttempted > 0
                    ? Math.Round((double)bookingsMade / bookingsAttempted * 100, 1)
                    : 0.0;

                analytics = new
                {
                    TotalCalls        = totalCalls,
                    BookingsMade      = bookingsMade,
                    BookingsAttempted = bookingsAttempted,
                    Cancellations     = cancellations,
                    TransfersToStaff  = transfers,
                    AvgDurationSecs   = avgDuration.HasValue ? Math.Round(avgDuration.Value, 0) : (double?)null,
                    BookingConversionRate = conversionRate,  // AC2
                };
            }
        }

        // ── Recent calls table (AC3) ───────────────────────────────────
        var recentCalls = new List<object>();
        using (var cmd = new SqlCommand(@"
            SELECT TOP 50
                EndedAt, DurationSecs, CallerNumber,
                BookingMade, CancellationMade, TransferredToStaff, UnansweredQuestionText
            FROM GF_IVR_CallLog
            WHERE ClubId = @clubId
              AND (@courseId IS NULL OR CourseId = @courseId)
              AND EndedAt >= @from AND EndedAt <= @to
            ORDER BY EndedAt DESC
        ", conn))
        {
            cmd.Parameters.AddWithValue("@clubId",   clubId);
            cmd.Parameters.AddWithValue("@courseId", (object)courseId ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@from",     from);
            cmd.Parameters.AddWithValue("@to",       to);

            using (var reader = cmd.ExecuteReader())
            {
                while (reader.Read())
                {
                    string outcome = reader.GetBoolean(3) ? "Booking"
                                   : reader.GetBoolean(4) ? "Cancellation"
                                   : reader.GetBoolean(5) ? "Transferred"
                                   : !reader.IsDBNull(6)  ? "Unanswered"
                                   : "No Outcome";

                    // CallerNumber is already masked after 90 days (Story 022 AC5).
                    // Always show only last 4 digits for safety in the UI layer too.
                    string rawNumber = reader.GetString(2) ?? "";
                    string maskedNumber = rawNumber.Length >= 4
                        ? "****" + rawNumber.Substring(rawNumber.Length - 4)
                        : "****";

                    recentCalls.Add(new {
                        EndedAt       = reader.IsDBNull(0) ? (DateTime?)null : reader.GetDateTime(0),
                        DurationSecs  = reader.IsDBNull(1) ? (int?)null : reader.GetInt32(1),
                        CallerNumber  = maskedNumber,
                        Outcome       = outcome,
                    });
                }
            }
        }

        // ── Unanswered questions grouped by frequency (AC4) ───────────
        var unansweredQuestions = new List<object>();
        using (var cmd = new SqlCommand(@"
            SELECT UnansweredQuestionText, COUNT(*) AS Frequency
            FROM GF_IVR_CallLog
            WHERE ClubId = @clubId
              AND (@courseId IS NULL OR CourseId = @courseId)
              AND EndedAt >= @from AND EndedAt <= @to
              AND UnansweredQuestionText IS NOT NULL
              AND UnansweredQuestionText != ''
            GROUP BY UnansweredQuestionText
            ORDER BY COUNT(*) DESC
        ", conn))
        {
            cmd.Parameters.AddWithValue("@clubId",   clubId);
            cmd.Parameters.AddWithValue("@courseId", (object)courseId ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@from",     from);
            cmd.Parameters.AddWithValue("@to",       to);

            using (var reader = cmd.ExecuteReader())
            {
                while (reader.Read())
                    unansweredQuestions.Add(new {
                        Question  = reader.GetString(0),
                        Frequency = reader.GetInt32(1),
                    });
            }
        }

        return new Response
        {
            Status = 1,
            Record = new { Summary = analytics, RecentCalls = recentCalls, UnansweredQuestions = unansweredQuestions }
        };
    }
}
```

Update `SettingsRequest` DTO to include `DateFrom`, `DateTo`, `CourseId`:

```csharp
public class SettingsRequest
{
    // ... existing fields ...
    public string DateFrom { get; set; }   // ISO-8601 date string
    public string DateTo   { get; set; }   // ISO-8601 date string
    public long   CourseId { get; set; }   // 0 = club-wide aggregate
}
```

---

### Gap 3 — AC1 + AC2 + AC3 + AC4 + AC5: No Angular analytics view

The existing `looper-voice.component.ts` has no `'analytics'` view state, no date picker logic, no metric card rendering, no call table, and no unanswered questions list.

**Fix 3a — Add view state and data properties to `looper-voice.component.ts`:**

```typescript
// New properties for analytics view
analyticsLoading: boolean = false;
analyticsData: any = null;
analyticsError: string = '';

// Date range (AC5)
datePreset: string = 'this_month';   // 'today' | 'this_week' | 'this_month' | 'custom'
dateFrom: string = '';               // YYYY-MM-DD
dateTo: string = '';                 // YYYY-MM-DD
```

**Date range logic:**

```typescript
getDateRange(): { from: string; to: string } {
  const now = new Date();
  const fmt = (d: Date) => d.toISOString().split('T')[0];

  switch (this.datePreset) {
    case 'today':
      return { from: fmt(now), to: fmt(now) };
    case 'this_week': {
      const day = now.getDay();                          // 0=Sun
      const mon = new Date(now); mon.setDate(now.getDate() - day + 1);
      return { from: fmt(mon), to: fmt(now) };
    }
    case 'this_month': {
      const first = new Date(now.getFullYear(), now.getMonth(), 1);
      return { from: fmt(first), to: fmt(now) };
    }
    case 'custom':
      return { from: this.dateFrom, to: this.dateTo };
    default:
      return { from: fmt(now), to: fmt(now) };
  }
}
```

**Load analytics:**

```typescript
loadAnalytics() {
  this.analyticsLoading = true;
  this.analyticsError = '';
  const { from, to } = this.getDateRange();

  this.looperVoiceService.settings('analytics', {
    ClubId:   this.clubId,
    CourseId: this.posCourseId,
    DateFrom: from,
    DateTo:   to,
  }).subscribe(
    res => {
      this.analyticsData = res.Record || null;
      this.analyticsLoading = false;
    },
    () => {
      this.analyticsError = 'Failed to load analytics. Please try again.';
      this.analyticsLoading = false;
    }
  );
}

openAnalytics() {
  this.view = 'analytics';
  this.datePreset = 'this_month';
  this.loadAnalytics();
}

onPresetChange(preset: string) {
  this.datePreset = preset;
  if (preset !== 'custom') this.loadAnalytics();
}

onCustomDateApply() {
  if (this.dateFrom && this.dateTo) this.loadAnalytics();
}
```

**Add "View Analytics" button to the status view** (in `looper-voice.component.html`, inside `view === 'status'` section):

```html
<button class="ico-btn lv-btn-secondary" (click)="openAnalytics()" style="margin-top:12px;">
  <i class="fa fa-bar-chart" aria-hidden="true"></i> VIEW CALL ANALYTICS
</button>
```

**Fix 3b — Analytics view template (add to `looper-voice.component.html`):**

```html
<!-- ── Analytics View ─────────────────────────────────────────────────────── -->
<div *ngIf="view === 'analytics'" class="input-container">

  <div class="heading">
    <i class="fa fa-bar-chart" aria-hidden="true"></i>
    CALL ANALYTICS
    <button class="ico-btn lv-btn-muted lv-inline-btn" (click)="view = 'status'" style="float:right;">
      <i class="fa fa-arrow-left" aria-hidden="true"></i> BACK
    </button>
  </div>

  <!-- AC5 — Date range presets -->
  <div class="lv-date-presets">
    <button class="lv-chip" [class.lv-chip-active]="datePreset === 'today'"
            (click)="onPresetChange('today')">Today</button>
    <button class="lv-chip" [class.lv-chip-active]="datePreset === 'this_week'"
            (click)="onPresetChange('this_week')">This Week</button>
    <button class="lv-chip" [class.lv-chip-active]="datePreset === 'this_month'"
            (click)="onPresetChange('this_month')">This Month</button>
    <button class="lv-chip" [class.lv-chip-active]="datePreset === 'custom'"
            (click)="datePreset = 'custom'">Custom</button>
  </div>

  <!-- Custom date range inputs -->
  <div *ngIf="datePreset === 'custom'" class="lv-custom-date-row">
    <input type="date" [(ngModel)]="dateFrom" class="lv-input lv-date-input">
    <span class="lv-date-sep">to</span>
    <input type="date" [(ngModel)]="dateTo" class="lv-input lv-date-input">
    <button class="ico-btn lv-btn-primary" (click)="onCustomDateApply()"
            [disabled]="!dateFrom || !dateTo">APPLY</button>
  </div>

  <!-- Loading -->
  <div *ngIf="analyticsLoading" class="lv-center-msg" style="margin-top:20px;">
    <i class="fa fa-circle-o-notch fa-spin fa-2x" aria-hidden="true"></i>
    <p>Loading analytics&hellip;</p>
  </div>

  <!-- Error -->
  <div *ngIf="!analyticsLoading && analyticsError" class="lv-empty-state lv-warn" style="margin-top:20px;">
    <i class="fa fa-exclamation-triangle" aria-hidden="true"></i>
    <p>{{ analyticsError }}</p>
    <button class="ico-btn lv-btn-secondary" (click)="loadAnalytics()">RETRY</button>
  </div>

  <div *ngIf="!analyticsLoading && !analyticsError && analyticsData">

    <!-- AC1 — Headline metrics -->
    <div class="lv-metrics-grid" style="margin-top:20px;">
      <div class="lv-metric-card">
        <div class="lv-metric-value">{{ analyticsData.Summary.TotalCalls }}</div>
        <div class="lv-metric-label">Total Calls</div>
      </div>
      <div class="lv-metric-card lv-metric-green">
        <div class="lv-metric-value">{{ analyticsData.Summary.BookingsMade }}</div>
        <div class="lv-metric-label">Bookings via IVR</div>
      </div>
      <div class="lv-metric-card">
        <div class="lv-metric-value">{{ analyticsData.Summary.Cancellations }}</div>
        <div class="lv-metric-label">Cancellations via IVR</div>
      </div>
      <div class="lv-metric-card">
        <div class="lv-metric-value">{{ analyticsData.Summary.TransfersToStaff }}</div>
        <div class="lv-metric-label">Transfers to Staff</div>
      </div>
      <div class="lv-metric-card">
        <div class="lv-metric-value">
          {{ analyticsData.Summary.AvgDurationSecs != null
              ? (analyticsData.Summary.AvgDurationSecs | number:'1.0-0') + 's'
              : '—' }}
        </div>
        <div class="lv-metric-label">Avg Call Duration</div>
      </div>
      <!-- AC2 — Booking conversion rate -->
      <div class="lv-metric-card lv-metric-highlight">
        <div class="lv-metric-value">{{ analyticsData.Summary.BookingConversionRate }}%</div>
        <div class="lv-metric-label">Booking Conversion</div>
        <div class="lv-metric-sub">(of calls that searched for slots)</div>
      </div>
    </div>

    <!-- AC3 — Recent calls table -->
    <div class="heading" style="margin-top:24px;">RECENT CALLS</div>
    <div *ngIf="analyticsData.RecentCalls.length === 0" class="lv-muted">
      No calls in this date range.
    </div>
    <div *ngIf="analyticsData.RecentCalls.length > 0" class="lv-call-table-wrap">
      <table class="lv-call-table">
        <thead>
          <tr>
            <th>Date &amp; Time</th>
            <th>Duration</th>
            <th>Caller</th>
            <th>Outcome</th>
          </tr>
        </thead>
        <tbody>
          <tr *ngFor="let call of analyticsData.RecentCalls">
            <td>{{ call.EndedAt | date:'MMM d, h:mm a' }}</td>
            <td>{{ call.DurationSecs != null ? call.DurationSecs + 's' : '—' }}</td>
            <td class="lv-reg-mono">{{ call.CallerNumber }}</td>
            <td>
              <span class="lv-badge"
                [ngClass]="{
                  'lv-badge-active':   call.Outcome === 'Booking',
                  'lv-badge-inactive': call.Outcome === 'Unanswered',
                  'lv-badge-neutral':  call.Outcome === 'No Outcome'
                }">
                {{ call.Outcome }}
              </span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <!-- AC4 — Unanswered questions -->
    <div class="heading" style="margin-top:24px;">UNANSWERED QUESTIONS</div>
    <p class="lv-step-desc" style="margin-bottom:8px;">
      Topics the AI couldn't answer — use these to improve training.
    </p>
    <div *ngIf="analyticsData.UnansweredQuestions.length === 0" class="lv-muted">
      No unanswered questions in this date range.
    </div>
    <div *ngIf="analyticsData.UnansweredQuestions.length > 0" class="lv-unanswered-list">
      <div *ngFor="let q of analyticsData.UnansweredQuestions" class="lv-unanswered-row">
        <span class="lv-unanswered-text">{{ q.Question }}</span>
        <span class="lv-badge lv-badge-neutral lv-unanswered-count">{{ q.Frequency }}×</span>
      </div>
    </div>

  </div><!-- /analyticsData -->

</div><!-- /analytics view -->
```

---

## Current Flow (Annotated)

```
Angular looper-voice.component.ts
    │
    view = 'status'                   ← currently shown for configured clubs
    │   No "View Analytics" button    ← AC1–AC5 ❌
    │   No 'analytics' view state     ← AC1–AC5 ❌
    │
GolferWebAPI LooperVOiceModel.cs
    │   No 'analytics' action         ← AC1–AC5 ❌
    │   GF_IVR_CallLog does not exist ← Story 022 dependency
    │
Python LooperVoice admin_calls.py
    │   Has /admin/calls/stats         ← Internal only; not accessible from Angular
    │   Has /admin/calls               ← Internal only
    │   No unanswered questions query  ← AC4 ❌
    │   No booking_attempted field     ← AC2 ❌
```

**After all fixes:**

```
Angular: view = 'status'
    │   "VIEW CALL ANALYTICS" button
    │       ↓ openAnalytics() → view = 'analytics'
    │
    Date preset chips (today / this week / this month / custom)  ← AC5 ✅
    onPresetChange() or onCustomDateApply() → loadAnalytics()
    │
    POST /LooperVOiceIntegration/Settings { Action:"analytics", ClubId, CourseId, DateFrom, DateTo }
    │
    GolferWebAPI GetIvrAnalytics()
    │   SELECT COUNT, SUM(BookingMade), SUM(BookingAttempted),
    │          SUM(CancellationMade), SUM(TransferredToStaff),
    │          AVG(DurationSecs)
    │   FROM GF_IVR_CallLog WHERE ClubId + date range          ← AC1 ✅
    │   → BookingConversionRate = BookingsMade/BookingsAttempted ← AC2 ✅
    │   SELECT TOP 50 recent calls (masked CallerNumber)        ← AC3 ✅
    │   SELECT UnansweredQuestionText, COUNT(*) GROUP BY …      ← AC4 ✅
    │
    Angular renders:
    │   6 metric cards (total, bookings, cancellations, transfers, avg duration, conversion %)
    │   Recent calls table (date, duration, masked number, outcome badge)
    │   Unanswered questions list (question text + frequency count)
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `server/models/call_log.py` | Add `booking_attempted` Boolean column | AC2 |
| 2 | `server/alembic/versions/0016_add_call_outcome_columns.py` | Add `booking_attempted` to migration (extend Story 022 migration) | AC2 |
| 3 | `server/tools.py` — `handle_get_available_slots()` | Set `_call_session["booking_attempted"] = True` | AC2 |
| 4 | `server/bot.py` | Pass `booking_attempted` to `record_call_outcome()` | AC2 |
| 5 | `server/golfler_client.py` — `log_call_to_pos()` | Add `booking_attempted` to payload | AC2 |
| 6 | SQL Server migration (Story 022 table) | Add `BookingAttempted BIT NOT NULL DEFAULT 0` to `GF_IVR_CallLog` | AC2 |
| 7 | `PosApi/Controllers/IVRController.cs` (or `LooperVOiceModel.cs`) | Add `"analytics"` action → `GetIvrAnalytics()` method with 3 SQL queries | AC1, AC2, AC3, AC4 |
| 8 | `PosApi/Models/LooperVOiceModel.cs` — `SettingsRequest` | Add `DateFrom`, `DateTo`, `CourseId` fields | AC1 |
| 9 | `looper-voice.component.ts` | Add `analyticsData`, `datePreset`, `dateFrom`, `dateTo` properties + `openAnalytics()`, `loadAnalytics()`, `onPresetChange()`, `onCustomDateApply()`, `getDateRange()` methods | AC1–AC5 |
| 10 | `looper-voice.component.html` — status view | Add "VIEW CALL ANALYTICS" button | AC1 |
| 11 | `looper-voice.component.html` | Add `*ngIf="view === 'analytics'"` block with date presets, metric cards, call table, unanswered questions list | AC1–AC5 |
| 12 | `looper-voice.component.css` | Add styles: `.lv-metrics-grid`, `.lv-metric-card`, `.lv-date-presets`, `.lv-call-table`, `.lv-unanswered-list`, `.lv-chip-active`, `.lv-badge-neutral` | AC1–AC5 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Total calls, bookings, cancellations, transfers, avg duration for date range | ✅ After items 7–11 |
| AC2 | Booking conversion rate as % of booking-attempted calls | ✅ After items 1–6, 7, 11 |
| AC3 | Recent calls table: date/time, duration, masked caller, outcome | ✅ After items 7, 11 |
| AC4 | Unanswered questions grouped by frequency | ✅ After items 7, 11 |
| AC5 | Date range presets: today, this week, this month, custom | ✅ After items 9, 11 |

---

## Dependency Notes

- **Story 022 must be deployed first**: `GF_IVR_CallLog` must exist and be receiving data before this analytics view has anything to show.
- **Item 6** (adding `BookingAttempted` to `GF_IVR_CallLog`) should be merged into the Story 022 SQL migration so both columns land together.
- **Item 2** (extending migration 0016) should also be coordinated with Story 022 implementation to avoid a second migration solely for one boolean column.
- `transferred_to_staff` will always be `0` until staff transfer is implemented; the column exists and the metric card will show 0.
