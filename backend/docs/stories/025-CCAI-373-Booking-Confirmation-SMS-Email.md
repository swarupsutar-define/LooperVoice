# Story 025 — CCAI-373: Booking Confirmation SMS / Email to Golfer

**Jira Story:** [CCAI-373 — Booking Confirmation SMS / Email to Golfer](https://clubcaddie.atlassian.net/browse/CCAI-373)
**Type:** Story
**Priority:** P2 - Urgent
**Status:** To Do
**Epic:** CCAI-344
**Branch:** TBD (recommend `feature/CCAI-373-booking-confirmation-sms-email`)
**Date Documented:** 2026-06-13
**Depends on:** LV-1302 (SMS opt-out compliance) — AC3 is blocked until that story ships

---

## What This Story Is About

After a golfer confirms a tee time via the IVR, they currently receive no follow-up communication. This story adds:
- A **booking confirmation SMS** sent from the club's specific IVR phone number (not a pool/messaging service)
- A **booking confirmation email** if the POS has an email address on file for the caller
- An **opt-out check** before any SMS is sent (AC3 blocked by LV-1302)
- A **landline guard** to skip SMS if the caller's number is a landline
- Full **non-blocking error handling** so a failed SMS/email never affects the confirmed booking

**Architecture decision:** The Python LooperVoice server sends the SMS directly via Twilio (it already holds Twilio credentials and knows both the IVR number and the caller's number). The email is triggered via a new POS API endpoint, since email/SMTP infrastructure lives in the POS.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | After a booking is confirmed, an SMS is sent to the caller's phone number from the club's IVR number | ⚠️ Partial |
| AC2 | The SMS includes: course name, day, date, time, player count, confirmation number, and an opt-out instruction | ❌ Missing |
| AC3 | Before sending any SMS, the caller's number is checked against the opt-out list. If opted out, SMS is skipped | ❌ Missing |
| AC4 | If the caller has an email address on file in the POS, a confirmation email is also sent | ⚠️ Partial |
| AC5 | If the SMS fails to send, the booking is not affected. The failure is logged | ❌ Missing |
| AC6 | If the caller's number is a landline, the SMS is skipped and only email is attempted | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | SMS send logic, landline check, opt-out check, caller/IVR number threading into tool handler |
| ASP.NET POS (PosApi) | `D:\project\golfler_asp_2\PosApi` | New `POST /api/IVR/SendBookingConfirmationEmail` endpoint + email method in LooperVOiceModel.cs |
| Angular | `D:\project\sgs-cts-angular` | No changes required |

---

## What Is Done

### AC1 (partial) — SMS infrastructure exists in POS

**File:** `D:\project\golfler_asp_2\PosApi\Models\SMS.cs`

```csharp
public static bool SendSMS(string smsText, string mobileNumber) {
    var accountSid = ConfigurationManager.AppSettings["TwilioSID"];
    var authToken  = ConfigurationManager.AppSettings["TwilioSecret"];
    var serviceSID = ConfigurationManager.AppSettings["TwilioMessagingServiceSID"];
    TwilioClient.Init(accountSid, authToken);
    var message = MessageResource.Create(new CreateMessageOptions(new PhoneNumber(mobileNumber)) {
        MessagingServiceSid = serviceSID, Body = smsText
    });
    return message.Status == MessageResource.StatusEnum.Accepted;
}
```

`SendSMSForTeeBooking()` wraps this and is already called in `TeeBooking.cs` when `SendConfirmationText=true`. However:
- It sends from a **Messaging Service pool** (shared numbers), not from the club's specific IVR number
- It is **never invoked** by the IVR booking path — Python's `create_booking()` calls `/api/TeeTimesV2/TeeBookingOrder` directly and does not set `SendConfirmationText=true`
- The SMS body lacks: day name, player count, opt-out instruction

### AC4 (partial) — Email infrastructure exists in POS

**Files:**
- `D:\project\golfler_asp_2\PosApi\Models\ApplicationEmails.cs` — `MailClass.SendMail()` backbone
- `GolflerShared.Modules.CommonFunctions.SendEmail()` called for membership portal
- `GF_SMTPSettings` SQL Server table holds per-course SMTP credentials

The POS already sends emails (registration, orders, password resets) using per-course SMTP settings. No tee booking email exists for the IVR path, but all infrastructure needed to build one is present.

---

## What Is Missing

### Gap 1 — AC1 + AC2 + AC5: No SMS in IVR booking path, wrong FROM number

**Root causes:**
1. `handle_book_tee_time()` in `tools.py` lines 263–352 returns a string after booking success — no SMS call
2. `caller_number` (who called, SMS To) and `called_number` (IVR number, SMS From) are available in `run_bot()` (`bot.py:183`) but are **not threaded into** `handle_book_tee_time()`
3. Even if POS's existing `SendSMS()` were called, it uses a Messaging Service pool — not the IVR number

**Fix — Step 1: Thread caller/called numbers into the book handler**

In `D:\LooperVoice\server\bot.py` line 283, update `register_tools()` call:

```python
# Before:
register_tools(llm, client, call_sid)

# After:
register_tools(llm, client, call_sid,
               caller_number=caller_number,
               called_number=called_number,
               course_name=course_name)
```

In `D:\LooperVoice\server\tools.py`, update `register_tools()` signature and the `_make_pipecat_handler()` closure:

```python
def register_tools(
    llm,
    client: GolflerClient,
    call_sid: str | None = None,
    caller_number: str = "",
    called_number: str = "",
    course_name: str = "",
) -> None:
    for name, handler in _HANDLER_MAP.items():
        bound_handler = _make_pipecat_handler(
            name, handler, client, call_sid,
            caller_number=caller_number,
            called_number=called_number,
            course_name=course_name,
        )
        ...
```

**Fix — Step 2: New `services/notification_service.py`**

```python
# server/services/notification_service.py
"""Post-booking SMS + email notifications for the IVR path."""
import datetime
from loguru import logger


async def send_booking_sms(
    caller_number: str,
    called_number: str,
    course_name: str,
    date: str,
    time: str,
    players: int,
    holes: int,
    confirmation_number: int | str,
    account_sid: str,
    auth_token: str,
) -> None:
    """Send booking confirmation SMS from the club's IVR number.

    Never raises — all errors are logged. Caller's booking is unaffected.
    """
    if not caller_number or not called_number:
        logger.warning("send_booking_sms: missing caller or called number — skipping")
        return
    try:
        # Landline guard (AC6) — see send_booking_sms_if_mobile wrapper below
        day_str = datetime.datetime.strptime(date, "%Y-%m-%d").strftime("%A, %B %d, %Y")
        body = (
            f"Your tee time at {course_name} is confirmed!\n"
            f"{day_str} at {time}\n"
            f"{players} player(s), {holes} holes\n"
            f"Confirmation #: {confirmation_number}\n"
            f"Reply STOP to opt out of texts."
        )
        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        msg = client.messages.create(
            body=body,
            from_=called_number,   # club's IVR number — AC1
            to=caller_number,
        )
        logger.info(f"Booking confirmation SMS sent: SID={msg.sid} to={caller_number} from={called_number}")
    except Exception as e:
        logger.error(f"Booking confirmation SMS failed (booking unaffected): {e}")   # AC5


async def is_landline(phone_number: str, account_sid: str, auth_token: str) -> bool:
    """Check via Twilio Lookup v2 whether a number is a landline.

    Returns False on error (fail-open: attempt SMS anyway).
    """
    try:
        from twilio.rest import Client
        client = Client(account_sid, auth_token)
        info = client.lookups.v2.phone_numbers(phone_number).fetch(
            fields=["line_type_intelligence"]
        )
        line_type = (info.line_type_intelligence or {}).get("type", "")
        landline = line_type in {"landline", "fixedVoIP"}
        logger.info(f"Twilio Lookup: {phone_number} → {line_type} (landline={landline})")
        return landline
    except Exception as e:
        logger.warning(f"Twilio Lookup failed for {phone_number} (assuming mobile): {e}")
        return False


async def send_booking_sms_if_mobile(
    caller_number: str,
    called_number: str,
    account_sid: str,
    auth_token: str,
    **kwargs,
) -> None:
    """AC6: Skip SMS if caller's number is a landline."""
    if await is_landline(caller_number, account_sid, auth_token):
        logger.info(f"Landline detected for {caller_number} — skipping SMS, email only")
        return
    await send_booking_sms(
        caller_number=caller_number,
        called_number=called_number,
        account_sid=account_sid,
        auth_token=auth_token,
        **kwargs,
    )
```

**Fix — Step 3: Call SMS from `handle_book_tee_time()`**

In `D:\LooperVoice\server\tools.py` lines 342–349, wrap the success path:

```python
if result["success"]:
    booking_id = result.get("booking_id")
    id_str = f" Confirmation number: {booking_id}." if booking_id else ""

    # AC1 + AC2 + AC5 + AC6 — fire-and-forget, never blocks the spoken response
    if caller_number and called_number and booking_id:
        import asyncio as _asyncio
        from config import settings as _settings
        from services.notification_service import send_booking_sms_if_mobile
        _asyncio.create_task(send_booking_sms_if_mobile(
            caller_number=caller_number,
            called_number=called_number,
            account_sid=_settings.TWILIO_ACCOUNT_SID,
            auth_token=_settings.TWILIO_AUTH_TOKEN,
            course_name=course_name,
            date=date,
            time=start_time,
            players=players,
            holes=holes,
            confirmation_number=booking_id,
        ))

    return (
        f"Booking confirmed! Tee time on {date} at {start_time} for {players} player(s), "
        f"{holes} holes.{id_str}"
    )
```

**Note:** `handle_book_tee_time()` must receive `caller_number`, `called_number`, `course_name` via the closure — these come from the updated `_make_pipecat_handler()` in Step 1. The handler signature becomes:

```python
async def handle_book_tee_time(
    client: GolflerClient,
    caller_number: str = "",   # added — injected by closure, not by LLM
    called_number: str = "",   # added — injected by closure, not by LLM
    course_name: str = "",     # added — injected by closure, not by LLM
    # ... existing params unchanged ...
) -> str:
```

These three parameters are **injected by the closure** in `_make_pipecat_handler()` before calling the handler — they are NOT in the `FunctionSchema` and NOT passed by the LLM.

In `_make_pipecat_handler()` update the call:

```python
async def pipecat_handler(params: _FCP) -> None:
    if call_sid:
        call_log_service.update_last_tool(call_sid, tool_name)
        if stage:
            call_log_service.update_call_stage(call_sid, stage)
    # Inject closure context for book_tee_time only — other handlers ignore extras
    kwargs = dict(params.arguments)
    if tool_name == "book_tee_time":
        kwargs["caller_number"] = caller_number
        kwargs["called_number"] = called_number
        kwargs["course_name"]   = course_name
    result = await handler(client, **kwargs)
    if call_sid:
        call_log_service.update_call_stage(call_sid, "listening")
    await params.result_callback(result)
```

---

### Gap 2 — AC3: No opt-out list or check

**Blocked by LV-1302.** Once that story ships (creates the opt-out table), the following check must be added to `notification_service.py` before any SMS is sent:

```python
async def is_sms_opted_out(phone_number: str, db: AsyncSession) -> bool:
    """AC3: Check against the opt-out list created by LV-1302."""
    # Example — exact table name to be determined by LV-1302
    from models.sms_opt_out import SmsOptOut
    from sqlalchemy import select
    row = await db.execute(
        select(SmsOptOut).where(SmsOptOut.phone_number == phone_number)
    )
    return row.scalars().first() is not None
```

Until LV-1302 ships, `is_sms_opted_out()` is a stub that always returns `False` (no one is opted out):

```python
async def is_sms_opted_out(phone_number: str, db=None) -> bool:
    """Stub until LV-1302 creates the opt-out table."""
    return False
```

The wrapper `send_booking_sms_if_mobile()` should be updated to check opt-out when LV-1302 ships:

```python
if await is_sms_opted_out(caller_number):
    logger.info(f"SMS opt-out detected for {caller_number} — skipping SMS")
    return
```

---

### Gap 3 — AC4: No booking confirmation email for IVR path

**Fix — New POS endpoint `POST /api/IVR/SendBookingConfirmationEmail`**

In `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs`, add a new method:

```csharp
public class IvrBookingEmailRequest
{
    public long BookingId    { get; set; }
    public long CustomerId   { get; set; }
    public long CourseId     { get; set; }
    public string Email      { get; set; }
    public string CourseName { get; set; }
    public string Date       { get; set; }  // "YYYY-MM-DD"
    public string Time       { get; set; }  // "HH:MM"
    public int Players       { get; set; }
    public int Holes         { get; set; }
    public string ConfirmationNumber { get; set; }
}

public bool SendBookingConfirmationEmail(IvrBookingEmailRequest req)
{
    if (string.IsNullOrWhiteSpace(req.Email)) return false;
    try
    {
        // Parse date for friendly format
        DateTime teeDate = DateTime.ParseExact(req.Date, "yyyy-MM-dd",
            System.Globalization.CultureInfo.InvariantCulture);
        string friendlyDate = teeDate.ToString("dddd, MMMM d, yyyy");

        string subject = $"Tee Time Confirmed at {req.CourseName}";
        string body = $@"
<html><body style='font-family:sans-serif;'>
<h2>Your Tee Time is Confirmed!</h2>
<p><strong>Course:</strong> {req.CourseName}</p>
<p><strong>Date:</strong> {friendlyDate}</p>
<p><strong>Time:</strong> {req.Time}</p>
<p><strong>Players:</strong> {req.Players} ({req.Holes} holes)</p>
<p><strong>Confirmation #:</strong> {req.ConfirmationNumber}</p>
<hr/>
<p style='font-size:11px;color:#666;'>This confirmation was sent automatically by the course voice assistant.</p>
</body></html>";

        GolflerShared.Modules.CommonFunctions.SendEmail(
            (int)req.CourseId,
            req.Email,
            "",
            subject,
            body,
            true
        );
        return true;
    }
    catch (Exception ex)
    {
        // Booking is already confirmed — email failure is non-blocking
        GolflerDataModel.Modules.Logger.Error("IVR booking confirmation email failed: " + ex.Message);
        return false;
    }
}
```

**Fix — Wire into IVR controller** (create or add to existing IVR controller file):

```csharp
[HttpPost]
[Route("api/IVR/SendBookingConfirmationEmail")]
public IHttpActionResult SendBookingConfirmationEmail([FromBody] IvrBookingEmailRequest req)
{
    if (req == null || req.BookingId <= 0)
        return BadRequest("Invalid request");

    var model = new LooperVOiceModel();
    bool sent = model.SendBookingConfirmationEmail(req);
    return Ok(new { Status = 1, Sent = sent });
}
```

**Fix — `golfler_client.py` new method `send_booking_confirmation_email()`**

In `D:\LooperVoice\server\golfler_client.py`, add after `create_booking()`:

```python
async def send_booking_confirmation_email(
    self,
    booking_id: int,
    customer_id: int,
    email: str,
    course_name: str,
    date: str,
    time: str,
    players: int,
    holes: int,
    confirmation_number: int | str,
) -> bool:
    """POST /api/IVR/SendBookingConfirmationEmail — fire-and-forget. Returns False on failure."""
    if not email or not self.web_api_base:
        return False
    try:
        res = await self._client.post(
            f"{self.web_api_base}/api/IVR/SendBookingConfirmationEmail",
            headers=self._headers,
            json={
                "BookingId":          booking_id,
                "CustomerId":         customer_id,
                "CourseId":           self.course_id,
                "Email":              email,
                "CourseName":         course_name,
                "Date":               date,
                "Time":               time,
                "Players":            players,
                "Holes":              holes,
                "ConfirmationNumber": str(confirmation_number),
            },
            timeout=10.0,
        )
        data = res.json()
        return data.get("Status") == 1
    except Exception as e:
        logger.warning(f"send_booking_confirmation_email failed (booking unaffected): {e}")
        return False
```

**Call from `handle_book_tee_time()` (email, fire-and-forget):**

```python
if result["success"]:
    booking_id = result.get("booking_id")
    id_str = f" Confirmation number: {booking_id}." if booking_id else ""

    # Email confirmation (AC4)
    if email and booking_id:
        _asyncio.create_task(client.send_booking_confirmation_email(
            booking_id=booking_id,
            customer_id=customer_id,
            email=email,
            course_name=course_name,
            date=date,
            time=start_time,
            players=players,
            holes=holes,
            confirmation_number=booking_id,
        ))

    # SMS confirmation (AC1/AC2/AC5/AC6 — see Gap 1)
    ...

    return (
        f"Booking confirmed! Tee time on {date} at {start_time} for {players} player(s), "
        f"{holes} holes.{id_str}"
    )
```

---

## Current Flow (Annotated)

```
Caller: "Yes, please book that."
    │
    GPT-4o → tool call: book_tee_time(...)
    │
    handle_book_tee_time() in tools.py:263
    │   POST /api/TeeTimesV2/TeeBookingIntention  (validation)
    │   POST /api/TeeTimesV2/TeeBookingOrder       (booking created)
    │   result["success"] == True
    │   booking_id = result["booking_id"]
    │
    return "Booking confirmed! Tee time on ..."    ← spoken to caller
    │
    [END] ← no SMS, no email                       ← gap: AC1-AC6 all missing
```

**After fix:**

```
Caller: "Yes, please book that."
    │
    GPT-4o → tool call: book_tee_time(...)
    │
    handle_book_tee_time() (caller_number, called_number, course_name injected by closure)
    │   POST /api/TeeTimesV2/TeeBookingIntention
    │   POST /api/TeeTimesV2/TeeBookingOrder
    │   result["success"] == True
    │
    asyncio.create_task(send_booking_sms_if_mobile(...))   ← AC1/AC2/AC5/AC6
    │   is_landline(caller_number)?  →  if True: skip SMS, log
    │   is_sms_opted_out(caller_number)? → if True: skip SMS (AC3, stub until LV-1302)
    │   client.messages.create(body=..., from_=called_number, to=caller_number)
    │     body includes: course, day, date, time, players, holes, confirmation#, STOP opt-out
    │   on error: logger.error(...)  booking unaffected (AC5)
    │
    asyncio.create_task(client.send_booking_confirmation_email(...))  ← AC4
    │   POST /api/IVR/SendBookingConfirmationEmail
    │   POS: GolflerShared.Modules.CommonFunctions.SendEmail()
    │   on error: logged, non-blocking
    │
    return "Booking confirmed! Tee time on ..."   ← spoken immediately (tasks run in background)
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `server/bot.py:283` | Add `caller_number`, `called_number`, `course_name` to `register_tools()` call | AC1, AC4 |
| 2 | `server/tools.py` — `register_tools()` | Add `caller_number`, `called_number`, `course_name` params | AC1, AC4 |
| 3 | `server/tools.py` — `_make_pipecat_handler()` | Inject `caller_number`, `called_number`, `course_name` into `book_tee_time` kwargs | AC1, AC4 |
| 4 | `server/tools.py` — `handle_book_tee_time()` | Add `caller_number`, `called_number`, `course_name` to signature | AC1, AC4 |
| 5 | `server/services/notification_service.py` (new) | `send_booking_sms()`, `is_landline()`, `send_booking_sms_if_mobile()`, `is_sms_opted_out()` stub | AC1, AC2, AC5, AC6 |
| 6 | `server/tools.py` — `handle_book_tee_time()` success block | `asyncio.create_task(send_booking_sms_if_mobile(...))` | AC1, AC2, AC5, AC6 |
| 7 | `server/golfler_client.py` | Add `send_booking_confirmation_email()` method | AC4 |
| 8 | `server/tools.py` — `handle_book_tee_time()` success block | `asyncio.create_task(client.send_booking_confirmation_email(...))` | AC4 |
| 9 | `PosApi/Models/LooperVOiceModel.cs` | Add `IvrBookingEmailRequest` DTO + `SendBookingConfirmationEmail()` method | AC4 |
| 10 | PosApi IVR controller (new or existing) | Add `POST /api/IVR/SendBookingConfirmationEmail` endpoint | AC4 |
| 11 | After LV-1302 ships | Replace `is_sms_opted_out()` stub with real DB lookup | AC3 |

---

## Notes

- **`asyncio.create_task()`** is used so SMS/email don't delay the spoken reply. The task runs concurrently but within the same event loop — if the Pipecat pipeline is torn down before the task completes (very fast callers), the task may be cancelled. A production hardening option is to use `asyncio.shield()` or move to a background queue, but `create_task` is sufficient for the initial implementation.
- **Twilio Lookup cost**: `is_landline()` calls `/v2/phone_numbers/{number}?fields=line_type_intelligence` — costs ~$0.005 per lookup. Consider caching results by phone number in the local DB (keyed by masked number) to avoid repeat charges for the same caller.
- **AC2 SMS body max length**: The body is ~150 characters. Twilio standard messages are 160 chars; this fits within one SMS segment.
- **`called_number` format**: Twilio provides E.164 format (e.g., `+12125550100`) for both `From` and `To` in the webhook. This is the correct format for `MessageResource.create()`.
- **Email from IVR**: POS `CommonFunctions.SendEmail()` uses per-course SMTP settings from `GF_SMTPSettings`. If no course SMTP is configured, the email will silently fail. This is acceptable (non-blocking per AC5).
- **LV-1302 dependency**: AC3 is gated on a separate story. The stub implementation (`is_sms_opted_out` always returns `False`) ensures this story can ship and deliver value while LV-1302 is in progress.

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | SMS sent from club's IVR number after booking | ✅ `called_number` used as `from_` in `client.messages.create()` |
| AC2 | SMS includes course, day, date, time, players, confirmation #, opt-out instruction | ✅ Full body constructed in `send_booking_sms()` |
| AC3 | Caller number checked against opt-out list before SMS | ⚠️ Stub returns `False` until LV-1302 ships; infrastructure wired |
| AC4 | Email sent if POS has email on file | ✅ `send_booking_confirmation_email()` + new POS endpoint |
| AC5 | SMS failure does not affect booking; failure is logged | ✅ All SMS/email calls in `try/except` inside `asyncio.create_task()` |
| AC6 | Landline → SMS skipped, email only | ✅ `is_landline()` via Twilio Lookup v2 in `send_booking_sms_if_mobile()` |
