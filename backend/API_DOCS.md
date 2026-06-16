# Golfler API Documentation

> **Project:** Golfler ASP.NET Golf & POS Management System  
> **Generated:** 2026-05-12  
> **Total Controllers:** 374 across 5 projects

---

## Table of Contents

- [Authentication](#authentication)
- [Base URLs](#base-urls)
- [Projects Overview](#projects-overview)
- [CCU APIs](#ccu-apis)
- [GolferWebAPI](#golferwebapi)
- [PosApi](#posapi)
- [CourseWebApi](#coursewebapi)
- [Common Models](#common-models)

---

## Authentication

| Method | Description |
|--------|-------------|
| **API Key** | Pass `ApiKey` header. Used in GolferWebAPI and PosApi base controllers. |
| **User Token** | `[ApiUserTokenMandatoryAuthorizationFilter]` — required on most PosApi endpoints. |
| **Anonymous** | `[AllowAnonymous]` — some GolferWebAPI and CCU endpoints are open. |

---

## Base URLs

| Project | Base URL |
|---------|----------|
| CCU | `https://{host}/api/v1/` |
| GolferWebAPI | `https://{host}/api/` |
| PosApi | `https://{host}/` |
| CourseWebApi | `https://{host}/api/` |

---

## Projects Overview

| Project | Controllers | Framework | Description |
|---------|------------|-----------|-------------|
| PosApi | 287 | ASP.NET Web API 2 + Core | Point-of-sale, orders, tee sheet, POS terminals |
| GolferWebAPI | 71 | ASP.NET Web API 2 | Golfer/member facing APIs |
| Golfler | 8 | ASP.NET MVC | Admin dashboard |
| CourseWebApi | 5 | ASP.NET Core | Course management |
| CCU | 3 | ASP.NET Core 3.0+ | Central Content Utility — versioned APIs |

---

## CCU APIs

**Base Route:** `api/v{version}/`  
**Default Version:** `1.0`  
**Auth:** Open (no explicit auth attributes)

---

### Golfer

#### `POST /api/v1/golfer/signup`

Register a new golfer.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "first_name": "string",
  "last_name": "string",
  "email": "string",
  "password": "string"
}
```

**Response** `200 OK`
```json
{
  "status": 1,
  "message": "string",
  "record": {}
}
```

---

#### `POST /api/v1/golfer/login`

Authenticate a golfer.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "email": "string",
  "password": "string"
}
```

**Response** `200 OK`
```json
{
  "status": 1,
  "record": {
    "token": "string",
    "golfer_id": "integer"
  }
}
```

---

#### `POST /api/v1/golfer/ChangePassword`

Change golfer password.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "old_password": "string",
  "new_password": "string"
}
```

---

#### `POST /api/v1/golfer/ForgotPassword`

Trigger forgot-password email.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "email": "string"
}
```

---

#### `POST /api/v1/golfer/ChangeProfile`

Update golfer profile.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "first_name": "string",
  "last_name": "string",
  "mobile_no": "string"
}
```

---

### ClubHouse

#### `GET /api/v1/clubhouse/Courses`

Get list of available courses.

**Response** `200 OK`
```json
{
  "status": 1,
  "record": [
    {
      "course_id": "integer",
      "name": "string",
      "location": "string"
    }
  ]
}
```

---

### Tee Times (CCU)

#### `GET /api/v1/teetimes/Get`

Get available tee times.

**Query Parameters**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| courseId | integer | Yes | Course identifier |
| date | string (date) | Yes | Date in `YYYY-MM-DD` |

---

#### `GET /api/v1/teetimes/Valid`

Validate tee time availability.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| courseId | integer | Yes |
| date | string | Yes |
| startTime | string | Yes |

---

#### `POST /api/v1/teetimes/Reserve`

Reserve a tee time.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "golfer_id": "integer",
  "date": "string",
  "start_time": "string",
  "players": "integer",
  "holes": "integer"
}
```

---

#### `POST /api/v1/teetimes/ValidateWithMultipleRates`

Validate tee time with dynamic rate options.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "date": "string",
  "slots": [],
  "players": "integer"
}
```

---

#### `POST /api/v1/teetimes/ReserveWithMultipleRates`

Reserve using dynamic rates.

---

#### `POST /api/v1/teetimes/ReserveWithMultipleRatesV2`

Reserve using dynamic rates (V2 with enhanced validation).

---

#### `PUT /api/v1/teetimes/Cancel`

Cancel a tee time reservation.

**Request Body** `application/json`
```json
{
  "course_uid": "string",
  "booking_id": "integer",
  "cancelled_by": "string"
}
```

---

## GolferWebAPI

**Base Route:** `api/{controller}/{action}/{id}`  
**Auth:** API Key header required on most endpoints.

---

### Customer

#### `GET /customer`

Get customer by email and course.

**Query Parameters**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| emailId | string | Yes | Customer email |
| courseId | integer | Yes | Course ID |

**Response**
```json
{
  "id": 0,
  "status": 1,
  "error": null,
  "record": {
    "customer": {},
    "membership": {}
  }
}
```

---

#### `GET /customer/MemberDetails`

Get membership details for a customer at a club.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| clubId | integer | Yes |
| customerId | integer | Yes |

---

#### `PUT /customer/{customerId}`

Update customer information.

**Route Parameters**

| Name | Type | Required |
|------|------|----------|
| customerId | integer | Yes |

**Request Body** `application/json`
```json
{
  "firstName": "string",
  "lastName": "string",
  "email": "string",
  "mobileNo": "string",
  "courseId": "integer",
  "zipCode": "string",
  "wallet": {
    "spreedlyToken": "string"
  }
}
```

---

#### `GET /customer/Search`

Paginated customer search.

**Query Parameters**

| Name | Type | Required | Default | Description |
|------|------|----------|---------|-------------|
| courseId | integer | Yes | — | Course ID |
| searchText | string | No | — | Search keyword |
| sorting | string | No | — | Field to sort by |
| order | string | No | asc | Sort direction |
| page | integer | No | 1 | Page number |
| pageSize | integer | No | 20 | Results per page |
| isDeleted | boolean | No | false | Include deleted |
| searchFields | string | No | — | Comma-separated fields |

**Response**
```json
{
  "status": 1,
  "total": 100,
  "page": 1,
  "records": []
}
```

---

#### `GET /customer/PlayingHistory`

Get customer playing history.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| customerId | integer | Yes |
| startDate | string (date) | Yes |
| endDate | string (date) | Yes |
| pageIndex | integer | No |
| pageSize | integer | No |

---

### Tee Times V2

#### `GET /TeeTimesV2`

Get available tee time slots with pricing.

**Query Parameters**

| Name | Type | Required | Description |
|------|------|----------|-------------|
| courseId | integer | Yes | Course ID |
| date | string | Yes | Date `YYYY-MM-DD` |
| startTime | string | Yes | Start time `HH:mm` |
| endTime | string | Yes | End time `HH:mm` |
| Players | integer | Yes | Number of players |
| holes | integer | No | 9 or 18 |
| holegroup | string | No | Hole group filter |
| emailId | string | No | Customer email |
| lowestPrice | decimal | No | Min price filter |
| highestPrice | decimal | No | Max price filter |
| requireRackRates | boolean | No | Return rack rates |

---

#### `POST /TeeTimesV2/SlotDetails`

Get pricing plan for a specific slot.

**Request Body** `application/json`
```json
{
  "courseId": "integer",
  "date": "string",
  "holeGroup": "string",
  "startTime": "string",
  "endTime": "string",
  "lowestPrice": "decimal",
  "highestPrice": "decimal",
  "holes": "integer",
  "players": "integer",
  "customerID": "integer",
  "clubId": "integer",
  "isInLotteryWaitList": "boolean"
}
```

---

#### `POST /TeeTimesV2/TeeBookingIntention`

Create a booking intention (slot locking, thread-safe).

**Request Body** `application/json`
```json
{
  "courseId": "integer",
  "golferId": "integer",
  "customerId": "integer",
  "holes": "integer",
  "players": "integer",
  "teeDate": "string",
  "teeBookingSlots": [
    {
      "id": "integer",
      "startTime": "string",
      "endTime": "string",
      "holeGroup": "string"
    }
  ],
  "teeBookingGroupMember": [],
  "teeBookingGroupMemberUUIDs": [],
  "tax": "decimal",
  "taxAmount": "decimal",
  "dueOnline": "decimal",
  "grandTotal": "decimal",
  "paymentMethods": [],
  "wallets": [],
  "bookingSource": "string"
}
```

---

#### `POST /TeeTimesV2/TeeBookingOrder`

Confirm and create the actual booking order with payment.

**Request Body** — Same as `TeeBookingIntention`

---

#### `GET /TeeTimesV2/GetRateConfiguration`

Get minimum group size configuration for a course.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| courseId | integer | Yes |
| UUID | string | Yes |

---

#### `POST /TeeTimesV2/SlotDetailsForEdit`

Get pricing for editing an existing booking.

**Request Body** — Same as `SlotDetails`

---

#### `POST /TeeTimesV2/EditTeeBooking`

Edit an existing tee booking.

**Request Body** `application/json`
```json
{
  "id": "integer",
  "courseId": "integer",
  "golferId": "integer",
  "customerId": "integer",
  "players": "integer",
  "teeDate": "string",
  "teeBookingSlots": [],
  "teeBookingGroupMember": [],
  "bookingSource": "string"
}
```

---

### Tee Times V3

#### `GET /TeeTimesV3`

Aggregator endpoint — delegates to TeeTimesV2 with `holegroup="all"`.

**Query Parameters** — Same as `GET /TeeTimesV2`

---

### Order (Golfer)

#### `POST /Order/AddOrder`

Place a food/beverage order for a golfer.

**Request Body** `application/json`
```json
{
  "golferId": "integer",
  "courseID": "integer",
  "orderType": "TurnOrder | CartOrder",
  "latitude": "decimal",
  "longitude": "decimal",
  "paymentType": "string",
  "memberShipID": "integer",
  "golferWallet": {
    "spreedlyToken": "string"
  },
  "menuItems": [
    {
      "itemId": "integer",
      "quantity": "integer",
      "price": "decimal"
    }
  ]
}
```

---

#### `POST /Order/AddGolferOrder`

Legacy order endpoint (same structure as `AddOrder`).

---

## PosApi

**Base Route:** `{controller}/{action}/{id}`  
**Auth:** `ApiUserTokenMandatoryAuthorizationFilter` required on most endpoints.

---

### Tee Time (POS)

#### `GET /TeeTime/GetPolicies`

Get tee time policies for a course.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| CourseId | integer | Yes |

---

#### `POST /TeeTime/AddPolicy`

Create a new tee time policy.

**Request Body** `application/json`
```json
{
  "courseId": "integer",
  "title": "string"
}
```

---

#### `POST /TeeTime/UpdatePolicy`

Update an existing tee time policy.

**Request Body** `application/json`
```json
{
  "id": "integer",
  "courseId": "integer",
  "title": "string"
}
```

---

#### `POST /TeeTime/DeletePolicy`

Delete a tee time policy.

**Request Body** `application/json`
```json
{
  "id": "integer"
}
```

---

#### `GET /TeeTime/GetTeeSheetSettings`

Get tee sheet settings for a club.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| clubId | integer | Yes |

---

#### `POST /TeeTime/UpdateTeeSheetSettings`

Update tee sheet settings.

**Request Body** `application/json`
```json
{
  "clubId": "integer",
  "maxNumber": "integer",
  "playerValidationList": []
}
```

---

### Order (POS)

#### `GET /Order/{id}`

Get order details by ID.

**Route Parameters**

| Name | Type | Required |
|------|------|----------|
| id | integer | Yes |

---

#### `GET /Order/Get2/{id}`

Alternative order detail retrieval.

**Route Parameters**

| Name | Type | Required |
|------|------|----------|
| id | integer | Yes |

---

#### `POST /Order/Save`

Create or save a food/POS order.

**Request Body** `application/json`
```json
{
  "courseID": "integer",
  "id": "integer",
  "customerId": "integer",
  "adminUserId": "integer",
  "registerIdentifier": "string",
  "orderTips": [],
  "orderCourseUsers": [],
  "orderLineItems": [
    {
      "inventoryId": "integer",
      "quantity": "integer",
      "price": "decimal",
      "modifiers": []
    }
  ],
  "creditVouchers": [],
  "paymentMethods": [],
  "wallets": [],
  "teeBookings": [],
  "orderSeats": []
}
```

---

#### `POST /Order/Save3`

Enhanced order save with tee booking support and loyalty points.

**Request Body** — Same as `Order/Save` with additional loyalty fields.

---

#### `POST /Order/Archive`

Archive an order.

**Request Body** `application/json`
```json
{
  "id": "integer",
  "courseID": "integer"
}
```

---

#### `POST /Order/Unarchive`

Restore an archived order.

**Request Body** — Same as `Order/Archive`

---

#### `POST /Order/VoidOrder`

Void an order (with authorization and interclub payment checks).

**Request Body** `application/json`
```json
{
  "id": "integer",
  "courseID": "integer"
}
```

---

#### `POST /Order/ReversePayment`

Reverse payment on an order.

**Request Body** — Same as `Order/VoidOrder`

---

#### `POST /Order/VoidOrderPAXValidation`

Void order with PAX terminal validation.

**Request Body** — Same as `Order/VoidOrder`

---

#### `POST /Order/OrdersForTipManager`

Get paginated orders for tip management.

**Request Body** `application/json`
```json
{
  "courseId": "integer",
  "startDate": "string",
  "endDate": "string"
}
```

---

### Department

**Route Prefix:** `department/{clubId}`  
**Auth:** `ApiUserTokenAuthorizationFilter`

#### `GET /department/{clubId}`

List all departments and sub-departments.

**Route Parameters**

| Name | Type | Required |
|------|------|----------|
| clubId | integer | Yes |

---

#### `POST /department/{clubId}`

Create a new department or sub-department.

**Request Body** `application/json`
```json
{
  "name": "string",
  "subDepartment": "string",
  "icon": "string",
  "isActive": "boolean",
  "departmentOrder": "integer",
  "subDepartmentOrder": "integer",
  "qbAccountId": "integer",
  "createdBy": "integer"
}
```

---

#### `PUT /department/{clubId}`

Update a department or sub-department.

**Request Body** `application/json`
```json
{
  "id": "integer",
  "name": "string",
  "isDepartment": "boolean",
  "iconId": "integer",
  "order": "integer",
  "isActive": "boolean",
  "qbAccountId": "integer",
  "createdBy": "integer",
  "settings": [
    { "key": "string", "value": "string" }
  ]
}
```

---

#### `DELETE /department/{clubId}`

Delete a sub-department (checks transaction history first).

**Request Body** `application/json`
```json
{
  "id": "integer"
}
```

---

#### `PUT /department/{clubId}/active`

Toggle sub-department active status.

**Request Body** `application/json`
```json
{
  "subDepartmentId": "integer",
  "isActive": "boolean"
}
```

---

#### `PUT /department/{clubId}/checkitems`

Check if sub-department has items before deletion.

**Request Body** `application/json`
```json
{
  "id": "integer"
}
```

---

#### `PUT /department/{clubId}/ImportDepartment`

Bulk import departments from TSV data.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| createdBy | integer | Yes |

**Request Body:** TSV (tab-separated) file content.

---

#### `GET /department/{clubId}/ExportDepartmentTemplate`

Export departments as a TSV template file.

**Response:** File download (`text/tab-separated-values`)

---

#### `POST /department/{clubId}/checkrolesubdepartmnet`

Check role-to-sub-department assignments.

**Request Body** `application/json`
```json
{
  "roleId": "integer",
  "subDepartmentId": "integer",
  "isActive": "boolean"
}
```

---

#### `PUT /department/{clubId}/activesubdeartmnet`

Toggle a role-sub-department assignment.

**Request Body** — Same as `checkrolesubdepartmnet`

---

#### `PUT /department/{clubId}/SaveActiveUserRoleforSubDept`

Bulk update role-sub-department assignments.

**Request Body** `application/json` — Array of role-subdepartment objects.
```json
[
  { "roleId": "integer", "subDepartmentId": "integer", "isActive": "boolean" }
]
```

---

### Reservation

**Auth:** `ApiUserTokenMandatoryAuthorizationFilter`

#### `POST /Reservation/AddReservationTeeBooking`

Create a new activity reservation.

**Request Body** `application/json`
```json
{
  "courseId": "integer",
  "golferId": "integer",
  "customerId": "integer",
  "players": "integer",
  "carts": "integer",
  "holes": "integer",
  "teeDate": "string",
  "teeBookingSlots": [
    {
      "id": "integer",
      "startTime": "string",
      "endTime": "string",
      "holeGroup": "string",
      "reservationResourceId": "integer"
    }
  ],
  "teeBookingGroupMember": [],
  "cancelledBy": "string"
}
```

---

#### `GET /Reservation/GetReservationTeeBookings`

Get reservations for a date range.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| courseId | integer | Yes |
| date | string (date) | Yes |
| toDate | string (date) | No |

---

#### `GET /Reservation/GetReservationTeeBookingsV2`

V2 of reservation retrieval (enhanced response model).

**Query Parameters** — Same as above.

---

#### `POST /Reservation/EditReservationTeeBooking`

Edit an existing reservation.

**Request Body** `application/json`
```json
{
  "id": "integer",
  "courseId": "integer",
  "players": "integer",
  "carts": "integer",
  "holes": "integer",
  "teeDate": "string",
  "checkInStatus": "string",
  "teeBookingSlots": [],
  "teeBookingGroupMember": [],
  "cancelledBy": "string"
}
```

---

#### `POST /Reservation/CopyCutToPaste2`

Clone or cut-and-paste reservation bookings.

**Request Body** `application/json`
```json
{
  "teeBookingIds": ["integer"],
  "teeDate": "string",
  "startTime": "string",
  "endTime": "string",
  "holeGroup": "string",
  "cloneType": "Copy | Cut"
}
```

---

#### `GET /Reservation/SendEmailToActivityBookingMember`

Send email notification to booking members.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| ID | integer | Yes |
| CourseId | integer | No |

---

#### `GET /Reservation/SendTextToActivityBookingMember`

Send SMS notification to booking members.

**Query Parameters** — Same as above.

---

#### `GET /Reservation/SendEmailAndTextToActivityBookingMember`

Send both email and SMS to booking members.

**Query Parameters** — Same as above.

---

#### `POST /Reservation/SendActivityNotificationMail`

Bulk email notification for activity bookings.

**Request Body** `application/json`
```json
{
  "clubId": "integer",
  "date": "string",
  "subject": "string",
  "message": "string"
}
```

---

### Membership (POS)

**Route Prefix:** `Membership/`

#### `GET /Membership/GetMembership`

Get membership details.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| clubId | integer | Yes |
| customerId | integer | Yes |

---

#### `GET /Membership/GetMembershipFlags`

Get membership feature flags for a club.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| clubId | integer | Yes |

---

#### `GET /Membership/GetMembershipInvoices`

Get membership invoices.

**Query Parameters**

| Name | Type | Required |
|------|------|----------|
| clubId | integer | Yes |
| customerId | integer | Yes |

---

#### `POST /Membership/MembershipLedgerAdjustment`

Apply a ledger adjustment to a membership.

**Request Body** `application/json`
```json
{
  "clubId": "integer",
  "customerId": "integer",
  "amount": "decimal",
  "description": "string",
  "adjustedBy": "integer"
}
```

---

### Payment Integrations

#### CardConnect

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/CardConnect/ProcessPayment` | Process payment via CardConnect |
| GET | `/CardConnectPaymentsReport` | Get payment report |
| POST | `/CardConnectWebhook` | Receive CardConnect webhook events |

#### Clover

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/CloverPaymentsReport` | Get Clover payment report |

#### Basys

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/Basys/ProcessPayment` | Process Basys payment |
| POST | `/BasysCardSave/SaveCard` | Save card via Basys |

#### Spreedly

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/Spreedly/TokenizeCard` | Tokenize card via Spreedly |

#### First Pay

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/FirstPay/ProcessPayment` | Process payment via First Pay |

#### Sound Payments

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/SoundPayments/ProcessPayment` | Process payment via Sound Payments |

---

### Integrations

#### HubSpot

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/ccu/hubspot/webhooks/channel-events` | HubSpot channel event webhook |
| POST | `/api/hubspot/webhook` | HubSpot general webhook |
| POST | `/api/chat/escalate` | Chat escalation |

#### MailChimp

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/MailChimp/Sync` | Sync contacts to MailChimp |

#### QuickBooks

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/QuickBooksAccount` | List QB accounts |
| POST | `/QuickBook/QBOImport` | Import to QuickBooks Online |
| POST | `/QuickBook/BatchSync` | Batch sync to QuickBooks |
| GET | `/QuickBook/CustomerQBDetails` | Get customer QB details |
| POST | `/QuickBook/JournalEntry` | Create journal entry |
| POST | `/QuickBook/ImportChartOfAccounts` | Import chart of accounts |
| GET | `/QBReport` | Get QB reports |

#### LightSpeed POS

| Method | Route | Description |
|--------|-------|-------------|
| POST | `/LightSpeed/Sale` | Record LightSpeed sale |
| GET | `/LightSpeed/GetSales` | Get LightSpeed sales |

#### Kitchen Display

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/Kitchen/GetOrders` | Get kitchen orders |
| POST | `/Kitchen/UpdateStatus` | Update order preparation status |

#### Star Printer

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/printer/poll/{clubId}` | Poll printer queue |
| GET | `/printer/polling/{clubId}` | Long-poll printer queue |

---

### Reports

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/Report` | General reports |
| GET | `/Statistics` | Statistics data |
| GET | `/ServerBankingSummary` | Server banking summary |
| GET | `/PaymentReconciliationReport` | Payment reconciliation |
| GET | `/RecordChangelog` | Record change log |

---

### Admin & Config

| Method | Route | Description |
|--------|-------|-------------|
| GET/POST/PUT | `/AdminUser` | Manage admin users |
| GET/POST/PUT | `/Roles` | Manage roles |
| GET/POST/PUT | `/RoleSettings` | Manage role settings |
| GET/POST/PUT | `/ClassType` | Manage class types |
| GET/POST/PUT | `/Discount` | Manage discounts |
| GET/POST/PUT | `/DiscountSchedule` | Manage discount schedules |
| GET/POST/PUT | `/Course` | Course configuration |
| GET/POST/PUT | `/Terminal` | POS terminal management |
| GET/POST/PUT | `/Inventory` | Inventory management |
| GET/POST/PUT | `/InventoryCombo` | Combo item management |
| GET/POST | `/TaxManagement/Taxes` | Tax management |
| GET/POST | `/TaxManagement/TaxGroups` | Tax group management |

---

### Tee Sheet (POS)

| Method | Route | Description |
|--------|-------|-------------|
| GET | `/TeeSheet` | Get tee sheet data |
| POST | `/TeeBooking` | Create tee booking |
| PUT | `/TeeBooking/{id}` | Update tee booking |
| DELETE | `/TeeBooking/{id}` | Cancel tee booking |
| POST | `/TeeGroupBooking` | Create group booking |
| POST | `/TeeGroupBookingRepetition` | Create recurring group booking |
| POST | `/TeeShotGunBooking` | Create shotgun booking |
| GET | `/TeeBookingSlots` | Get booking slots |
| GET | `/TeeTimeInterval` | Get tee time intervals |
| GET/POST | `/TeeTimeLotterySystem` | Lottery system management |
| GET/POST | `/TeeRotationSchedule` | Rotation schedule |

---

## CourseWebApi

**Base Route:** `api/`

| Method | Route | Description |
|--------|-------|-------------|
| GET/POST | `/Course` | Course CRUD |
| POST | `/DelieverNPayment/Pay` | Delivery and payment |
| GET | `/Teesheet/TeeBookingSlot` | Get tee booking slots |

---

## Common Models

### Result (GolferWebAPI)

```json
{
  "id": "long",
  "status": "integer (0=error, 1=success)",
  "error": "string | null",
  "record": "object | null"
}
```

### Response (PosApi)

```json
{
  "status": "integer (0=error, 1=success)",
  "message": "string",
  "record": "object | null"
}
```

### PageResponse

```json
{
  "status": "integer",
  "total": "integer",
  "page": "integer",
  "pageSize": "integer",
  "records": "array"
}
```

### TeeBookingSlot

```json
{
  "id": "integer",
  "startTime": "string (HH:mm)",
  "endTime": "string (HH:mm)",
  "holeGroup": "string",
  "reservationResourceId": "integer"
}
```

### PaymentMethod

```json
{
  "type": "string",
  "amount": "decimal",
  "cardToken": "string",
  "referenceId": "string"
}
```

### OrderLineItem

```json
{
  "inventoryId": "integer",
  "quantity": "integer",
  "price": "decimal",
  "modifiers": [],
  "notes": "string"
}
```

---

## HTTP Status Codes

| Code | Description |
|------|-------------|
| 200 | OK — request succeeded |
| 400 | Bad Request — validation failed |
| 401 | Unauthorized — missing or invalid API key/token |
| 403 | Forbidden — insufficient permissions |
| 404 | Not Found — resource does not exist |
| 500 | Internal Server Error |

---

## Notes

- All dates use `YYYY-MM-DD` format.
- All times use `HH:mm` (24-hour) format.
- `status: 1` in response body means success; `status: 0` means error.
- The PosApi uses convention-based routing: `{controller}/{action}/{id}`.
- CCU uses versioned routing: `api/v{version:apiVersion}/{controller}/{action}`.
- CORS is enabled globally for all origins across all projects.
