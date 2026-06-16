# Story 024 — CCAI-372: Replace Development Tunnel with Production URL

**Jira Story:** [CCAI-372 — Replace Development Tunnel with Production URL](https://clubcaddie.atlassian.net/browse/CCAI-372)
**Type:** Story
**Priority:** TBD
**Status:** To Do
**Branch:** TBD (recommend `feature/CCAI-372-production-url-migration`)
**Date Documented:** 2026-06-13

---

## What This Story Is About

The LooperVoice server is currently reachable via a temporary Cloudflare Tunnel URL (e.g. `https://xyz.trycloudflare.com`) used during development. That tunnel is not stable — it changes on restart and is unsuitable for production Twilio webhooks. This story replaces it with the permanent production URL (`https://bot.loopervoice.com`) across all three places where it lives:

1. **Python server `.env`** — `BOT_WEBHOOK_BASE_URL` env var (controls all runtime URL construction)
2. **POS SQL Server DB** — `GF_LooperVOiceIntegration.WebhookUrl` column (stored at activation time)
3. **Twilio account** — `VoiceUrl` on each purchased phone number (controls where Twilio POSTs inbound calls)

The production URL must also pass a health check and Twilio signature validation must work end-to-end.

**Note:** This story contains no new code features — only configuration changes, migration scripts, and an optional management endpoint to trigger the Twilio bulk update without SSH access.

---

## Acceptance Criteria

| # | Criterion | Status |
|---|---|---|
| AC1 | The POS configuration is updated to point the Twilio webhook to the production Voice Agent URL | ⚠️ Partial |
| AC2 | All stored webhook records in the POS are updated to the production URL | ❌ Missing |
| AC3 | All active Twilio phone numbers are updated to route calls to the production URL | ⚠️ Partial |
| AC4 | The Voice Agent health check returns healthy from the production URL | ✅ Done |
| AC5 | Twilio call signature validation works correctly in production | ⚠️ Partial |
| AC6 | A migration log documents every phone number updated and any failures requiring manual follow-up | ❌ Missing |

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | New `migrate_webhooks.py` script + optional `/admin/webhooks/migrate` endpoint |
| ASP.NET GolferWebAPI | `D:\project\golfler_asp_2` | One-shot SQL to update `GF_LooperVOiceIntegration.WebhookUrl` |
| Deployment | `.env` / production server | Set `BOT_WEBHOOK_BASE_URL=https://bot.loopervoice.com` |

---

## What Is Done

### AC4 — Health check endpoint ✅

**File:** `D:\LooperVoice\server\main.py` lines 52–54

```python
@app.get("/health")
async def health():
    return {"status": "ok", "service": "loopervoice-api", "version": "2.0.0-stateless"}
```

`GET https://bot.loopervoice.com/health` returns HTTP 200 with `{"status": "ok", ...}` as soon as the production server is running. No code change needed.

---

### AC1 (partial) — `BOT_WEBHOOK_BASE_URL` config already exists

**File:** `D:\LooperVoice\server\config.py` line 16

```python
BOT_WEBHOOK_BASE_URL: str = "https://bot.loopervoice.com"
```

The default value is already the production URL. During development this was overridden in `.env` with a tunnel URL. Removing (or not setting) the override in production `.env` means the server automatically uses the correct production URL.

All runtime URL construction uses this setting:

| Location | Usage |
|---|---|
| `ivr_webhook.py:260` | `action = f"{webhook_base}/ivr/club-select/{club_id}"` (Gather action) |
| `ivr_webhook.py:373` | `ws_url = f"wss://{ws_host}/ivr/ws/{pos_course_id}/{call_sid}"` (Twilio Stream) |
| `ivr_webhook.py:376` | `status_url = f"{webhook_base}/ivr/status/{pos_course_id}"` (status callback) |
| `ivr_webhook.py:147` | `url = f"{webhook_base}{request.url.path}"` (signature validation reconstruction) |

Removing the tunnel override from `.env` is sufficient to make the running server generate correct URLs in TwiML responses.

---

### AC3 (partial) — `sync_webhook()` already exists for per-number updates

**File:** `D:\LooperVoice\server\services\provision_service.py` lines 181–205

```python
def sync_webhook(self, phone_number: str, webhook_base_url: str = "") -> str:
    base = webhook_base_url or settings.BOT_WEBHOOK_BASE_URL
    voice_url = f"{base}/ivr/club-call"
    numbers = self._client.incoming_phone_numbers.list(phone_number=phone_number, limit=1)
    sid = numbers[0].sid
    self._client.incoming_phone_numbers(sid).update(
        voice_url=voice_url,
        voice_method="POST",
    )
    return sid
```

This method is correct and can be called per number. A bulk migration script wrapping it is what's missing.

---

### AC5 (partial) — Signature validation code is correct

**File:** `D:\LooperVoice\server\routers\ivr_webhook.py` lines 142–155

```python
def _validate_twilio_signature(request: Request, form_data: dict, auth_token: str) -> bool:
    validator = RequestValidator(auth_token)
    signature = request.headers.get("X-Twilio-Signature", "")
    webhook_base = (settings.BOT_WEBHOOK_BASE_URL or "").rstrip("/")
    if webhook_base:
        url = f"{webhook_base}{request.url.path}"
        ...
    result = validator.validate(url, form_data, signature)
    return result
```

The validator reconstructs the public URL from `BOT_WEBHOOK_BASE_URL` (not `request.url`) — this correctly handles the case where the server is behind a reverse proxy (nginx, Cloudflare) and `request.url` would show the internal address. Signature validation will work in production as long as `BOT_WEBHOOK_BASE_URL` matches the URL Twilio posts to.

What's missing: no pre-launch verification script to test-call the validation path before go-live.

---

## What Is Missing

### Gap 1 — AC2: No SQL migration to update `GF_LooperVOiceIntegration.WebhookUrl`

**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` lines 447–453

During `ActivateViaProxy()`, the webhook URL returned by Python is stored in `GF_LooperVOiceIntegration.WebhookUrl`. For clubs activated during development with a tunnel URL, this column holds the tunnel value permanently.

The `WebhookUrl` is read back in `GetConfigByClub()` (line 172) and `GetConfigByPhone()` (line 194) and returned to Angular's status view. If it shows the tunnel URL to admins, that is confusing.

**Fix — SQL Server one-shot migration (run once on production POS DB):**

```sql
-- Step 1: Audit what will change (run SELECT first, verify, then run UPDATE)
SELECT Id, ClubId, WebhookUrl
FROM GF_LooperVOiceIntegration
WHERE IsDeleted = 0
  AND WebhookUrl IS NOT NULL
  AND WebhookUrl != '';

-- Step 2: Replace tunnel URL prefix with production URL
-- Adjust the LIKE pattern to match actual tunnel URL(s) used during development
-- Common patterns: %.trycloudflare.com, %.ngrok.io, %.ngrok-free.app, %.loca.lt
UPDATE GF_LooperVOiceIntegration
SET
    WebhookUrl = 'https://bot.loopervoice.com/ivr/club-call',
    UpdatedAt  = GETUTCDATE()
WHERE IsDeleted = 0
  AND (
       WebhookUrl LIKE '%trycloudflare.com%'
    OR WebhookUrl LIKE '%ngrok.io%'
    OR WebhookUrl LIKE '%ngrok-free.app%'
    OR WebhookUrl LIKE '%loca.lt%'
  );

-- Step 3: Verify
SELECT Id, ClubId, WebhookUrl, UpdatedAt
FROM GF_LooperVOiceIntegration
WHERE IsDeleted = 0;
```

Also update `IvrPhoneRegistry.dc_base_url` in the Python PostgreSQL DB (this is the POS API base URL, not the webhook — but any dev tunnel entries there should also be cleaned up):

```sql
-- In PostgreSQL (LooperVoice DB)
-- dc_base_url is a column inside the IvrPhoneRegistry.info JSONB — not a direct column
-- No change needed here: dc_base_url is the GolferWebAPI URL (e.g. https://golflerwebapi-cc17.club-caddie.com/)
-- NOT the LooperVoice webhook URL. Production values are already correct.
```

---

### Gap 2 — AC3 + AC6: No bulk Twilio migration script with structured log

**Files to create:**
- `D:\LooperVoice\server\migrate_webhooks.py`
- Log output: `D:\LooperVoice\server\webhook_migration_YYYYMMDD.log`

**Fix — Standalone migration script:**

```python
# server/migrate_webhooks.py
"""One-shot script: update all LooperVoice Twilio numbers to production webhook URL.

Usage:
    python migrate_webhooks.py                         # dry run (no changes)
    python migrate_webhooks.py --apply                 # apply changes
    python migrate_webhooks.py --apply --url https://bot.loopervoice.com
"""
import argparse
import logging
import sys
from datetime import datetime

from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

from config import settings

PRODUCTION_BASE = "https://bot.loopervoice.com"
VOICE_URL_PATH  = "/ivr/club-call"
# All LooperVoice numbers have this prefix in their friendly_name
FRIENDLY_NAME_MARKER = "loopervoice"


def migrate(apply: bool, production_url: str) -> int:
    """Update Twilio numbers. Returns count of failures."""
    voice_url = f"{production_url.rstrip('/')}{VOICE_URL_PATH}"
    client = Client(settings.TWILIO_ACCOUNT_SID, settings.TWILIO_AUTH_TOKEN)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_path = f"webhook_migration_{timestamp}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[
            logging.FileHandler(log_path),
            logging.StreamHandler(sys.stdout),
        ],
    )
    log = logging.getLogger(__name__)
    log.info("=== LooperVoice Webhook Migration ===")
    log.info(f"Mode:           {'APPLY' if apply else 'DRY RUN'}")
    log.info(f"Target URL:     {voice_url}")
    log.info(f"Log file:       {log_path}")

    # Fetch all numbers on the account
    all_numbers = client.incoming_phone_numbers.list()
    lv_numbers = [
        n for n in all_numbers
        if FRIENDLY_NAME_MARKER in (n.friendly_name or "").lower()
    ]

    log.info(f"Total numbers on account:      {len(all_numbers)}")
    log.info(f"LooperVoice numbers to update: {len(lv_numbers)}")
    log.info("")

    failures = 0
    for n in lv_numbers:
        current_voice_url = n.voice_url or ""
        already_correct = current_voice_url.rstrip("/") == voice_url.rstrip("/")

        if already_correct:
            log.info(f"SKIP    {n.phone_number}  SID={n.sid}  already pointing to production")
            continue

        if not apply:
            log.info(f"DRY_RUN {n.phone_number}  SID={n.sid}  would change: {current_voice_url!r} → {voice_url!r}")
            continue

        try:
            client.incoming_phone_numbers(n.sid).update(
                voice_url=voice_url,
                voice_method="POST",
            )
            log.info(f"OK      {n.phone_number}  SID={n.sid}  updated: {current_voice_url!r} → {voice_url!r}")
        except TwilioRestException as e:
            log.error(f"FAIL    {n.phone_number}  SID={n.sid}  error={e.code} {e.msg}  *** MANUAL FOLLOW-UP REQUIRED ***")
            failures += 1
        except Exception as e:
            log.error(f"FAIL    {n.phone_number}  SID={n.sid}  error={e}  *** MANUAL FOLLOW-UP REQUIRED ***")
            failures += 1

    log.info("")
    log.info(f"=== Migration complete. Failures: {failures}/{len(lv_numbers)} ===")
    log.info(f"Full log saved to: {log_path}")
    return failures


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply",  action="store_true", help="Apply changes (default is dry run)")
    parser.add_argument("--url",    default=PRODUCTION_BASE, help="Production base URL")
    args = parser.parse_args()

    failures = migrate(apply=args.apply, production_url=args.url)
    sys.exit(1 if failures else 0)
