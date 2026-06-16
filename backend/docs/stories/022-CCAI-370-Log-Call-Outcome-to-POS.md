# Story 022 — CCAI-370: Log Call Outcome to POS

**Jira Story:** [CCAI-370 — Log Call Outcome to POS](https://clubcaddie.atlassian.net/browse/CCAI-370)
**Type:** Story
**Priority:** TBD
**Status:** To Do
**Branch:** TBD (recommend `feature/CCAI-370-log-call-outcome`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

After every call ends, the Voice Agent assembles a structured outcome record — booking result, cancellation flag, escalation topic, call duration — and POSTs it to the GolferWebAPI for persistence. The POS must accept this payload, upsert by Twilio call reference, and store it in a new `GF_IVR_CallLog` table, enabling analytics queries by club, course, and date range. Caller numbers are masked to last 4 digits after 90 days. If the logging POST fails, the Voice Agent records the error without disrupting the already-completed call.

**Call chain (new):** Twilio status callback → `handle_call_status()` → `finalize_call()` → `golfler_client.log_call_to_pos()` → GolferWebAPI `POST /api/IVR/LogCallOutcome` → upsert `GF_IVR_CallLog`

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | When a call ends the Voice Agent sends: club ID, course ID, Twilio call reference, caller number, duration, call status, end time, booking_made, booking_id, cancellation_made, transferred_to_staff, unanswered_question_text | ❌ Missing |
| AC2 | The POS persists this as a new call log record | ❌ Missing |
| AC3 | If a record already exists for the same Twilio call reference it is updated, not duplicated | ❌ Missing |
| AC4 | If the logging call fails, the failure is recorded in the Voice Agent error log but does not affect the call outcome | ⚠️ Partial |
| AC5 | Caller numbers in the log are masked to last 4 digits after 90 days | ❌ Missing |
| AC6 | Call records are queryable by club, course, and date range | ⚠️ Partial |

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | New CallLog columns, `record_call_outcome()`, `GolflerClient.log_call_to_pos()`, masking job, `bot.py` + `ivr_webhook.py` wiring |
| ASP.NET GolferWebAPI | `D:\project\golfler_asp_2` | New `GF_IVR_CallLog` table, upsert model, `POST /api/IVR/LogCallOutcome`, query endpoint |
| Angular Frontend | `D:\project\sgs-cts-angular` | AC6 query UI (if POS-side analytics view is in scope) |

---

## What Is Done

### AC4 — Voice Agent logs errors without crashing ⚠️

**File:** `D:\LooperVoice\server\services\call_log_service.py` line 352

`finalize_call()` already wraps its DB write in try/except and logs the error without re-raising:

```python
except Exception as e:
    logger.error("[finalize_call] call_sid=%s: %s", call_sid, e)
```

The same pattern (`try / except Exception as e: logger.error(...)`) must be applied to the POS POST wrapper — making AC4 fully satisfied once the wrapper is added.

---

### AC6 — Local LooperVoice DB queryable by course and date ⚠️

**File:** `D:\LooperVoice\server\models\call_log.py` lines 54–58

```python
__table_args__ = (
    Index("ix_call_log_call_sid", "call_sid", unique=True),
    Index("ix_call_log_course_id", "course_id"),
    Index("ix_call_log_started_at", "started_at"),
)
```

**File:** `D:\LooperVoice\server\routers\admin.py` — `get_courses()` already queries `CallLog` by `course_id` and `started_at >= 30 days ago`.

What remains: no `club_id` index (making club-level queries table-scans), POS-side `GF_IVR_CallLog` does not exist yet, and no Angular call log view exists.

---

## What Is Missing

### Gap 1 — BUG: `stt_cost_usd` column declared twice in `CallLog`

**File:** `D:\LooperVoice\server\models\call_log.py` lines 30 and 36

```python
stt_cost_usd: Mapped[float] = mapped_column(Float, ...)   # line 30 — duplicate!
...
stt_cost_usd: Mapped[float] = mapped_column(Float, ...)   # line 36 — correct position
```

Line 30 is erroneous — the correct column is at line 36 alongside `stt_provider`. Line 30 silently shadows it, meaning `stt_audio_secs` is stored but `stt_cost_usd` may not reflect accurate data.

**Fix:** Remove the duplicate declaration at line 30.

---

### Gap 2 — AC1: CallLog missing outcome fields; no POS POST method

**Needed columns** (none exist today):

| Column | Type | Purpose |
|---|---|---|
| `booking_made` | `Boolean` | Was a booking created during this call? |
| `booking_id` | `Integer \| None` | POS booking ID if booking was made |
| `cancellation_made` | `Boolean` | Was a cancellation made during this call? |
| `transferred_to_staff` | `Boolean` | Was call escalated to staff? (always False — staff transfer not implemented) |
| `unanswered_question_text` | `String(512) \| None` | Topic the LLM could not answer (from Story 020) |

**Fix 1a — Add columns to `call_log.py`:**

```python
# After recording_path field (line 39)
booking_made: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
booking_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
cancellation_made: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
transferred_to_staff: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
unanswered_question_text: Mapped[str | None] = mapped_column(String(512), nullable=True)
```

Add `Boolean` to the SQLAlchemy imports at line 4.

Also add `club_id` index (needed for AC6 club-level queries):

```python
__table_args__ = (
    Index("ix_call_log_call_sid", "call_sid", unique=True),
    Index("ix_call_log_club_id", "club_id"),          # new — AC6
    Index("ix_call_log_course_id", "course_id"),
    Index("ix_call_log_started_at", "started_at"),
)
```

**Fix 1b — New Alembic migration** (`server/alembic/versions/0016_add_call_outcome_columns.py`):

```python
"""add call outcome columns

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"

def upgrade() -> None:
    op.add_column("call_log", sa.Column("booking_made",             sa.Boolean(),    nullable=False, server_default="false"))
    op.add_column("call_log", sa.Column("booking_id",               sa.Integer(),    nullable=True))
    op.add_column("call_log", sa.Column("cancellation_made",        sa.Boolean(),    nullable=False, server_default="false"))
    op.add_column("call_log", sa.Column("transferred_to_staff",     sa.Boolean(),    nullable=False, server_default="false"))
    op.add_column("call_log", sa.Column("unanswered_question_text", sa.String(512),  nullable=True))
    op.create_index("ix_call_log_club_id", "call_log", ["club_id"])

def downgrade() -> None:
    op.drop_index("ix_call_log_club_id", table_name="call_log")
    op.drop_column("call_log", "unanswered_question_text")
    op.drop_column("call_log", "transferred_to_staff")
    op.drop_column("call_log", "cancellation_made")
    op.drop_column("call_log", "booking_id")
    op.drop_column("call_log", "booking_made")
```

**Fix 1c — `record_call_outcome()` on `CallLogService`** (`call_log_service.py`):

```python
async def record_call_outcome(
    self,
    call_sid: str,
    *,
    booking_made: bool = False,
    booking_id: int | None = None,
    cancellation_made: bool = False,
    transferred_to_staff: bool = False,
    unanswered_question_text: str | None = None,
) -> None:
    """Called from bot.py after runner.run() — stores outcome flags to local DB."""
    update_values = {
        "booking_made": booking_made,
        "cancellation_made": cancellation_made,
        "transferred_to_staff": transferred_to_staff,
    }
    if booking_id is not None:
        update_values["booking_id"] = booking_id
    if unanswered_question_text:
        update_values["unanswered_question_text"] = unanswered_question_text

    try:
        async with get_session_factory()() as session:
            async with session.begin():
                await session.execute(
                    update(CallLog)
                    .where(CallLog.call_sid == call_sid)
                    .values(**update_values)
                )
    except Exception as e:
        logger.error("[record_call_outcome] call_sid=%s: %s", call_sid, e)
```

**Fix 1d — Call `record_call_outcome()` from `bot.py`** after `runner.run()`:

```python
# In run_bot(), after the Pipecat runner finishes:
await call_log_service.record_call_outcome(
    call_sid,
    booking_made=_call_session.get("booking_made", False),
    booking_id=_call_session.get("booking_id"),
    cancellation_made=_call_session.get("cancellation_made", False),
    transferred_to_staff=False,  # not implemented
    unanswered_question_text=_call_session.get("last_unanswered_topic"),
)
```

Note: `_call_session` is the per-call closure dict introduced in Story 017.

**Fix 1e — `GolflerClient.log_call_to_pos()` in `golfler_client.py`**:

```python
async def log_call_to_pos(
    self,
    *,
    club_id: int,
    course_id: int,
    call_sid: str,
    caller_number: str,
    duration_secs: int | None,
    call_status: str,
    ended_at: str | None,          # ISO-8601 UTC
    booking_made: bool,
    booking_id: int | None,
    cancellation_made: bool,
    transferred_to_staff: bool,
    unanswered_question_text: str | None,
) -> None:
    payload = {
        "ClubId":                  club_id,
        "CourseId":                course_id,
        "CallSid":                 call_sid,
        "CallerNumber":            caller_number,
        "DurationSecs":            duration_secs,
        "CallStatus":              call_status,
        "EndedAt":                 ended_at,
        "BookingMade":             booking_made,
        "BookingId":               booking_id,
        "CancellationMade":        cancellation_made,
        "TransferredToStaff":      transferred_to_staff,
        "UnansweredQuestionText":  unanswered_question_text,
    }
    url = f"{self._base_url}/api/IVR/LogCallOutcome"
    async with self._session.post(url, json=payload, timeout=aiohttp.ClientTimeout(total=10)) as resp:
        resp.raise_for_status()
```

**Fix 1f — Wire POS POST in `ivr_webhook.py` — `handle_call_status()`:**

The Twilio status callback fires after the call ends. It already calls `finalize_call()` with duration and status. After that returns, we read the outcome from the now-complete local `CallLog` row and POST to POS.

```python
# In handle_call_status(), after finalize_call():
try:
    async with get_db() as db:
        row = await db.execute(
            select(CallLog).where(CallLog.call_sid == call_sid)
        )
        log = row.scalar_one_or_none()
    if log:
        await golfler_client_for(log.club_id, log.course_id).log_call_to_pos(
            club_id=log.club_id,
            course_id=log.course_id,
            call_sid=log.call_sid,
            caller_number=log.caller_number,
            duration_secs=log.duration_secs,
            call_status=log.call_status,
            ended_at=log.ended_at.isoformat() + "Z" if log.ended_at else None,
            booking_made=log.booking_made,
            booking_id=log.booking_id,
            cancellation_made=log.cancellation_made,
            transferred_to_staff=log.transferred_to_staff,
            unanswered_question_text=log.unanswered_question_text,
        )
except Exception as e:
    logger.error("[handle_call_status] POS log failed call_sid=%s: %s", call_sid, e)
    # AC4: failure logged; call outcome already recorded locally — no re-raise
```

`golfler_client_for(club_id, course_id)` is the existing helper that resolves a `GolflerClient` instance from the registry for the appropriate environment.

---

### Gap 3 — AC2 + AC3: No GolferWebAPI endpoint or `GF_IVR_CallLog` table

**No IVR files exist in `D:\project\golfler_asp_2` at all.** All three sub-items below are new work.

**Fix 3a — SQL Server migration — create `GF_IVR_CallLog`:**

```sql
CREATE TABLE GF_IVR_CallLog (
    Id                      BIGINT        IDENTITY(1,1) PRIMARY KEY,
    ClubId                  BIGINT        NOT NULL,
    CourseId                BIGINT        NOT NULL,
    CallSid                 NVARCHAR(64)  NOT NULL,
    CallerNumber            NVARCHAR(32)  NOT NULL DEFAULT '',
    DurationSecs            INT           NULL,
    CallStatus              NVARCHAR(32)  NOT NULL DEFAULT '',
    EndedAt                 DATETIME2     NULL,
    BookingMade             BIT           NOT NULL DEFAULT 0,
    BookingId               BIGINT        NULL,
    CancellationMade        BIT           NOT NULL DEFAULT 0,
    TransferredToStaff      BIT           NOT NULL DEFAULT 0,
    UnansweredQuestionText  NVARCHAR(512) NULL,
    CallerNumberMaskedAt    DATETIME2     NULL,   -- set when 90-day masking runs (AC5)
    CreatedAt               DATETIME2     NOT NULL DEFAULT GETUTCDATE(),
    UpdatedAt               DATETIME2     NOT NULL DEFAULT GETUTCDATE()
);

CREATE UNIQUE INDEX UX_IVR_CallLog_CallSid
    ON GF_IVR_CallLog (CallSid);                         -- AC3 upsert key

CREATE INDEX IX_IVR_CallLog_ClubId_EndedAt
    ON GF_IVR_CallLog (ClubId, EndedAt DESC);           -- AC6

CREATE INDEX IX_IVR_CallLog_CourseId_EndedAt
    ON GF_IVR_CallLog (CourseId, EndedAt DESC);         -- AC6
```

**Fix 3b — New model/DTO file** (`PosApi/Models/IvrCallLogModel.cs`):

```csharp
using System;

namespace GolferWebAPI.Models
{
    public class IvrCallLogRequest
    {
        public long    ClubId                 { get; set; }
        public long    CourseId               { get; set; }
        public string  CallSid                { get; set; }
        public string  CallerNumber           { get; set; }
        public int?    DurationSecs           { get; set; }
        public string  CallStatus             { get; set; }
        public string  EndedAt                { get; set; }   // ISO-8601 UTC
        public bool    BookingMade            { get; set; }
        public long?   BookingId              { get; set; }
        public bool    CancellationMade       { get; set; }
        public bool    TransferredToStaff     { get; set; }
        public string  UnansweredQuestionText { get; set; }
    }
}
```

**Fix 3c — New controller or action** (`PosApi/Controllers/IVRController.cs` or added to an existing IVR settings controller):

```csharp
[HttpPost("LogCallOutcome")]
[Route("api/IVR/LogCallOutcome")]
public IActionResult LogCallOutcome([FromBody] IvrCallLogRequest req)
{
    if (string.IsNullOrEmpty(req?.CallSid))
        return BadRequest("CallSid is required");

    try
    {
        using (var conn = OpenConnection())
        using (var cmd = new SqlCommand(@"
            MERGE GF_IVR_CallLog AS target
            USING (SELECT @callSid AS CallSid) AS src
            ON target.CallSid = src.CallSid
            WHEN MATCHED THEN
                UPDATE SET
                    ClubId                = @clubId,
                    CourseId              = @courseId,
                    CallerNumber          = @callerNumber,
                    DurationSecs          = @durationSecs,
                    CallStatus            = @callStatus,
                    EndedAt               = @endedAt,
                    BookingMade           = @bookingMade,
                    BookingId             = @bookingId,
                    CancellationMade      = @cancellationMade,
                    TransferredToStaff    = @transferredToStaff,
                    UnansweredQuestionText= @unansweredText,
                    UpdatedAt             = GETUTCDATE()
            WHEN NOT MATCHED THEN
                INSERT (ClubId, CourseId, CallSid, CallerNumber, DurationSecs,
                        CallStatus, EndedAt, BookingMade, BookingId,
                        CancellationMade, TransferredToStaff, UnansweredQuestionText,
                        CreatedAt, UpdatedAt)
                VALUES (@clubId, @courseId, @callSid, @callerNumber, @durationSecs,
                        @callStatus, @endedAt, @bookingMade, @bookingId,
                        @cancellationMade, @transferredToStaff, @unansweredText,
                        GETUTCDATE(), GETUTCDATE());
        ", conn))
        {
            cmd.Parameters.AddWithValue("@clubId",          req.ClubId);
            cmd.Parameters.AddWithValue("@courseId",         req.CourseId);
            cmd.Parameters.AddWithValue("@callSid",          req.CallSid);
            cmd.Parameters.AddWithValue("@callerNumber",     req.CallerNumber ?? "");
            cmd.Parameters.AddWithValue("@durationSecs",     (object)req.DurationSecs ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@callStatus",       req.CallStatus ?? "");
            cmd.Parameters.AddWithValue("@endedAt",          string.IsNullOrEmpty(req.EndedAt)
                                                             ? (object)DBNull.Value
                                                             : DateTime.Parse(req.EndedAt).ToUniversalTime());
            cmd.Parameters.AddWithValue("@bookingMade",      req.BookingMade);
            cmd.Parameters.AddWithValue("@bookingId",        (object)req.BookingId ?? DBNull.Value);
            cmd.Parameters.AddWithValue("@cancellationMade", req.CancellationMade);
            cmd.Parameters.AddWithValue("@transferredToStaff", req.TransferredToStaff);
            cmd.Parameters.AddWithValue("@unansweredText",   (object)req.UnansweredQuestionText ?? DBNull.Value);
            cmd.ExecuteNonQuery();
        }
        return Ok(new { Status = 1, Message = "Call outcome logged" });
    }
    catch (Exception ex)
    {
        // Log but return 500 so the Voice Agent retries / records the failure
        return StatusCode(500, new { Status = 0, Message = ex.Message });
    }
}
```

---

### Gap 4 — AC5: No 90-day caller number masking job

No background job or scheduled task exists anywhere. This requires an APScheduler job in the LooperVoice server that runs nightly and masks `caller_number` in **both** the local `call_log` table and the POS `GF_IVR_CallLog` table.

**Fix 4a — APScheduler task** (add to `main.py` or a new `server/jobs/masking_job.py`):

```python
# server/jobs/masking_job.py
import logging
from datetime import datetime, timedelta
from sqlalchemy import update, text

from database import get_session_factory
from models import CallLog

logger = logging.getLogger(__name__)

MASK_AFTER_DAYS = 90


async def mask_old_caller_numbers() -> None:
    """Mask caller_number to last 4 digits for calls older than 90 days."""
    cutoff = datetime.utcnow() - timedelta(days=MASK_AFTER_DAYS)
    try:
        async with get_session_factory()() as session:
            async with session.begin():
                # Local call_log table
                result = await session.execute(
                    update(CallLog)
                    .where(
                        CallLog.started_at < cutoff,
                        CallLog.caller_number.not_like("****%"),   # skip already masked
                    )
                    .values(
                        caller_number=text(
                            "CONCAT('****', RIGHT(caller_number, 4))"
                        )
                    )
                )
                logger.info("[masking_job] masked %d local call_log rows", result.rowcount)
    except Exception as e:
        logger.error("[masking_job] local masking failed: %s", e)
```

**Fix 4b — POS-side masking:** The Voice Agent POSTs masked updates to a separate GolferWebAPI endpoint, OR the masking runs as a SQL Server job on the POS DB directly. Simplest approach: add a lightweight `POST /api/IVR/MaskOldCallerNumbers` endpoint on the POS that the Python job calls after masking its own rows.

Alternative if a POS-side scheduled task is preferred: add a SQL Server Agent job running nightly:

```sql
UPDATE GF_IVR_CallLog
SET CallerNumber = CONCAT('****', RIGHT(CallerNumber, 4)),
    CallerNumberMaskedAt = GETUTCDATE()
WHERE EndedAt < DATEADD(DAY, -90, GETUTCDATE())
  AND CallerNumberMaskedAt IS NULL;
```

**Fix 4c — Register job in `main.py`:**

```python
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from jobs.masking_job import mask_old_caller_numbers

scheduler = AsyncIOScheduler()
scheduler.add_job(mask_old_caller_numbers, "cron", hour=2, minute=0)  # 2 AM UTC daily

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler.start()
    yield
    scheduler.shutdown()
```

---

### Gap 5 — AC6: No club_id index; no POS query endpoint; no Angular call log view

**Fix 5a — `club_id` index** is covered in Gap 2 (Fix 1a + migration 0016).

**Fix 5b — GolferWebAPI query endpoint:**

```csharp
[HttpGet]
[Route("api/IVR/CallLogs")]
public IActionResult GetCallLogs(long clubId, long? courseId, string from, string to)
{
    DateTime fromDate = string.IsNullOrEmpty(from)
        ? DateTime.UtcNow.AddDays(-30)
        : DateTime.Parse(from).ToUniversalTime();
    DateTime toDate = string.IsNullOrEmpty(to)
        ? DateTime.UtcNow
        : DateTime.Parse(to).ToUniversalTime();

    var results = new List<object>();
    using (var conn = OpenConnection())
    using (var cmd = new SqlCommand(@"
        SELECT Id, ClubId, CourseId, CallSid, CallerNumber, DurationSecs,
               CallStatus, EndedAt, BookingMade, BookingId,
               CancellationMade, TransferredToStaff, UnansweredQuestionText,
               CreatedAt
        FROM GF_IVR_CallLog
        WHERE ClubId = @clubId
          AND (@courseId IS NULL OR CourseId = @courseId)
          AND EndedAt >= @from
          AND EndedAt <= @to
        ORDER BY EndedAt DESC
    ", conn))
    {
        cmd.Parameters.AddWithValue("@clubId",   clubId);
        cmd.Parameters.AddWithValue("@courseId", (object)courseId ?? DBNull.Value);
        cmd.Parameters.AddWithValue("@from",     fromDate);
        cmd.Parameters.AddWithValue("@to",       toDate);

        using (var reader = cmd.ExecuteReader())
        {
            while (reader.Read())
            {
                results.Add(new {
                    Id             = reader.GetInt64(0),
                    ClubId         = reader.GetInt64(1),
                    CourseId       = reader.GetInt64(2),
                    CallSid        = reader.GetString(3),
                    CallerNumber   = reader.GetString(4),
                    DurationSecs   = reader.IsDBNull(5)  ? (int?)null   : reader.GetInt32(5),
                    CallStatus     = reader.GetString(6),
                    EndedAt        = reader.IsDBNull(7)  ? (DateTime?)null : reader.GetDateTime(7),
                    BookingMade    = reader.GetBoolean(8),
                    BookingId      = reader.IsDBNull(9)  ? (long?)null  : reader.GetInt64(9),
                    CancellationMade    = reader.GetBoolean(10),
                    TransferredToStaff  = reader.GetBoolean(11),
                    UnansweredQuestionText = reader.IsDBNull(12) ? null : reader.GetString(12),
                    CreatedAt      = reader.GetDateTime(13),
                });
            }
        }
    }
    return Ok(new { Status = 1, Record = results });
}
```

---

## Current Flow (Annotated)

```
Call ends
    │
    Twilio sends status callback
    │
    POST /ivr/status/{pos_course_id}  ← handle_call_status()
    │   finalize_call(call_sid, status, duration_secs, ended_at)
    │   └─ Updates local CallLog: call_status, duration_secs, ended_at   ← AC4 ✅ (try/except)
    │                                                                     ← No POS POST ❌ AC1
    │
    run_bot() completes independently (Pipecat runner returns)
    │   └─ _call_session has: booking_made, cancellation_made, etc.
    │   └─ No record_call_outcome() call exists                           ← AC1 ❌ Missing
    │
    GolferWebAPI: no /api/IVR/LogCallOutcome endpoint                     ← AC2 ❌ Missing
    GF_IVR_CallLog table: does not exist                                  ← AC3 ❌ Missing
    90-day masking job: does not exist                                    ← AC5 ❌ Missing
    POS-side query: no endpoint                                           ← AC6 ⚠️ Partial
```

**After all fixes:**

```
Call ends
    │
    run_bot() completes
    │   call_log_service.record_call_outcome(call_sid, _call_session flags)
    │   └─ DB UPDATE: booking_made, booking_id, cancellation_made, etc.  ← AC1 prep
    │
    Twilio sends status callback
    │
    POST /ivr/status/{pos_course_id}  ← handle_call_status()
    │   finalize_call(call_sid, status, duration, ended_at)
    │   └─ Updates local CallLog: call_status, duration_secs, ended_at
    │
    SELECT full CallLog row by call_sid
    │
    golfler_client.log_call_to_pos(all fields)                            ← AC1 ✅
    │   └─ POST /api/IVR/LogCallOutcome  →  MERGE GF_IVR_CallLog         ← AC2 + AC3 ✅
    │   └─ try/except → logger.error(), no re-raise                       ← AC4 ✅
    │
    Nightly APScheduler job (2 AM UTC)
    │   mask_old_caller_numbers() → masks local + POS rows > 90 days     ← AC5 ✅
    │
    GET /api/IVR/CallLogs?clubId=&courseId=&from=&to=                    ← AC6 ✅
```

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `server/models/call_log.py` | Remove duplicate `stt_cost_usd` at line 30 (BUG fix) | — |
| 2 | `server/models/call_log.py` | Add 5 outcome columns + `club_id` index | AC1, AC6 |
| 3 | `server/alembic/versions/0016_add_call_outcome_columns.py` | New migration | AC1, AC6 |
| 4 | `server/services/call_log_service.py` | Add `record_call_outcome()` method | AC1 |
| 5 | `server/bot.py` | After `runner.run()`: call `record_call_outcome(call_sid, _call_session)` | AC1 |
| 6 | `server/golfler_client.py` | Add `log_call_to_pos()` async method | AC1 |
| 7 | `server/routers/ivr_webhook.py` — `handle_call_status()` | After `finalize_call()`: read CallLog from DB, call `log_call_to_pos()`, wrap in try/except | AC1, AC4 |
| 8 | SQL Server migration | Create `GF_IVR_CallLog` table + indexes | AC2, AC3, AC6 |
| 9 | `PosApi/Models/IvrCallLogModel.cs` (new file) | `IvrCallLogRequest` DTO | AC2 |
| 10 | `PosApi/Controllers/IVRController.cs` (new or extend) | `POST /api/IVR/LogCallOutcome` — MERGE upsert | AC2, AC3 |
| 11 | `PosApi/Controllers/IVRController.cs` | `GET /api/IVR/CallLogs` query endpoint | AC6 |
| 12 | `server/jobs/masking_job.py` (new file) | `mask_old_caller_numbers()` async job | AC5 |
| 13 | `server/main.py` | Register APScheduler + add masking job at 2 AM UTC | AC5 |
| 14 | SQL Server Agent Job (POS DB) | Nightly masking of `GF_IVR_CallLog.CallerNumber` rows > 90 days | AC5 |

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Voice Agent sends full outcome payload to POS on call end | ✅ After items 2–7 |
| AC2 | POS persists call log record | ✅ After items 8–10 |
| AC3 | Existing record updated if same Twilio call reference | ✅ After item 10 (MERGE on CallSid) |
| AC4 | POS logging failure logged but does not affect call outcome | ✅ After item 7 (try/except wrapper) |
| AC5 | Caller numbers masked to last 4 digits after 90 days | ✅ After items 12–14 |
| AC6 | Call records queryable by club, course, and date range | ✅ After items 2, 3, 11 (local: existing indexes + club_id index; POS: new query endpoint) |
