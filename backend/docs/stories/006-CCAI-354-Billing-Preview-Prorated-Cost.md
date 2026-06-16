# Story 006 — CCAI-354: Billing Preview — Prorated Cost Before Activation

**Jira Epic:** [CCAI-337 — EPIC 1: IVR Provisioning & Setup](https://clubcaddie.atlassian.net/browse/CCAI-337)
**Jira Story:** [CCAI-354 — Billing Preview — Prorated Cost Before Activation](https://clubcaddie.atlassian.net/browse/CCAI-354)
**Type:** Story
**Priority:** P2 — Urgent
**Status:** To Do — No sub-tasks yet
**Branch:** TBD (recommend `feature/CCAI-354-billing-preview`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

After the admin picks a phone number, they must see a billing summary — monthly cost, what they'll pay today (prorated for remaining days in the month), and the next full billing date — before they click Confirm. No payment is taken at this step; it is pure calculation and display. The admin also selects which courses to enable during this step.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | POS calculates and returns: monthly cost, prorated charge for remaining days of current month, next full billing date | ❌ Missing |
| AC2 | Monthly cost and currency read from POS configuration — not hardcoded | ❌ Missing |
| AC3 | Prorated charge = (monthly cost ÷ days in current month) × days remaining, rounded to 2 decimal places | ❌ Missing (formula exists but not wired) |
| AC4 | Next billing date is always the 1st of the following month | ❌ Missing (function exists but not wired) |
| AC5 | No payment collected, no Twilio call at this step — pure calculation | ✅ Done |
| AC6 | Angular renders billing summary + course enable/disable list before admin confirms | ⚠️ Partial |

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | New `billingPreview` action + `ivr_monthly_cost` system setting |
| ASP.NET PosApi | `D:\project\golfler_asp_2` | Add `case "billingpreview"` to `Settings()` dispatcher |
| Angular Frontend | `D:\project\sgs-cts-angular` | Replace client-side stub with API call; render financial rows in template |

---

## What Is Already Built (and Just Not Wired)

Two module-level helper functions in `D:\LooperVoice\server\services\billing_service.py` already implement AC3 and AC4 exactly:

**`_calculate_proration(monthly_cost)` — lines 182–190:**
```python
def _calculate_proration(monthly_cost: float) -> float:
    today = datetime.utcnow()
    if today.month == 12:
        next_month = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month = today.replace(month=today.month + 1, day=1)
    days_in_month = (next_month - today.replace(day=1)).days
    days_remaining = (next_month - today).days
    return round((monthly_cost / days_in_month) * days_remaining, 2)
```

This is exactly AC3's formula: `(monthly_cost ÷ days_in_month) × days_remaining`, rounded to 2 decimal places.

**`_next_billing_date()` — lines 193–199:**
```python
def _next_billing_date() -> str:
    today = datetime.utcnow()
    if today.month == 12:
        next_bill = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_bill = today.replace(month=today.month + 1, day=1)
    return next_bill.strftime("%Y-%m-%d")
```

This is exactly AC4: always returns the 1st of the following month.

Neither function is wired to any HTTP endpoint yet.

---

## What Is Done

### AC5 — No Payment or Twilio Call ✅

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `proceedToBilling()` (lines 141–171)

`proceedToBilling()` calls only `looperVoiceService.getClubCourses(clubId)` to populate the course checkbox list. It makes no Twilio or Stripe call. The billing numbers are currently stubbed client-side (hardcoded), so AC5 is satisfied by the current implementation and will remain satisfied after the fix is applied, since the new `billingPreview` action on Python will also perform no Twilio or Stripe operations.

---

### AC6 (Partial) — Course List Rendered, Financial Summary Missing

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.html` lines 305–323

The course enable/disable checklist is fully implemented — the `availableCourses` array is rendered as checkboxes, each wired to `toggleEnableCourse()`, with "(this course)" tag for the current course. This part of AC6 is done.

What is NOT in the template: monthly cost, prorated charge, and next billing date rows. The billing card block (lines 298–303) only renders the "Phone Number" row:

```html
<div class="lv-billing-card">
  <div class="lv-billing-row">
    <span class="lv-billing-label">Phone Number</span>
    <span class="lv-billing-value lv-phone">{{ billingPreview.FriendlyNumber }}</span>
  </div>
  <!-- MonthlyCost, ProratedCharge, NextBillingDate missing here -->
</div>
```

`billingPreview.MonthlyCost`, `billingPreview.ProratedCharge`, and `billingPreview.NextBillingDate` are properties in the component but are never rendered in the HTML.

---

## What Is Missing

### Gap 1 — AC2: Monthly Cost Hardcoded in Two Places

**File 1:** `D:\LooperVoice\server\routers\ivr_provision.py` line 45:
```python
MONTHLY_COST = 29.00   # ← hardcoded module constant
```

**File 2:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` lines 159, 168:
```typescript
MonthlyCost: 29.00,    // ← hardcoded in proceedToBilling()
// also:
this.billingPreview = { FriendlyNumber: ..., MonthlyCost: 29.00 };
```

The `system_settings` table (PostgreSQL) is already in production and used for Twilio credentials. Adding `ivr_monthly_cost` and `ivr_currency` keys there satisfies AC2 — the cost becomes admin-configurable without a code deploy.

---

### Gap 2 — AC1, AC3, AC4: No Billing Preview Endpoint

There is no `billingPreview` action anywhere in the call chain. The Angular component builds the preview entirely client-side from hardcoded values:

```typescript
this.billingPreview = {
  FriendlyNumber: this.selectedNumberFriendly || this.selectedNumber,
  MonthlyCost: 29.00,               // hardcoded
  ProratedDaysRemaining: null,      // never calculated
  ProratedCharge: 0,                // never calculated
  NextBillingDate: 'First of next month',  // hardcoded string, not a real date
};
```

The ASP.NET `Settings()` dispatcher has no `case "billingpreview"`. The Python `provision_settings()` has no matching action branch.

---

## Implementation Plan

### Step 1 — Python: Add `ivr_monthly_cost` to `system_settings` (new Alembic migration)

**New file:** `server/alembic/versions/0016_seed_ivr_billing_settings.py`

```python
"""Seed ivr_monthly_cost and ivr_currency into system_settings

Revision ID: 0016
Revises: 0015
"""
from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

def upgrade():
    op.execute(
        "INSERT INTO system_settings (key, value) VALUES ('ivr_monthly_cost', '29.00') "
        "ON CONFLICT (key) DO NOTHING"
    )
    op.execute(
        "INSERT INTO system_settings (key, value) VALUES ('ivr_currency', 'USD') "
        "ON CONFLICT (key) DO NOTHING"
    )

def downgrade():
    op.execute("DELETE FROM system_settings WHERE key IN ('ivr_monthly_cost', 'ivr_currency')")
```

---

### Step 2 — Python: Add `billingPreview` action to `ivr_provision.py`

**File:** `D:\LooperVoice\server\routers\ivr_provision.py`

Add a new branch in `provision_settings()` after the `searchnumbers` block:

```python
# ── billingPreview ────────────────────────────────────────────────────────
if action == "billingpreview":
    # Read monthly cost from system_settings (falls back to module constant)
    result = await db.execute(select(SystemSetting))
    smap = {r.key: r.value.strip() for r in result.scalars()}
    try:
        monthly_cost = float(smap.get("ivr_monthly_cost") or MONTHLY_COST)
    except (ValueError, TypeError):
        monthly_cost = MONTHLY_COST
    currency = smap.get("ivr_currency") or "USD"

    prorated_charge = _calculate_proration(monthly_cost)
    next_billing_date = _next_billing_date()

    # days_remaining for display in Angular
    from datetime import datetime
    today = datetime.utcnow()
    if today.month == 12:
        next_month = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month = today.replace(month=today.month + 1, day=1)
    days_remaining = (next_month - today).days
    days_in_month = (next_month - today.replace(day=1)).days

    return _ok({
        "MonthlyCost": monthly_cost,
        "Currency": currency,
        "ProratedCharge": prorated_charge,
        "ProratedDaysRemaining": days_remaining,
        "DaysInMonth": days_in_month,
        "NextBillingDate": next_billing_date,
    })
```

Import `_calculate_proration` and `_next_billing_date` from `services.billing_service`:

```python
from services.billing_service import _calculate_proration, _next_billing_date
```

No Twilio call, no Stripe call — pure date arithmetic and a DB read. AC5 remains satisfied.

---

### Step 3 — ASP.NET: Add `billingpreview` case to Settings dispatcher

**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` — `Settings()` dispatcher (~line 678)

Add after `case "searchnumbers"`:

```csharp
// Angular → POS → Python (date arithmetic only, no Twilio/Stripe)
case "billingpreview":
    return CallPythonSettings(new
    {
        Action = "billingPreview",
        ClubId = req.ClubId,
        Env = req.EnvName,
    });
```

The `SettingsRequest` model already has all required fields — no schema change needed.

---

### Step 4 — Angular: Replace Client-Side Stub with API Call

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts` — `proceedToBilling()` (lines 141–171)

**Current:**
```typescript
proceedToBilling() {
  // ...
  this.looperVoiceService.getClubCourses(this.clubId).subscribe(
    res => {
      this.loadingBilling = false;
      this.availableCourses = (res.Record && res.Record.courses) || [];
      this.billingPreview = {
        FriendlyNumber: this.selectedNumberFriendly || this.selectedNumber,
        MonthlyCost: 29.00,                    // ← hardcoded
        ProratedDaysRemaining: null,           // ← never calculated
        ProratedCharge: 0,                     // ← never calculated
        NextBillingDate: 'First of next month', // ← hardcoded string
      };
    },
    ...
  );
}
```

**Fix — call billing preview API in parallel with course list:**

```typescript
import { forkJoin } from 'rxjs';

proceedToBilling() {
  if (!this.selectedNumber) {
    Swal('Select a number', 'Please select a phone number to continue.', 'warning');
    return;
  }
  this.selectedEnableCourseIds = [];
  this.availableCourses = [];
  this.billingPreview = null;
  this.loadingBilling = true;
  this.view = 'billing';

  forkJoin({
    courses: this.looperVoiceService.getClubCourses(this.clubId),
    billing: this.looperVoiceService.settings('billingPreview', { ClubId: this.clubId }),
  }).subscribe(
    ({ courses, billing }) => {
      this.loadingBilling = false;
      this.availableCourses = (courses.Record && courses.Record.courses) || [];
      const b = (billing && billing.Record) || {};
      this.billingPreview = {
        FriendlyNumber: this.selectedNumberFriendly || this.selectedNumber,
        MonthlyCost: b.MonthlyCost || 29.00,
        Currency: b.Currency || 'USD',
        ProratedCharge: b.ProratedCharge ?? 0,
        ProratedDaysRemaining: b.ProratedDaysRemaining ?? null,
        DaysInMonth: b.DaysInMonth ?? null,
        NextBillingDate: b.NextBillingDate || 'First of next month',
      };
    },
    () => {
      this.loadingBilling = false;
      this.availableCourses = [];
      this.billingPreview = {
        FriendlyNumber: this.selectedNumberFriendly || this.selectedNumber,
        MonthlyCost: 29.00,
        Currency: 'USD',
        ProratedCharge: 0,
        ProratedDaysRemaining: null,
        NextBillingDate: 'First of next month',
      };
    }
  );
}
```

`forkJoin` runs both calls in parallel and resolves when both complete. If the billing API fails, the fallback still shows the hardcoded preview so the admin can continue.

---

### Step 5 — Angular Template: Add Financial Rows to Billing Card

**File:** `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.html` — billing card block (lines 298–303)

**Current (only phone number row):**
```html
<div class="lv-billing-card">
  <div class="lv-billing-row">
    <span class="lv-billing-label">Phone Number</span>
    <span class="lv-billing-value lv-phone">{{ billingPreview.FriendlyNumber }}</span>
  </div>
</div>
```

**Fix — add monthly cost, prorated charge, next billing date:**
```html
<div class="lv-billing-card">
  <div class="lv-billing-row">
    <span class="lv-billing-label">Phone Number</span>
    <span class="lv-billing-value lv-phone">{{ billingPreview.FriendlyNumber }}</span>
  </div>
  <div class="lv-billing-row">
    <span class="lv-billing-label">Monthly Rate</span>
    <span class="lv-billing-value">
      {{ billingPreview.Currency === 'USD' ? '$' : '' }}{{ billingPreview.MonthlyCost | number:'1.2-2' }}/mo
    </span>
  </div>
  <div class="lv-billing-row lv-billing-divider">
    <span class="lv-billing-label">
      Due Today
      <small *ngIf="billingPreview.ProratedDaysRemaining">
        {{ billingPreview.ProratedDaysRemaining }} days remaining in month
      </small>
    </span>
    <span class="lv-billing-value lv-billing-total">
      {{ billingPreview.Currency === 'USD' ? '$' : '' }}{{ billingPreview.ProratedCharge | number:'1.2-2' }}
    </span>
  </div>
  <div class="lv-billing-row">
    <span class="lv-billing-label">Next Full Billing Date</span>
    <span class="lv-billing-value">{{ billingPreview.NextBillingDate }}</span>
  </div>
</div>
```

The CSS classes `lv-billing-card`, `lv-billing-row`, `lv-billing-label`, `lv-billing-value`, `lv-billing-divider`, and `lv-billing-total` are all already defined in `looper-voice.component.css` (lines 238–267). No new CSS needed.

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | New `alembic/versions/0016_seed_ivr_billing_settings.py` | Seed `ivr_monthly_cost = 29.00` and `ivr_currency = USD` into `system_settings` | AC2 |
| 2 | `ivr_provision.py` | Import `_calculate_proration`, `_next_billing_date` from `billing_service` | AC3, AC4 |
| 3 | `ivr_provision.py` — `provision_settings()` | Add `billingpreview` action branch; read cost from DB, return calculated preview | AC1, AC2, AC3, AC4 |
| 4 | `LooperVOiceModel.cs` — `Settings()` dispatcher | Add `case "billingpreview"` → pass through to Python | AC1 |
| 5 | `looper-voice.component.ts` — `proceedToBilling()` | Replace hardcoded stub with `forkJoin` (courses + billingPreview API) | AC1, AC2, AC3, AC4 |
| 6 | `looper-voice.component.html` — billing card | Add Monthly Rate, Due Today (prorated), Next Full Billing Date rows | AC6 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | POS returns monthly cost, prorated charge, next billing date | ✅ After Steps 3–5 |
| AC2 | Monthly cost read from `system_settings`, not hardcoded | ✅ After Steps 1–3 |
| AC3 | Proration = (cost ÷ days\_in\_month) × days\_remaining, rounded 2dp | ✅ `_calculate_proration()` already correct — wired in Step 3 |
| AC4 | Next billing date = 1st of following month | ✅ `_next_billing_date()` already correct — wired in Step 3 |
| AC5 | No payment or Twilio call at this step | ✅ Already done; new endpoint is pure arithmetic |
| AC6 | Angular shows billing summary + course enable list | ✅ After Step 6 (course list already done) |
