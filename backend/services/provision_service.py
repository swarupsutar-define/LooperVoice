from loguru import logger
from twilio.base.exceptions import TwilioException, TwilioRestException
from twilio.rest import Client

from config import settings


class ProvisioningError(Exception):
    def __init__(self, message: str, error_code: int | None = None):
        super().__init__(message)
        self.error_code = error_code


# Fake numbers returned when TWILIO_MOCK_MODE=true — lets devs test the full
# Angular UI flow without real Twilio credentials.
_MOCK_NUMBERS = {
    "480": [
        {"phone_number": "+14805550101", "friendly_number": "(480) 555-0101", "locality": "Phoenix", "region": "AZ"},
        {"phone_number": "+14805550102", "friendly_number": "(480) 555-0102", "locality": "Scottsdale", "region": "AZ"},
        {"phone_number": "+14805550103", "friendly_number": "(480) 555-0103", "locality": "Tempe", "region": "AZ"},
        {"phone_number": "+14805550104", "friendly_number": "(480) 555-0104", "locality": "Mesa", "region": "AZ"},
        {"phone_number": "+14805550105", "friendly_number": "(480) 555-0105", "locality": "Chandler", "region": "AZ"},
    ],
}


class ProvisionService:
    """Wraps all Twilio API calls for phone number lifecycle management.

    All numbers live under one master Twilio account (LooperVoice).
    Each course number is wired at purchase time to point at the bot webhook.

    Set TWILIO_MOCK_MODE=true in .env to use fake numbers for local dev/testing.

    Twilio API references:
      Search:   https://www.twilio.com/docs/phone-numbers/api/availablephonenumberlocal-resource
      Purchase: https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#create-an-incomingphonenumber-resource
      Update:   https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#update-an-incomingphonenumber-resource
      Delete:   https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#delete-an-incomingphonenumber-resource
      Errors:   https://www.twilio.com/docs/api/errors
    """

    def __init__(self, account_sid: str = "", auth_token: str = ""):
        sid = account_sid or settings.TWILIO_ACCOUNT_SID
        token = auth_token or settings.TWILIO_AUTH_TOKEN
        self._client = Client(sid, token)

    def search_available_numbers(self, area_code: str, count: int = 5) -> list[dict]:
        """Search for available local US numbers near the given area code.

        Params used:
          area_code              — 3-digit US area code
          voice_enabled=True     — IVR requires voice capability
          exclude_all_address_required=True — skip numbers needing proof-of-address docs
          limit                  — how many options to return to the admin
        """
        if settings.TWILIO_MOCK_MODE:
            logger.info(f"Twilio mock: returning fake numbers for area code {area_code}")
            if area_code in _MOCK_NUMBERS:
                pool = _MOCK_NUMBERS[area_code]
            else:
                ac = area_code or "800"
                pool = [
                    {"phone_number": f"+1{ac}555{str(i).zfill(4)}", "friendly_number": f"({ac}) 555-{str(i).zfill(4)}", "locality": "", "region": ""}
                    for i in range(101, 101 + count)
                ]
            return pool[:count]

        logger.info(f"Twilio: searching available numbers in area code {area_code}")
        try:
            numbers = (
                self._client.available_phone_numbers("US")
                .local.list(
                    area_code=area_code,
                    voice_enabled=True,
                    exclude_all_address_required=True,
                    limit=count,
                )
            )
            return [
                {
                    "phone_number": n.phone_number,
                    "friendly_number": self._format_number(n.phone_number),
                    "locality": n.locality or "",
                    "region": n.region or "",
                }
                for n in numbers
            ]
        except (TwilioRestException, TwilioException) as e:
            code = getattr(e, "code", None)
            msg = getattr(e, "msg", str(e))
            logger.error(f"Twilio search failed: {msg} (code={code})")
            raise ProvisioningError(f"Number search failed: {msg}", error_code=code)

    def provision_number(self, course_id: str, phone_number: str, course_name: str = "", webhook_base_url: str = "") -> dict:
        """Purchase a Twilio number and wire it to the IVR bot webhook for this course.

        VoiceUrl is set at purchase time — no separate configuration step needed.
        StatusCallback is set so call completion events flow to /ivr/status/{course_id}.

        Raises ProvisioningError:
          error_code=21422 — number no longer available (taken by another buyer)
          error_code=21421 — phone_number format is invalid
          error_code=21450 — number not purchasable in this account's region
        """
        friendly_name = f"LooperVoice — {course_name}" if course_name else f"LooperVoice — {course_id}"

        if settings.TWILIO_MOCK_MODE:
            logger.info(f"Twilio mock: pretending to purchase {phone_number} for course {course_id}")
            return {
                "phone_number": phone_number,
                "friendly_number": self._format_number(phone_number),
                "twilio_sid": f"MOCK_SID_{phone_number.replace('+', '')}",
            }

        # Only set webhook URLs when BOT_WEBHOOK_BASE_URL is a public host.
        # Twilio rejects localhost URLs at purchase time — configure them later via ngrok/prod URL.
        base = webhook_base_url or settings.BOT_WEBHOOK_BASE_URL
        is_public = base.startswith("https://") or (
            base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base
        )
        create_kwargs: dict = {"phone_number": phone_number, "friendly_name": friendly_name}
        if is_public:
            create_kwargs["voice_url"] = f"{base}/ivr/club-call"
            create_kwargs["voice_method"] = "POST"
        else:
            logger.warning(
                f"BOT_WEBHOOK_BASE_URL is localhost — purchasing {phone_number} without webhook config. "
                "Set a public URL (ngrok) and call update_webhook() to wire it up."
            )

        logger.info(f"Twilio: purchasing {phone_number} for course {course_id}")
        try:
            number = self._client.incoming_phone_numbers.create(**create_kwargs)
            logger.info(f"Twilio: purchased {number.phone_number} (SID={number.sid})")
            return {
                "phone_number": number.phone_number,
                "friendly_number": self._format_number(number.phone_number),
                "twilio_sid": number.sid,
            }
        except (TwilioRestException, TwilioException) as e:
            code = getattr(e, "code", None)
            msg = getattr(e, "msg", str(e))
            logger.error(f"Twilio purchase failed: {msg} (code={code})")
            raise ProvisioningError(f"Number purchase failed: {msg}", error_code=code)

    def release_number(self, twilio_sid: str) -> None:
        """Release a phone number back to Twilio's pool.

        Called when a course deactivates IVR. Stops billing for the number.
        The SID is the 'PN...' identifier stored in ivr_numbers.twilio_sid.
        """
        if settings.TWILIO_MOCK_MODE:
            logger.info(f"Twilio mock: pretending to release SID={twilio_sid}")
            return

        logger.info(f"Twilio: releasing number SID={twilio_sid}")
        try:
            self._client.incoming_phone_numbers(twilio_sid).delete()
            logger.info(f"Twilio: released {twilio_sid}")
        except (TwilioRestException, TwilioException) as e:
            code = getattr(e, "code", None)
            msg = getattr(e, "msg", str(e))
            logger.error(f"Twilio release failed: {msg} (code={code})")
            raise ProvisioningError(f"Number release failed: {msg}", error_code=code)

    def update_webhook(self, twilio_sid: str, course_id: str, webhook_base_url: str = "") -> None:
        """Update the VoiceUrl on an existing number (legacy per-course path)."""
        base = webhook_base_url or settings.BOT_WEBHOOK_BASE_URL
        webhook_url = f"{base}/ivr/call/{course_id}"
        logger.info(f"Twilio: updating webhook for SID={twilio_sid} → {webhook_url}")
        try:
            self._client.incoming_phone_numbers(twilio_sid).update(
                voice_url=webhook_url,
                voice_method="POST",
            )
        except TwilioRestException as e:
            logger.error(f"Twilio webhook update failed: {e.msg} (code={e.code})")
            raise ProvisioningError(f"Webhook update failed: {e.msg}", error_code=e.code)

    def sync_webhook(self, phone_number: str, webhook_base_url: str = "") -> str:
        """Find a Twilio number by phone number, set its VoiceUrl to /ivr/club-call,
        and return the real Twilio SID.

        Used to wire up manually added numbers or fix stale webhook URLs.
        """
        base = webhook_base_url or settings.BOT_WEBHOOK_BASE_URL
        voice_url = f"{base}/ivr/club-call"
        logger.info(f"Twilio: syncing webhook for {phone_number} → {voice_url}")
        try:
            numbers = self._client.incoming_phone_numbers.list(phone_number=phone_number, limit=1)
            if not numbers:
                raise ProvisioningError(f"Number {phone_number} not found in Twilio account")
            sid = numbers[0].sid
            self._client.incoming_phone_numbers(sid).update(
                voice_url=voice_url,
                voice_method="POST",
            )
            logger.info(f"Twilio: webhook synced — SID={sid}, VoiceUrl={voice_url}")
            return sid
        except (TwilioRestException, TwilioException) as e:
            code = getattr(e, "code", None)
            msg = getattr(e, "msg", str(e))
            logger.error(f"Twilio sync_webhook failed: {msg} (code={code})")
            raise ProvisioningError(f"Webhook sync failed: {msg}", error_code=code)

    @staticmethod
    def _format_number(e164: str) -> str:
        """Convert E.164 "+19105550217" → display "(910) 555-0217"."""
        digits = e164.lstrip("+1")
        if len(digits) == 10:
            return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
        return e164

    @staticmethod
    def suggest_area_codes(area_code: str) -> list[str]:
        """Return nearby area codes to try when the requested area code has no numbers."""
        neighbors: dict[str, list[str]] = {
            "910": ["919", "984", "704"],
            "919": ["910", "984", "336"],
            "480": ["602", "623", "520"],
            "602": ["480", "623", "520"],
            "623": ["480", "602", "520"],
            "312": ["773", "872", "630"],
            "212": ["718", "917", "646"],
        }
        return neighbors.get(area_code, [])


provision_service = ProvisionService()