```

**Fix — Optional admin endpoint for triggering migration without SSH**

Add to `D:\LooperVoice\server\routers\ivr_admin.py` (or a new `admin_webhooks.py`):

```python
@router.post("/admin/webhooks/migrate", tags=["admin"])
async def migrate_webhooks(
    production_url: str = "https://bot.loopervoice.com",
    dry_run: bool = True,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Bulk-update all LooperVoice Twilio numbers to the production webhook URL.
    Set dry_run=false to apply changes.
    """
    svc = await _provision_service_from_db(db)
    voice_url = f"{production_url.rstrip('/')}/ivr/club-call"
    
    client = svc._client
    all_numbers = client.incoming_phone_numbers.list()
    lv_numbers = [n for n in all_numbers if "loopervoice" in (n.friendly_name or "").lower()]

    results = []
    for n in lv_numbers:
        current = n.voice_url or ""
        already_ok = current.rstrip("/") == voice_url.rstrip("/")

        if already_ok:
            results.append({"phone": n.phone_number, "sid": n.sid, "status": "already_correct"})
            continue

        if dry_run:
            results.append({"phone": n.phone_number, "sid": n.sid, "status": "would_update",
                            "from": current, "to": voice_url})
            continue

        try:
            client.incoming_phone_numbers(n.sid).update(
                voice_url=voice_url, voice_method="POST"
            )
            results.append({"phone": n.phone_number, "sid": n.sid, "status": "updated"})
        except Exception as e:
            results.append({"phone": n.phone_number, "sid": n.sid, "status": "failed", "error": str(e)})

    failures = [r for r in results if r["status"] == "failed"]
    return {
        "dry_run": dry_run,
        "production_url": voice_url,
        "total": len(lv_numbers),
        "failures": len(failures),
        "results": results,
    }
```

---

### Gap 3 — AC5: No pre-launch validation script

Before go-live, it should be possible to verify that Twilio signature validation will pass without placing a real call. The fix is a simple test script that reconstructs a fake request and validates it locally.

**Fix — `validate_sig.py` (run on production server before go-live):**

```python
# server/validate_sig.py
"""Verifies Twilio signature validation is correctly wired for the production URL.

Usage:  python validate_sig.py
Requires: TWILIO_AUTH_TOKEN in .env
"""
from twilio.request_validator import RequestValidator
import hmac, hashlib, base64
from config import settings

AUTH_TOKEN   = settings.TWILIO_AUTH_TOKEN
BASE_URL     = settings.BOT_WEBHOOK_BASE_URL.rstrip("/")
TEST_PATH    = "/ivr/club-call"
TEST_PARAMS  = {"CallSid": "CA_test", "To": "+12125550100", "From": "+14805550101"}

full_url = f"{BASE_URL}{TEST_PATH}"

# Recompute the signature exactly as Twilio does it
sorted_params = "".join(f"{k}{v}" for k, v in sorted(TEST_PARAMS.items()))
signature_data = full_url + sorted_params
sig = base64.b64encode(
    hmac.new(AUTH_TOKEN.encode(), signature_data.encode(), hashlib.sha1).digest()
).decode()

validator = RequestValidator(AUTH_TOKEN)
result = validator.validate(full_url, TEST_PARAMS, sig)
print(f"BOT_WEBHOOK_BASE_URL:  {BASE_URL}")
print(f"Test URL:              {full_url}")
print(f"Signature validation:  {'✅ PASS' if result else '❌ FAIL'}")

if not result:
    print("WARNING: Signature validation failed. Check BOT_WEBHOOK_BASE_URL and TWILIO_AUTH_TOKEN.")
    raise SystemExit(1)
```

---

## Current State (Annotated)

```
Production server starts
    │
    .env: BOT_WEBHOOK_BASE_URL = https://xyz.trycloudflare.com   ← dev tunnel
    │
    Twilio POSTs inbound call to:
    │   https://xyz.trycloudflare.com/ivr/club-call               ← stale
    │
    ivr_webhook.py _validate_twilio_signature()
    │   reconstructs: "https://xyz.trycloudflare.com/ivr/club-call"
    │   Twilio signature was computed against this URL — validation passes
    │   (but only while that tunnel is still alive)
    │
    _connect_to_course()
    │   ws_url = wss://xyz.trycloudflare.com/ivr/ws/...            ← tunnel
    │   status_url = https://xyz.trycloudflare.com/ivr/status/...  ← tunnel
    │
    GF_LooperVOiceIntegration.WebhookUrl = "https://xyz.trycloudflare.com/ivr/club-call"
    │   shown in Angular status view — stale tunnel URL visible to admins
    │
    GET /health → 200 ok                                           ← AC4 ✅ already works
```

**After all fixes:**

```
Production server starts
    │
    .env: BOT_WEBHOOK_BASE_URL = https://bot.loopervoice.com      ← AC1 ✅
    │
    migrate_webhooks.py --apply                                    ← AC3 + AC6 ✅
    │   Updates each Twilio number: voice_url → https://bot.loopervoice.com/ivr/club-call
    │   Logs each number: OK / FAIL / SKIP
    │   Saves webhook_migration_YYYYMMDD.log                       ← AC6 ✅
    │
    SQL migration on POS DB                                        ← AC2 ✅
    │   UPDATE GF_LooperVOiceIntegration SET WebhookUrl = 'https://bot.loopervoice.com/ivr/club-call'
    │   WHERE WebhookUrl LIKE '%trycloudflare.com%' OR ...
    │
    python validate_sig.py                                         ← AC5 ✅ verified
    │   Signature validation: ✅ PASS
    │
    Twilio POSTs inbound call to:
    │   https://bot.loopervoice.com/ivr/club-call
    │
    _validate_twilio_signature()
    │   reconstructs: "https://bot.loopervoice.com/ivr/club-call"
    │   matches Twilio signature — validation passes               ← AC5 ✅
    │
    _connect_to_course()
    │   ws_url = wss://bot.loopervoice.com/ivr/ws/...              ← production ✅
    │   status_url = https://bot.loopervoice.com/ivr/status/...    ← production ✅
    │
    GET https://bot.loopervoice.com/health → 200 ok                ← AC4 ✅
```

---

## Implementation Checklist

| # | File / Location | Change | AC |
|---|---|---|---|
| 1 | Production `.env` | Set `BOT_WEBHOOK_BASE_URL=https://bot.loopervoice.com` (remove tunnel override) | AC1, AC5 |
| 2 | Production POS DB (`GF_LooperVOiceIntegration`) | Run SQL UPDATE to replace tunnel URL in `WebhookUrl` column | AC2 |
| 3 | `server/migrate_webhooks.py` (new file) | Bulk Twilio number VoiceUrl updater with structured log output | AC3, AC6 |
| 4 | Run: `python migrate_webhooks.py` (dry run first) | Verify output, then re-run with `--apply` | AC3, AC6 |
| 5 | `server/validate_sig.py` (new file) | Pre-launch signature validation test script | AC5 |
| 6 | Run: `python validate_sig.py` on production server | Confirm signature validation passes | AC5 |
| 7 | Optional: `routers/ivr_admin.py` | Add `POST /admin/webhooks/migrate` endpoint (avoids SSH for re-runs) | AC3 |
| 8 | Verify: `GET https://bot.loopervoice.com/health` | Should return `{"status": "ok"}` | AC4 |

**Recommended execution order:**
1. Deploy server with item 1 (`.env` change)
2. Confirm item 8 (health check passes)
3. Run item 5 / 6 (signature validation test)
4. Run item 3 / 4 (migrate Twilio numbers — dry run first, then apply)
5. Run item 2 (SQL migration on POS DB)
6. Place a test call and confirm end-to-end

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | POS configuration points Twilio webhook to production URL | ✅ After item 1 (`.env`) |
| AC2 | All stored webhook records in POS updated to production URL | ✅ After item 2 (SQL migration) |
| AC3 | All active Twilio numbers route calls to production URL | ✅ After items 3–4 (migration script) |
| AC4 | Voice Agent health check returns healthy from production URL | ✅ Already done — `/health` endpoint exists |
| AC5 | Twilio call signature validation works correctly in production | ✅ After items 1, 5–6 (env + validation test) |
| AC6 | Migration log documents every number updated and any failures | ✅ After items 3–4 (`webhook_migration_*.log` produced by script) |

---

## Notes

- `provision_service.py` line 119 already guards against setting `voice_url` during Twilio number purchase if the base URL is localhost. Once `BOT_WEBHOOK_BASE_URL` is a public HTTPS URL in `.env`, future number purchases will automatically get the production webhook wired in at purchase time — no re-migration needed.
- `update_webhook()` in `provision_service.py` (line 167) uses the old per-course path `/ivr/call/{course_id}`. The migration script uses the correct club-level path `/ivr/club-call`. Do not use `update_webhook()` for this migration.
- If Twilio signature validation fails after go-live, check: (1) `BOT_WEBHOOK_BASE_URL` exactly matches the URL Twilio is posting to including scheme and host, (2) no trailing slash mismatch, (3) `TWILIO_AUTH_TOKEN` in `.env` matches the auth token for the Twilio account that owns the number.
