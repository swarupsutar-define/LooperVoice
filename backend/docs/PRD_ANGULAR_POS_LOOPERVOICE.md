# PRD: LooperVoice IVR Integration — Angular POS Application
## Product Requirements Document

**Version:** 1.0  
**Date:** 2026-05-14  
**Author:** LooperVoice Product Team  
**Status:** Ready for Development  
**Audience:** Frontend Engineers (Angular), QA, Product  

---

## Table of Contents

1. [Overview](#1-overview)
2. [Goals & Non-Goals](#2-goals--non-goals)
3. [User Stories](#3-user-stories)
4. [Feature Requirements](#4-feature-requirements)
5. [UX & Screen Specifications](#5-ux--screen-specifications)
6. [API Contract — LooperVoice Backend](#6-api-contract--loopervoice-backend)
7. [Angular Technical Specification](#7-angular-technical-specification)
8. [State Management](#8-state-management)
9. [Error Handling & Validation](#9-error-handling--validation)
10. [Non-Functional Requirements](#10-non-functional-requirements)
11. [Acceptance Criteria](#11-acceptance-criteria)
12. [Out of Scope](#12-out-of-scope)

---

## 1. Overview

### Problem

Golf club admins managing multiple courses currently have no way to activate an AI-powered IVR phone line for a specific course directly from their POS. Setting up a phone number for a course requires manual Twilio configuration, which is too technical for a club admin.

### Solution

Add a **LooperVoice IVR** feature section inside the existing Angular POS application. The club admin can activate an AI-powered IVR phone number for any course in a few clicks. The Angular app calls the LooperVoice backend API, which handles all Twilio number provisioning automatically.

### Outcome

A club admin can go from "no IVR" to "dedicated AI phone line live for Course X" in under 2 minutes, entirely from within the POS they already use.

---

## 2. Goals & Non-Goals

### Goals

- Club admin can view all courses with their LooperVoice IVR status on one screen
- Club admin can activate IVR for a course via a guided 4-step wizard
- Club admin can view the assigned phone number after activation
- Club admin can deactivate IVR for a course
- Club admin can see per-course call counts and link to call logs
- Billing confirmation is shown before any charge

### Non-Goals

- The Angular app does **not** call Twilio APIs directly — all Twilio interactions go through LooperVoice backend
- The Angular app does **not** handle Stripe payment method entry — this is handled by LooperVoice's hosted billing page (redirected via URL)
- The Angular app does **not** manage IVR call flows, prompts, or bot configuration
- Building a new auth system — use the existing POS JWT token

---

## 3. User Stories

| ID | As a... | I want to... | So that... |
|---|---|---|---|
| US-01 | Club Admin | See all my courses and their IVR status in one place | I know which courses have LooperVoice active |
| US-02 | Club Admin | Activate LooperVoice IVR for a specific course | Golfers can call that course's dedicated AI number |
| US-03 | Club Admin | Choose a local phone number for my course | The number matches the course's area |
| US-04 | Club Admin | See the billing impact before I confirm | I know exactly what I'll be charged |
| US-05 | Club Admin | Copy the assigned IVR number | I can share it on the course website or scorecards |
| US-06 | Club Admin | Deactivate IVR for a course | I can stop the service if no longer needed |
| US-07 | Club Admin | See how many calls each active IVR received | I can measure usage |
| US-08 | Club Admin | Get clear error messages when something fails | I understand what went wrong and what to do next |

---

## 4. Feature Requirements

### FR-01: Course IVR Status Overview

- The POS must show a list of all courses belonging to the logged-in club
- For each course, show: course name, IVR status (Active / Inactive), IVR phone number (if active), call count last 30 days (if active)
- An **Enable** button appears for inactive courses
- A **Manage** button appears for active courses
- Data must refresh automatically after activation or deactivation

### FR-02: Billing Guard

- If the club has no payment method on file with LooperVoice, clicking **Enable** must redirect the admin to the LooperVoice billing setup page before proceeding
- After billing setup, the admin is returned to the POS and can continue activation
- The billing redirect URL is returned by the LooperVoice API

### FR-03: IVR Activation Wizard

The activation flow is a 4-step wizard:

| Step | Name | Purpose |
|---|---|---|
| 1 | Confirm Course Details | Confirm course name, location, area code |
| 2 | Choose Phone Number | Show 5 available local numbers fetched from LooperVoice |
| 3 | Billing Confirmation | Show cost, proration, card on file |
| 4 | Success | Show the activated number with copy and test buttons |

- Admin can navigate Back on steps 2 and 3
- Admin cannot skip steps
- Step 2 has a "Refresh Options" button to fetch a new list of numbers
- Step 3 shows: monthly cost, prorated first charge, card last 4 digits
- On Step 4, the wizard is complete — the course list updates in the background

### FR-04: Active IVR Management Panel

When admin clicks **Manage** on an active course:
- Show the assigned phone number in large text
- **Copy Number** button — copies to clipboard, shows "Copied!" toast
- **Test Call** button — dials the number (tel: link on mobile, no-op on desktop with tooltip)
- **Call Logs** link — navigates to call logs page (separate feature, out of scope here — link placeholder is sufficient)
- **Deactivate IVR** button — opens a confirmation modal before deactivating

### FR-05: Deactivation Confirmation Modal

- Shows: "Are you sure? IVR will be deactivated for [Course Name]. Your subscription ends on [next billing date]. The phone number will be released."
- Two buttons: **Cancel** and **Deactivate**
- On confirm: calls deactivate API, updates course list, shows success toast

### FR-06: Error States

- If number fetch fails: show inline error with retry button
- If activation API fails (number taken): show error and auto-return to Step 2 with refreshed number list
- If activation API fails (payment): show error with link to update billing
- If deactivation fails: show error toast, keep IVR in active state

---

## 5. UX & Screen Specifications

### 5.1 Screen: Course IVR Overview Page

**Route:** `/settings/loopervoice`  
**Access:** Club Admin role only

```
┌───────────────────────────────────────────────────────────────┐
│  LooperVoice IVR                                    [? Help]  │
│  Manage AI-powered phone lines for your courses               │
├───────────────────────────────────────────────────────────────┤
│  Course               Status        IVR Number    Calls(30d)  │
├───────────────────────────────────────────────────────────────┤
│  North Course         ● Active     (910)555-0217    142       │
│                                    [Manage ▾]                 │
├───────────────────────────────────────────────────────────────┤
│  Championship Course  ● Active     (910)555-0101     89       │
│                                    [Manage ▾]                 │
├───────────────────────────────────────────────────────────────┤
│  South Course         ○ Inactive   —                —         │
│                                    [Enable IVR]               │
└───────────────────────────────────────────────────────────────┘

Monthly spend: $58.00 (2 active courses)
```

**Behavior:**
- Page loads with a skeleton loader while fetching course IVR statuses
- Active rows have a green left border
- Inactive rows have a grey left border
- Clicking **Manage ▾** opens an inline expansion panel (not a new page)

---

### 5.2 Inline Expansion — Active Course Manage Panel

```
│  North Course         ● Active     (910)555-0217    142       │
│  ──────────────────────────────────────────────────────────── │
│                                                                │
│    IVR Number:   (910) 555-0217    [ Copy ]  [ Test Call ]    │
│                                                                │
│    Status:       Active since May 1, 2026                     │
│    Plan:         LooperVoice Standard — $29.00/month          │
│                                                                │
│    [ View Call Logs → ]                                       │
│                                                                │
│    [ Deactivate IVR ]  ← danger button, right-aligned         │
│                                                                │
```

---

### 5.3 Wizard — Step 1: Confirm Course Details

```
┌───────────────────────────────────────────────────────────────┐
│  Activate LooperVoice IVR          Step 1 of 4  ● ○ ○ ○      │
│                                                               │
│  Course:    South Course                                      │
│  Location:  Pinehurst, NC  28374                             │
│  Area Code: [ 910 ]  ← editable, pre-filled from course data │
│                                                               │
│  What you'll get:                                             │
│  ✓ Dedicated local phone number for this course              │
│  ✓ AI answers tee time and availability questions            │
│  ✓ 24/7 automated — no staff needed                          │
│                                                               │
│                            [ Cancel ]  [ Next: Choose Number ]│
└───────────────────────────────────────────────────────────────┘
```

**Validation:**
- Area code must be 3 digits
- Area code is editable in case admin wants a different region

---

### 5.4 Wizard — Step 2: Choose Phone Number

```
┌───────────────────────────────────────────────────────────────┐
│  Activate LooperVoice IVR          Step 2 of 4  ● ● ○ ○      │
│                                                               │
│  Available local numbers near Pinehurst, NC (910):           │
│                                                               │
│  ○  (910) 555-0101  — Pinehurst, NC                          │
│  ○  (910) 555-0142  — Pinehurst, NC                          │
│  ○  (910) 555-0188  — Aberdeen, NC                           │
│  ●  (910) 555-0205  — Southern Pines, NC   ← selected        │
│  ○  (910) 555-0217  — Pinehurst, NC                          │
│                                                               │
│  [ ↻ Refresh Options ]                                        │
│                                                               │
│  [ ← Back ]                         [ Next: Confirm Billing ] │
└───────────────────────────────────────────────────────────────┘
```

**Behavior:**
- Numbers fetched via API when entering this step (loading spinner while fetching)
- Refresh button re-fetches a new set of 5 numbers
- At least one number must be selected to proceed
- If 0 numbers returned: show "No numbers available in area code 910. Try a nearby area code." with area code edit link back to Step 1

---

### 5.5 Wizard — Step 3: Billing Confirmation

```
┌───────────────────────────────────────────────────────────────┐
│  Activate LooperVoice IVR          Step 3 of 4  ● ● ● ○      │
│                                                               │
│  Summary                                                      │
│  ─────────────────────────────────────────────               │
│  Course:         South Course                                 │
│  IVR Number:     (910) 555-0205                              │
│  Plan:           LooperVoice Standard                        │
│  Monthly cost:   $29.00                                       │
│                                                               │
│  First charge:   $14.50  (prorated — 15 days remaining)      │
│  Charged to:     Visa ending 4242                            │
│                                                               │
│  Future billing: $29.00 on the 1st of each month            │
│                                                               │
│  [ ← Back ]                              [ Activate IVR  → ] │
└───────────────────────────────────────────────────────────────┘
```

**Behavior:**
- "Activate IVR" button shows a spinner while API call is in progress
- Button is disabled while loading to prevent double-submit
- Prorated amount is calculated by LooperVoice API and shown as-is

---

### 5.6 Wizard — Step 4: Success

```
┌───────────────────────────────────────────────────────────────┐
│  Activate LooperVoice IVR          Step 4 of 4  ● ● ● ●      │
│                                                               │
│              ✓  IVR is now active                             │
│                                                               │
│              South Course                                     │
│         ┌─────────────────────────┐                          │
│         │   (910) 555-0205        │                          │
│         └─────────────────────────┘                          │
│              [ Copy Number ]                                  │
│                                                               │
│  Share this number with your golfers — calls are answered     │
│  automatically by LooperVoice AI.                            │
│                                                               │
│                             [ Done — Go to Dashboard ]        │
└───────────────────────────────────────────────────────────────┘
```

---

### 5.7 Deactivation Confirmation Modal

```
┌───────────────────────────────────────┐
│  Deactivate IVR — South Course        │
│                                       │
│  This will:                           │
│  • Stop all calls to (910) 555-0205   │
│  • Release the phone number           │
│  • End your $29/month subscription    │
│                                       │
│  Your service continues until         │
│  June 1, 2026 (already paid).         │
│                                       │
│  [ Cancel ]      [ Yes, Deactivate ]  │
└───────────────────────────────────────┘
```

---

## 6. API Contract — LooperVoice Backend

The Angular app communicates with the LooperVoice backend over HTTPS REST. All requests include the POS JWT token, which LooperVoice validates.

### Base URL
```
https://api.loopervoice.com/v1
```

### Auth Header (all requests)
```
Authorization: Bearer <pos_jwt_token>
```

---

### 6.1 `GET /api/clubs/{club_id}/courses`

Fetch all courses with IVR status for the overview page.

**Response:**
```json
{
  "courses": [
    {
      "id": "uuid-course-a",
      "name": "North Course",
      "city": "Pinehurst",
      "state": "NC",
      "area_code": "910",
      "ivr_enabled": true,
      "ivr": {
        "phone_number": "+19105550217",
        "friendly_number": "(910) 555-0217",
        "status": "active",
        "activated_at": "2026-05-01T10:00:00Z",
        "calls_last_30_days": 142,
        "monthly_cost": 29.00,
        "next_billing_date": "2026-06-01"
      }
    },
    {
      "id": "uuid-course-c",
      "name": "South Course",
      "city": "Pinehurst",
      "state": "NC",
      "area_code": "910",
      "ivr_enabled": false,
      "ivr": null
    }
  ],
  "billing": {
    "has_payment_method": true,
    "card_last4": "4242",
    "card_brand": "visa",
    "billing_setup_url": null
  }
}
```

---

### 6.2 `GET /api/courses/{course_id}/ivr/available-numbers`

Fetch available phone numbers for Step 2 of the wizard.

**Query params:** `area_code` (3-digit string)

**Response:**
```json
{
  "area_code": "910",
  "numbers": [
    { "phone_number": "+19105550101", "friendly_number": "(910) 555-0101", "locality": "Pinehurst", "region": "NC" },
    { "phone_number": "+19105550142", "friendly_number": "(910) 555-0142", "locality": "Pinehurst", "region": "NC" },
    { "phone_number": "+19105550188", "friendly_number": "(910) 555-0188", "locality": "Aberdeen",  "region": "NC" },
    { "phone_number": "+19105550205", "friendly_number": "(910) 555-0205", "locality": "Southern Pines", "region": "NC" },
    { "phone_number": "+19105550217", "friendly_number": "(910) 555-0217", "locality": "Pinehurst", "region": "NC" }
  ]
}
```

**Error — no numbers available:**
```json
{
  "error": "no_numbers_available",
  "message": "No local numbers available in area code 910.",
  "suggested_area_codes": ["919", "984"]
}
```

---

### 6.3 `GET /api/courses/{course_id}/ivr/billing-preview`

Fetch billing preview for Step 3. Called when entering Step 3.

**Request body:**
```json
{ "phone_number": "+19105550205" }
```

**Response:**
```json
{
  "phone_number": "+19105550205",
  "friendly_number": "(910) 555-0205",
  "monthly_cost": 29.00,
  "prorated_charge": 14.50,
  "prorated_days_remaining": 15,
  "card_last4": "4242",
  "card_brand": "visa",
  "next_billing_date": "2026-06-01"
}
```

---

### 6.4 `POST /api/courses/{course_id}/ivr/activate`

Submit activation — Step 3 confirm button.

**Request body:**
```json
{
  "phone_number": "+19105550205",
  "confirmed_billing": true
}
```

**Success Response (200):**
```json
{
  "status": "active",
  "phone_number": "+19105550205",
  "friendly_number": "(910) 555-0205",
  "activated_at": "2026-05-14T10:35:00Z",
  "monthly_cost": 29.00,
  "prorated_charge": 14.50
}
```

**Error Responses:**

| HTTP Code | Error Code | Meaning | Angular action |
|---|---|---|---|
| 409 | `already_active` | Course already has active IVR | Show error, close wizard |
| 402 | `payment_required` | No payment method or charge failed | Show error + billing link |
| 503 | `number_taken` | Number was taken by another buyer | Return to Step 2 with fresh number list |
| 500 | `provision_failed` | Twilio error | Show generic error, offer retry |

---

### 6.5 `DELETE /api/courses/{course_id}/ivr/deactivate`

Deactivate IVR for a course.

**Response (200):**
```json
{
  "status": "released",
  "message": "IVR deactivated. Subscription ends June 1, 2026.",
  "service_end_date": "2026-06-01"
}
```

---

## 7. Angular Technical Specification

### 7.1 Module Structure

```
loopervoice/
├── loopervoice.module.ts
├── loopervoice-routing.module.ts
│
├── services/
│   ├── loopervoice-api.service.ts       # All HTTP calls to LooperVoice backend
│   └── loopervoice-state.service.ts     # BehaviorSubject-based state
│
├── components/
│   ├── ivr-overview/
│   │   ├── ivr-overview.component.ts    # Main course list page
│   │   ├── ivr-overview.component.html
│   │   └── ivr-overview.component.scss
│   │
│   ├── ivr-course-row/
│   │   ├── ivr-course-row.component.ts  # Single row with expand panel
│   │   ├── ivr-course-row.component.html
│   │   └── ivr-course-row.component.scss
│   │
│   ├── ivr-activate-wizard/
│   │   ├── ivr-activate-wizard.component.ts   # Wizard container
│   │   ├── step-1-confirm/
│   │   ├── step-2-number/
│   │   ├── step-3-billing/
│   │   └── step-4-success/
│   │
│   └── ivr-deactivate-modal/
│       ├── ivr-deactivate-modal.component.ts
│       └── ivr-deactivate-modal.component.html
│
└── models/
    ├── course-ivr.model.ts              # TypeScript interfaces
    └── available-number.model.ts
```

---

### 7.2 TypeScript Models

```typescript
// models/course-ivr.model.ts

export interface CourseIvr {
  phone_number: string;
  friendly_number: string;
  status: 'active' | 'released';
  activated_at: string;
  calls_last_30_days: number;
  monthly_cost: number;
  next_billing_date: string;
}

export interface Course {
  id: string;
  name: string;
  city: string;
  state: string;
  area_code: string;
  ivr_enabled: boolean;
  ivr: CourseIvr | null;
}

export interface AvailableNumber {
  phone_number: string;       // E.164: "+19105550101"
  friendly_number: string;    // Display: "(910) 555-0101"
  locality: string;
  region: string;
}

export interface BillingPreview {
  phone_number: string;
  friendly_number: string;
  monthly_cost: number;
  prorated_charge: number;
  prorated_days_remaining: number;
  card_last4: string;
  card_brand: string;
  next_billing_date: string;
}

export interface ActivateResponse {
  status: string;
  phone_number: string;
  friendly_number: string;
  activated_at: string;
  monthly_cost: number;
  prorated_charge: number;
}

export interface WizardState {
  course: Course;
  selectedAreaCode: string;
  selectedNumber: AvailableNumber | null;
  billingPreview: BillingPreview | null;
  activateResult: ActivateResponse | null;
}
```

---

### 7.3 API Service

```typescript
// services/loopervoice-api.service.ts

import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '@env/environment';
import { Course, AvailableNumber, BillingPreview, ActivateResponse } from '../models/course-ivr.model';

@Injectable({ providedIn: 'root' })
export class LoopervoiceApiService {

  private base = environment.loopervoiceApiUrl;  // https://api.loopervoice.com/v1

  constructor(private http: HttpClient) {}

  getCourses(clubId: string): Observable<{ courses: Course[] }> {
    return this.http.get<{ courses: Course[] }>(`${this.base}/api/clubs/${clubId}/courses`);
  }

  getAvailableNumbers(courseId: string, areaCode: string): Observable<{ numbers: AvailableNumber[] }> {
    const params = new HttpParams().set('area_code', areaCode);
    return this.http.get<{ numbers: AvailableNumber[] }>(
      `${this.base}/api/courses/${courseId}/ivr/available-numbers`, { params }
    );
  }

  getBillingPreview(courseId: string, phoneNumber: string): Observable<BillingPreview> {
    return this.http.post<BillingPreview>(
      `${this.base}/api/courses/${courseId}/ivr/billing-preview`,
      { phone_number: phoneNumber }
    );
  }

  activateIvr(courseId: string, phoneNumber: string): Observable<ActivateResponse> {
    return this.http.post<ActivateResponse>(
      `${this.base}/api/courses/${courseId}/ivr/activate`,
      { phone_number: phoneNumber, confirmed_billing: true }
    );
  }

  deactivateIvr(courseId: string): Observable<{ status: string; service_end_date: string }> {
    return this.http.delete<{ status: string; service_end_date: string }>(
      `${this.base}/api/courses/${courseId}/ivr/deactivate`
    );
  }
}
```

---

### 7.4 Wizard Component — Step Navigation

```typescript
// ivr-activate-wizard.component.ts

export type WizardStep = 1 | 2 | 3 | 4;

@Component({ ... })
export class IvrActivateWizardComponent {

  @Input() course!: Course;
  @Output() wizardComplete = new EventEmitter<ActivateResponse>();
  @Output() wizardCancelled = new EventEmitter<void>();

  currentStep: WizardStep = 1;
  wizardState: WizardState = {
    course: this.course,
    selectedAreaCode: this.course.area_code,
    selectedNumber: null,
    billingPreview: null,
    activateResult: null
  };

  goToStep(step: WizardStep): void {
    this.currentStep = step;
  }

  onStep1Next(areaCode: string): void {
    this.wizardState.selectedAreaCode = areaCode;
    this.goToStep(2);
  }

  onStep2Next(number: AvailableNumber): void {
    this.wizardState.selectedNumber = number;
    this.goToStep(3);
  }

  onStep3Confirmed(result: ActivateResponse): void {
    this.wizardState.activateResult = result;
    this.goToStep(4);
  }

  onStep2NumberTaken(): void {
    // 503 from activate — return to step 2 with refreshed list
    this.goToStep(2);
  }
}
```

---

### 7.5 Routing

```typescript
// loopervoice-routing.module.ts

const routes: Routes = [
  {
    path: 'settings/loopervoice',
    component: IvrOverviewComponent,
    canActivate: [AuthGuard, ClubAdminGuard]
  }
];
```

---

### 7.6 Environment Config

```typescript
// environments/environment.ts
export const environment = {
  production: false,
  loopervoiceApiUrl: 'https://api-staging.loopervoice.com/v1'
};

// environments/environment.prod.ts
export const environment = {
  production: true,
  loopervoiceApiUrl: 'https://api.loopervoice.com/v1'
};
```

---

## 8. State Management

Use **BehaviorSubject** in a service (no NgRx needed for this feature scope).

```typescript
// services/loopervoice-state.service.ts

@Injectable({ providedIn: 'root' })
export class LoopervoiceStateService {

  private coursesSubject = new BehaviorSubject<Course[]>([]);
  courses$ = this.coursesSubject.asObservable();

  private loadingSubject = new BehaviorSubject<boolean>(false);
  loading$ = this.loadingSubject.asObservable();

  constructor(private api: LoopervoiceApiService) {}

  loadCourses(clubId: string): void {
    this.loadingSubject.next(true);
    this.api.getCourses(clubId).subscribe({
      next: (res) => {
        this.coursesSubject.next(res.courses);
        this.loadingSubject.next(false);
      },
      error: () => this.loadingSubject.next(false)
    });
  }

  updateCourseAfterActivation(courseId: string, result: ActivateResponse): void {
    const updated = this.coursesSubject.value.map(c =>
      c.id === courseId
        ? { ...c, ivr_enabled: true, ivr: { ...result, calls_last_30_days: 0, next_billing_date: result.activated_at } }
        : c
    );
    this.coursesSubject.next(updated);
  }

  updateCourseAfterDeactivation(courseId: string): void {
    const updated = this.coursesSubject.value.map(c =>
      c.id === courseId ? { ...c, ivr_enabled: false, ivr: null } : c
    );
    this.coursesSubject.next(updated);
  }
}
```

---

## 9. Error Handling & Validation

### 9.1 API Error Map

| Scenario | HTTP | Error Code | UI Behavior |
|---|---|---|---|
| No numbers in area code | 200 | `no_numbers_available` | Show message + suggested area codes on Step 2 |
| Number taken mid-wizard | 503 | `number_taken` | Toast "That number was just taken", auto-return to Step 2 |
| Payment method missing | 402 | `payment_required` | Show modal with "Set Up Billing" button → open billing_setup_url |
| Charge failed | 402 | `charge_failed` | Show "Payment declined. Please update your billing details." |
| Already active | 409 | `already_active` | Close wizard, refresh course list |
| Network timeout | — | — | Toast "Connection error. Please try again." with retry |
| Deactivation failed | 500 | — | Toast error, keep course as active |

### 9.2 Form Validation

| Field | Rule |
|---|---|
| Area code (Step 1) | Required, exactly 3 digits, numeric only |
| Number selection (Step 2) | Required — one must be selected |
| Activate button (Step 3) | Disabled while API call in progress |

### 9.3 Toast Notifications

Use the existing POS toast service. Messages:

| Event | Type | Message |
|---|---|---|
| IVR Activated | Success | "IVR activated for [Course Name]. Number: (910) 555-0205" |
| Number Copied | Info | "Phone number copied to clipboard" |
| IVR Deactivated | Success | "IVR deactivated for [Course Name]" |
| Number taken | Warning | "That number was just taken. Please choose another." |
| API error | Error | "Something went wrong. Please try again." |

---

## 10. Non-Functional Requirements

| Requirement | Target |
|---|---|
| Page initial load | Under 1.5s (skeleton while loading) |
| Number list fetch (Step 2) | Under 2s with loading spinner |
| Activation API response | Under 5s — show spinner on button |
| Deactivation API response | Under 3s |
| Accessibility | WCAG 2.1 AA — keyboard navigable wizard, ARIA labels on all controls |
| Mobile responsiveness | Wizard and overview page must be usable on tablet (min 768px wide) |
| Browser support | Chrome 110+, Safari 16+, Edge 110+ |

---

## 11. Acceptance Criteria

### AC-01: Overview Page

- [ ] Page loads and shows all courses for the logged-in club
- [ ] Active courses show phone number and 30-day call count
- [ ] Inactive courses show "Enable IVR" button
- [ ] Active courses show "Manage" button
- [ ] Monthly spend total is correct (sum of active course costs)
- [ ] Skeleton loader shows while data is loading

### AC-02: Wizard Navigation

- [ ] Clicking "Enable IVR" opens the wizard at Step 1
- [ ] Back button on Step 2 returns to Step 1, area code is preserved
- [ ] Back button on Step 3 returns to Step 2, selected number is preserved
- [ ] Cannot proceed past Step 2 without selecting a number
- [ ] Cannot proceed past Step 1 with invalid area code

### AC-03: Number Selection

- [ ] Step 2 loads 5 available numbers from API
- [ ] Refresh button fetches a new list
- [ ] If no numbers available, shows message with suggested area codes
- [ ] Selected number is visually highlighted

### AC-04: Activation

- [ ] Step 3 shows correct prorated charge
- [ ] Activate button shows spinner while API call is pending
- [ ] Activate button is disabled while loading (no double-submit)
- [ ] On success, Step 4 shows the activated number
- [ ] "Copy Number" on Step 4 copies to clipboard
- [ ] On Done, wizard closes and course list updates without full page reload

### AC-05: Manage Panel

- [ ] Copy button copies number and shows "Copied!" confirmation
- [ ] Deactivate button opens confirmation modal
- [ ] Modal shows correct service_end_date from API
- [ ] Confirming deactivation removes IVR from course row
- [ ] Cancelling deactivation closes modal with no changes

### AC-06: Billing Guard

- [ ] If billing not set up, clicking "Enable IVR" opens billing redirect modal
- [ ] Billing setup URL opens in a new tab
- [ ] Admin can retry activation after billing is set up

### AC-07: Error Handling

- [ ] "Number taken" error auto-returns to Step 2 with fresh number list
- [ ] Network errors show toast with retry option
- [ ] All error states are recoverable — no dead ends

---

## 12. Out of Scope

The following are explicitly **not** part of this POS task:

- Call log page/view (link placeholder only)
- IVR prompt/greeting customization UI
- Twilio sub-account management
- Billing/invoice history page (link to LooperVoice dashboard only)
- Multi-admin management within a club
- SSO / new authentication flows
- Mobile app (iOS/Android) — POS is web only
- Any LooperVoice backend implementation (separate task)

---

## Appendix: Environment Variables Required

Add to POS `environment.ts`:

```typescript
loopervoiceApiUrl: string;   // https://api.loopervoice.com/v1
```

No Twilio credentials are ever added to the Angular app. All telephony is handled server-side by LooperVoice.
