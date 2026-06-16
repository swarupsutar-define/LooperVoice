"""
golfler_client.py — Async HTTP client for GolferWebAPI.

All operations use GolferWebAPI (web_api_base, e.g. http://localhost:58947):
  - Customer search:  GET  /api/Customer/Search
  - Tee times:        GET  /api/TeeTimesV2/Get
  - Slot details:     POST /api/TeeTimesV2/SlotDetails       (UUID resolution)
  - Intention:        POST /api/TeeTimesV2/TeeBookingIntention (validation before booking)
  - Book:             POST /api/TeeTimesV2/TeeBookingOrder
  - Cancel:           PUT  /api/CustomerTeeTimes/CancelTeeBooking
  - Course settings:  POST /api/Course/TeeSettings

All requests use ApiKey header only — no admin login or token needed.
PosAPI (port 49521) is no longer used by the Python server.
"""

import httpx
from loguru import logger
from config import settings


class GolflerClient:
    def __init__(
        self,
        api_key: str,
        course_id: int,
        web_api_base: str = "",
        club_id: int = 0,
    ):
        self.api_key = api_key
        self.course_id = course_id
        self.web_api_base = web_api_base
        self.club_id = club_id
        self._client = httpx.AsyncClient(timeout=10.0)

    @property
    def _headers(self) -> dict:
        return {"ApiKey": self.api_key, "Content-Type": "application/json"}

    # ── Customers ─────────────────────────────────────────────────────────────

    async def search_customer(self, search_text: str, page_size: int = 5) -> list[dict]:
        """Search for a customer via GolferWebAPI by name, phone, email, or customer ID."""
        try:
            res = await self._client.get(
                f"{self.web_api_base}/api/Customer/Search",
                headers={"ApiKey": self.api_key},
                params={
                    "courseId":   self.course_id,
                    "searchText": search_text,
                    "sorting":    "FirstName",
                    "order":      "asc",
                    "page":       1,
                    "pageSize":   page_size,
                },
                timeout=8.0,
            )
            data = res.json()
        except Exception as e:
            logger.warning(f"GolferWebAPI customer search failed: {e}")
            return []

        records = data.get("Record") or []
        result = []
        for r in records:
            m = r.get("CourseMembership") or {}
            result.append({
                "customer_id":   r.get("CustomerId"),
                "golfer_id":     r.get("GolferId") or 0,
                "first_name":    (r.get("FirstName") or m.get("FirstName", "")).strip(),
                "last_name":     (r.get("LastName") or m.get("LastName", "")).strip(),
                "email":         r.get("Email") or m.get("Email", ""),
                "phone":         r.get("MobileNo", ""),
                "membership_id": m.get("MemberShipId", ""),
            })
        return result

    # ── Course Settings ───────────────────────────────────────────────────────

    async def get_tee_settings(self) -> dict:
        """Fetch tee sheet settings from GolferWebAPI.

        POST /api/Course/TeeSettings returns MaxNumber (max players per slot)
        plus a name-value settings list that may include interval and hours.
        Falls back to sensible defaults if the call fails or fields are absent.
        """
        try:
            res = await self._client.post(
                f"{self.web_api_base}/api/Course/TeeSettings",
                headers=self._headers,
                json={"CourseId": self.course_id},
                timeout=8.0,
            )
            data = res.json()
            course = (data.get("record") or {}).get("Course") or {}
            tss = course.get("TeeSheetSettings") or {}
            settings_list = course.get("Settings") or []
            smap = {s["Name"]: s["Value"] for s in settings_list if isinstance(s, dict) and s.get("Name")}
            return {
                "interval_minutes": int(smap.get("Interval", 30) or 30),
                "start_time":       smap.get("Start Time") or smap.get("StartTime") or "07:00:00",
                "end_time":         smap.get("End Time") or smap.get("EndTime") or "19:00:00",
                "max_players":      int(tss.get("MaxNumber") or 4),
            }
        except Exception as e:
            logger.warning(f"get_tee_settings failed: {e}")
            return {"interval_minutes": 30, "start_time": "07:00:00", "end_time": "19:00:00", "max_players": 4}

    # ── Live Slot Availability ────────────────────────────────────────────────

    async def get_available_slots(
        self,
        date: str,
        start_time: str,
        end_time: str,
        players: int,
        holes: int = 18,
        email: str = "",
    ) -> list[dict]:
        """Fetch real-time available tee time slots including UUID and pricing.

        Each returned slot carries uuid and tee_pricing_plan_id from PricingPlan[0]
        so the bot can pass them directly to create_booking() without a second lookup.
        """
        if not self.web_api_base:
            return []
        logger.info(f"GolflerClient.get_available_slots → GET {self.web_api_base}/api/TeeTimesV2/Get courseId={self.course_id}")
        try:
            res = await self._client.get(
                f"{self.web_api_base}/api/TeeTimesV2/Get",
                headers={"ApiKey": self.api_key},
                params={
                    "courseId":  self.course_id,
                    "Date":      date,
                    "startTime": start_time,
                    "endTime":   end_time,
                    "Players":   players,
                    "holes":     holes,
                    "emailId":   email,
                },
                timeout=8.0,
            )
            data = res.json()
            slots = (data.get("record") or {}).get("SlotsSchedule") or []
            result = []
            for s in slots[:10]:
                pp = (s.get("PricingPlan") or [{}])[0]
                result.append({
                    "start_time":          s.get("StartTime", "")[:5],
                    "end_time":            s.get("EndTime", "")[:5],
                    "hole_group":          s.get("HoleGroup") or s.get("HoleGroupAlias") or "front",
                    "uuid":                pp.get("UUID", ""),
                    "tee_pricing_plan_id": pp.get("ID", 0),
                    "price":               pp.get("HoleRate_18") or s.get("LowestPrice") or 0,
                    "available":           (s.get("PlayersAvailable") or 0) > 0,
                })
            return [s for s in result if s["available"]]
        except Exception as e:
            logger.warning(f"GolferWebAPI unavailable: {e}")
            return []

    # ── Slot Details (UUID resolution) ────────────────────────────────────────

    async def get_slot_details(
        self,
        date: str,
        customer_id: int,
        start_time: str,
        end_time: str,
        is_organiser: bool = True,
    ) -> list[dict]:
        """Fetch pricing plans with UUIDs via POST /api/TeeTimesV2/SlotDetails.

        The GET /TeeTimesV2/Get API may return null UUIDs — call this with the
        chosen slot's start/end time to get real UUIDs before booking.
        Returns list of { uuid, id, hole_rate_9, hole_rate_18, price_9, price_18 }.
        """
        if not self.web_api_base:
            return []
        # API expects HH:MM:SS
        if len(start_time) == 5:
            start_time += ":00"
        if len(end_time) == 5:
            end_time += ":00"
        logger.info(f"GolflerClient.get_slot_details → POST {self.web_api_base}/api/TeeTimesV2/SlotDetails {start_time}-{end_time}")
        try:
            res = await self._client.post(
                f"{self.web_api_base}/api/TeeTimesV2/SlotDetails",
                headers=self._headers,
                json={
                    "Date":                  date,
                    "CourseId":              self.course_id,
                    "CustomerID":            customer_id,
                    "StartTime":             start_time,
                    "EndTime":               end_time,
                    "LowestPrice":           None,
                    "HighestPrice":          None,
                    "IsOrganiser":           is_organiser,
                    "OrganiserCustomerId":   0,
                    "IsInLotteryWaitList":   False,
                },
                timeout=8.0,
            )
            data = res.json()
            plans = (data.get("record") or {}).get("PricingPlan") or []
            result = []
            for p in plans:
                p18 = p.get("HoleRate_18_Pricing") or {}
                p9  = p.get("HoleRate_9_Pricing") or {}
                result.append({
                    "uuid":         p.get("UUID", ""),
                    "id":           p.get("ID", 0),
                    "hole_rate_9":  p.get("HoleRate_9"),
                    "hole_rate_18": p.get("HoleRate_18"),
                    "price_9":      p9.get("Total"),
                    "price_18":     p18.get("Total"),
                })
            return result
        except Exception as e:
            logger.warning(f"get_slot_details failed: {e}")
            return []

    # ── Booking ───────────────────────────────────────────────────────────────

    def _build_booking_body(
        self,
        customer_id: int,
        tee_date: str,
        start_time: str,
        end_time: str,
        uuid: str,
        tee_pricing_plan_id: int,
        price: float,
        players: int,
        holes: int,
        hole_group: str,
        first_name: str,
        last_name: str,
        email: str,
        phone: str,
        anon_uuid: str = "",
    ) -> dict:
        """Build the request body used by both TeeBookingIntention and TeeBookingOrder."""
        # Ensure HH:MM:SS format
        if len(start_time) == 5:
            start_time += ":00"
        if len(end_time) == 5:
            end_time += ":00"

        total = round(price * players, 2)
        price_str = f"{price:.2f}"
        total_str = f"{total:.2f}"

        _anon_uuid = anon_uuid or uuid

        organiser_member = {
            "CustomerId":                    customer_id,
            "FirstName":                     first_name or None,
            "LastName":                      last_name or None,
            "Email":                         email or None,
            "MobileNo":                      phone or "",
            "IsOrganiser":                   True,
            "IsAnonymous":                   not bool(first_name or last_name),
            "TeePricingPlanId":              str(tee_pricing_plan_id),
            "Price":                         price_str,
            "TaxAmount":                     "0.00",
            "DueOnline":                     "0.00",
            "DueAtCourse":                   price_str,
            "Total":                         "0.00",
            "Notes":                         "",
            "ReservationRateOverrideRuleId": None,
        }

        anon_member = {
            "CustomerId":                    0,
            "FirstName":                     "",
            "LastName":                      "",
            "Email":                         "",
            "MobileNo":                      "",
            "IsOrganiser":                   False,
            "IsAnonymous":                   True,
            "TeePricingPlanId":              str(tee_pricing_plan_id),
            "Price":                         price_str,
            "TaxAmount":                     "0.00",
            "DueOnline":                     "0.00",
            "DueAtCourse":                   price_str,
            "Total":                         "0.00",
            "Notes":                         "",
            "ReservationRateOverrideRuleId": None,
        }

        group_members = [organiser_member] + [anon_member] * (players - 1)
        uuids = [uuid] + [_anon_uuid] * (players - 1)

        return {
            "UUID":                   uuid,
            "CourseId":               str(self.course_id),
            "CustomerId":             str(customer_id),
            "Players":                players,
            "Holes":                  holes,
            "Carts":                  "0",
            "TeeDate":                tee_date,
            "BookingSource":          "Web",
            "GrandTotal":             total_str,
            "Tax":                    "0.00",
            "DueOnline":              "0.00",
            "DueAtCourse":            total_str,
            "CartTotal":              0,
            "BookingTotal":           total_str,
            "PaymentType":            0,
            "PaymentMethods":         [],
            "LotteryRequest":         {"EarliestStartTime": "", "LatestStartTime": ""},
            "IsInLotteryWaitList":    False,
            "IsShotGunBookingSlot":   False,
            "TeeBookingSlots": [{
                "StartTime": start_time,
                "EndTime":   end_time,
                "HoleGroup": hole_group,
            }],
            "TeeBookingGroupMemberUUIDs": uuids,
            "TeeBookingGroupMember":      group_members,
        }

    async def _validate_booking_intention(self, body: dict) -> tuple[bool, str]:
        """POST TeeBookingIntention — validates the booking before submitting.

        Returns (is_valid, error_message). If the network call itself fails,
        returns (True, "") so a transient error doesn't block the booking.
        """
        try:
            logger.info(f"TeeBookingIntention request body: {body}")
            res = await self._client.post(
                f"{self.web_api_base}/api/TeeTimesV2/TeeBookingIntention",
                headers=self._headers,
                json=body,
                timeout=5.0,
            )
            data = res.json()
            logger.info(f"TeeBookingIntention response ({res.status_code}): {data}")
            if data.get("Status") == 1:
                logger.info(f"TeeBookingIntention: valid — {data.get('Error', '')}")
                return True, ""
            msg = data.get("Error") or data.get("Message") or "Booking validation failed"
            logger.warning(f"TeeBookingIntention rejected: {msg}")
            return False, msg
        except Exception as e:
            logger.warning(f"TeeBookingIntention network error (proceeding anyway): {e}")
            return True, ""

    async def create_booking(
        self,
        customer_id: int,
        golfer_id: int,
        tee_date: str,
        start_time: str,
        end_time: str,
        uuid: str,
        tee_pricing_plan_id: int,
        price: float,
        players: int,
        holes: int = 18,
        hole_group: str = "front",
        first_name: str = "",
        last_name: str = "",
        email: str = "",
        phone: str = "",
        anon_uuid: str = "",
    ) -> dict:
        """Validate then create a tee time booking.

        Flow:
          1. POST /api/TeeTimesV2/TeeBookingIntention  — server validates slot is still open
          2. POST /api/TeeTimesV2/TeeBookingOrder       — same body, confirms the booking

        uuid comes from SlotDetails (not TeeTimesV2/Get — that returns null UUIDs).
        dueOnline=0 / PaymentType=0 = pay at course, no payment gateway needed.
        Returns { success, booking_id, message }.
        """
        body = self._build_booking_body(
            customer_id=customer_id,
            tee_date=tee_date,
            start_time=start_time,
            end_time=end_time,
            uuid=uuid,
            tee_pricing_plan_id=tee_pricing_plan_id,
            price=price,
            players=players,
            holes=holes,
            hole_group=hole_group,
            first_name=first_name,
            last_name=last_name,
            email=email,
            phone=phone,
            anon_uuid=anon_uuid,
        )

        # Step 1 — Intention check
        is_valid, intention_error = await self._validate_booking_intention(body)
        if not is_valid:
            return {"success": False, "message": intention_error}

        # Step 2 — Place booking
        logger.info(f"GolflerClient.create_booking → POST {self.web_api_base}/api/TeeTimesV2/TeeBookingOrder courseId={self.course_id} uuid={uuid!r}")
        logger.info(f"TeeBookingOrder request body: {body}")
        try:
            res = await self._client.post(
                f"{self.web_api_base}/api/TeeTimesV2/TeeBookingOrder",
                headers=self._headers,
                json=body,
                timeout=15.0,
            )
            data = res.json()
            logger.info(f"TeeBookingOrder response ({res.status_code}): {data}")
        except Exception as e:
            logger.error(f"create_booking request failed: {e}")
            return {"success": False, "message": "Booking request failed — network error"}

        if data.get("Status") == 1:
            record = data.get("record") or {}
            return {
                "success":    True,
                "booking_id": record.get("TeeBookingId") or record.get("ID"),
                "message":    data.get("Error") or "Booking confirmed",
                "record":     record,
            }
        return {
            "success": False,
            "message": data.get("Error") or data.get("Message") or "Booking failed",
        }

    # ── Cancellation ─────────────────────────────────────────────────────────

    async def cancel_booking(self, booking_id: int, customer_id: int) -> dict:
        """Scenario 2: Remove the calling customer from a booking.
        PUT /api/CustomerTeeTimes/CancelTeeBooking
        Params: tee_booking_id, CustomerId  —  Body: {} (required even though empty)
        Returns { success, message }.
        """
        try:
            res = await self._client.put(
                f"{self.web_api_base}/api/CustomerTeeTimes/CancelTeeBooking",
                headers=self._headers,
                params={"tee_booking_id": booking_id, "CustomerId": customer_id},
                json={},
                timeout=30.0,
            )
            if res.status_code >= 500:
                logger.error(f"cancel_booking server error {res.status_code}: {res.text[:200]}")
                return {"success": False, "message": "Cancellation failed — server error. Please contact the pro shop."}
            data = res.json()
        except Exception as e:
            logger.error(f"cancel_booking request failed: {e}")
            return {"success": False, "message": "Cancellation request failed — network error"}

        if data.get("Status") == 1:
            return {"success": True, "message": "Booking cancelled successfully"}
        msg = data.get("Message") or data.get("message") or "Cancellation was not accepted."
        return {"success": False, "message": msg}

    async def cancel_booking_all(self, booking_id: int) -> dict:
        """Scenario 1: Cancel the entire booking for all players.
        PUT /api/CustomerTeeTimes/Cancel
        Params: tee_booking_id  —  Body: {}
        Returns { success, message }.
        """
        try:
            res = await self._client.put(
                f"{self.web_api_base}/api/CustomerTeeTimes/Cancel",
                headers=self._headers,
                params={"tee_booking_id": booking_id},
                json={},
                timeout=30.0,
            )
            if res.status_code >= 500:
                logger.error(f"cancel_booking_all server error {res.status_code}: {res.text[:200]}")
                return {"success": False, "message": "Cancellation failed — server error. Please contact the pro shop."}
            data = res.json()
        except Exception as e:
            logger.error(f"cancel_booking_all request failed: {e}")
            return {"success": False, "message": "Cancellation request failed — network error"}

        if data.get("Status") == 1:
            return {"success": True, "message": "Booking cancelled for all players"}
        msg = data.get("Message") or data.get("message") or "Cancellation was not accepted."
        return {"success": False, "message": msg}

    async def cancel_booking_member(self, member_id: int) -> dict:
        """Scenario 3: Remove a specific member from a booking by their member record ID.
        PUT /api/CustomerTeeTimes/CancelTeeBooking
        Params: TeeBookingMemeberId  (API typo — "Memeber", not "Member")  —  Body: {}
        Returns { success, message }.
        """
        try:
            res = await self._client.put(
                f"{self.web_api_base}/api/CustomerTeeTimes/CancelTeeBooking",
                headers=self._headers,
                params={"TeeBookingMemeberId": member_id},
                json={},
                timeout=30.0,
            )
            if res.status_code >= 500:
                logger.error(f"cancel_booking_member server error {res.status_code}: {res.text[:200]}")
                return {"success": False, "message": "Cancellation failed — server error. Please contact the pro shop."}
            data = res.json()
        except Exception as e:
            logger.error(f"cancel_booking_member request failed: {e}")
            return {"success": False, "message": "Cancellation request failed — network error"}

        if data.get("Status") == 1:
            return {"success": True, "message": "Player removed from booking"}
        msg = data.get("Message") or data.get("message") or "Cancellation was not accepted."
        return {"success": False, "message": msg}

    async def get_customer_bookings(self, customer_id: int, view_type: str = "upcoming") -> list[dict]:
        """Fetch a customer's tee time bookings.
        GET /api/CustomerTeeTimes/List
        Returns list of booking dicts with id, date, time, holes, players, slots, members.
        """
        params = {
            "customerId": customer_id,
            "clubId":     self.club_id,
            "pageIndex":  1,
            "pageSize":   10,
            "view_type":  view_type,
        }
        logger.info(f"get_customer_bookings → GET {self.web_api_base}/api/CustomerTeeTimes/List params={params}")
        try:
            res = await self._client.get(
                f"{self.web_api_base}/api/CustomerTeeTimes/List",
                headers={"ApiKey": self.api_key},
                params=params,
                timeout=10.0,
            )
            data = res.json()
            logger.info(f"get_customer_bookings response ({res.status_code}): Status={data.get('Status')} records={len((data.get('Record') or {}).get('TeeBookings') or [])}")
        except Exception as e:
            logger.warning(f"get_customer_bookings failed: {e}")
            return []

        if data.get("Status") != 1:
            logger.warning(f"get_customer_bookings: Status != 1, full response: {data}")
            return []

        bookings = []
        for b in (data.get("Record") or {}).get("TeeBookings") or []:
            if b.get("CheckInStatus") != "Reserved":
                continue
            slots = b.get("TeeBookingSlot") or []
            members = b.get("TeeBookingGroupMember") or []
            start_time = slots[0].get("StartTime", "")[:5] if slots else ""
            end_time   = slots[0].get("EndTime",   "")[:5] if slots else ""
            bookings.append({
                "id":              b.get("ID"),
                "date":            (b.get("TeeDate") or "")[:10],
                "start_time":      start_time,
                "end_time":        end_time,
                "holes":           b.get("Holes"),
                "players":         b.get("Players"),
                "hole_group":      slots[0].get("HoleGroup", "front") if slots else "front",
                "check_in_status": b.get("CheckInStatus", ""),
                "booking_source":  b.get("BookingSource", "Web"),
                "slots":   [{"id": s.get("ID"), "start": s.get("StartTime"), "end": s.get("EndTime"), "hole_group": s.get("HoleGroup")} for s in slots],
                "members": [{"id": m.get("ID"), "first_name": m.get("FirstName", ""), "last_name": m.get("LastName", ""), "is_organiser": m.get("IsOrganiser", False), "customer_id": m.get("CustomerId", 0)} for m in members],
            })
        return bookings

    async def get_slot_details_for_edit(
        self,
        date: str,
        customer_id: int,
        start_time: str,
        end_time: str,
        hole_group: str,
        booking_id: int,
    ) -> list[dict]:
        """Fetch pricing plans for editing an existing booking.
        POST /api/TeeTimesV2/SlotDetailsForEdit
        Returns list of plan dicts with uuid, rack_rate_id, class_rule_id, price_18, price_9.
        """
        try:
            res = await self._client.post(
                f"{self.web_api_base}/api/TeeTimesV2/SlotDetailsForEdit",
                headers=self._headers,
                json={
                    "Date":                 date,
                    "CourseId":             self.course_id,
                    "CustomerID":           customer_id,
                    "StartTime":            start_time,
                    "EndTime":              end_time,
                    "HoleGroup":            hole_group,
                    "TeeBookingId":         booking_id,
                    "LowestPrice":          None,
                    "HighestPrice":         None,
                    "IsOrganiser":          True,
                    "OrganiserCustomerId":  0,
                    "IsInLotteryWaitList":  False,
                },
                timeout=10.0,
            )
            data = res.json()
        except Exception as e:
            logger.warning(f"get_slot_details_for_edit failed: {e}")
            return []

        if data.get("Status") != 1:
            return []

        plans = []
        for p in (data.get("record") or {}).get("PricingPlan") or []:
            uid = p.get("UUID", "")
            parts = uid.split("_") if uid else []
            rack_rate_id  = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
            class_rule_id = int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else 0
            plans.append({
                "uuid":                              uid,
                "id":                                p.get("ID"),
                "rack_rate_id":                      rack_rate_id or None,
                "class_rule_id":                     class_rule_id or None,
                "reservation_rate_override_rule_id": p.get("ReservationRateOverrideRuleId"),
                "price_18": (p.get("HoleRate_18_Pricing") or {}).get("GreensFees"),
                "price_9":  (p.get("HoleRate_9_Pricing")  or {}).get("GreensFees"),
                "tax_18":   (p.get("HoleRate_18_Pricing") or {}).get("Tax"),
                "tax_9":    (p.get("HoleRate_9_Pricing")  or {}).get("Tax"),
            })
        return plans

    async def edit_booking(
        self,
        booking: dict,
        plan: dict,
        new_date: str,
        new_start_time: str,
        new_end_time: str,
        hole_group: str,
        holes: int,
        players: int,
        organiser: dict,
    ) -> dict:
        """Edit an existing tee booking — change date/time/players.
        POST /api/TeeTimesV2/EditTeeBooking
        Uses RACKRateId + ClassRuleId (not TeePricingPlanId).
        Returns {"success": True} or {"success": False, "message": "..."}.
        """
        price     = float(plan.get(f"price_{holes}") or 0.0)
        tax       = float(plan.get(f"tax_{holes}") or 0.0)
        total_fee = round(price * players, 2)
        total_tax = round(tax * players, 2)

        members = []
        for i in range(players):
            orig = booking["members"][i] if i < len(booking["members"]) else {}
            if i == 0:
                m = {
                    "ID":           orig.get("id", 0),
                    "FirstName":    organiser["first_name"],
                    "LastName":     organiser["last_name"],
                    "MobileNo":     "",
                    "Email":        organiser["email"],
                    "CustomerId":   organiser["customer_id"],
                    "IsOrganiser":  True,
                    "IsAnonymous":  False,
                    "ClassRuleId":  plan["class_rule_id"],
                    "RACKRateId":   plan["rack_rate_id"],
                    "ReservationRateOverrideRuleId": plan["reservation_rate_override_rule_id"],
                    "Price":        price,
                    "TaxAmount":    tax,
                    "UnitPrice":    price,
                    "UnitListPrice": price,
                    "Notes":        "",
                }
            else:
                has_identity = bool(orig.get("customer_id") or orig.get("first_name"))
                m = {
                    "ID":           orig.get("id", 0),
                    "FirstName":    orig.get("first_name") or None,
                    "LastName":     orig.get("last_name") or None,
                    "MobileNo":     None,
                    "Email":        None,
                    "CustomerId":   orig.get("customer_id") or 0,
                    "IsOrganiser":  False,
                    "IsAnonymous":  not has_identity,
                    "ClassRuleId":  plan["class_rule_id"],
                    "RACKRateId":   plan["rack_rate_id"],
                    "ReservationRateOverrideRuleId": plan["reservation_rate_override_rule_id"],
                    "Price":        price,
                    "TaxAmount":    tax,
                    "UnitPrice":    price,
                    "UnitListPrice": price,
                    "Notes":        "",
                }
            members.append(m)

        slot = booking["slots"][0] if booking["slots"] else {}
        payload = {
            "ID":              booking["id"],
            "CheckInStatus":   booking["check_in_status"],
            "Holes":           holes,
            "Players":         players,
            "Carts":           0,
            "TeeDate":         new_date,
            "CourseId":        self.course_id,
            "CartTotal":       0,
            "BookingTotal":    total_fee,
            "Tax":             total_tax,
            "GrandTotal":      round(total_fee + total_tax, 2),
            "BookingSource":   booking["booking_source"],
            "CustomerId":      organiser["customer_id"],
            "LotteryRequest":  {"EarliestStartTime": None, "LatestStartTime": None},
            "IsInLotteryWaitList": False,
            "TeeBookingSlots": [{
                "ID":        slot.get("id", 0),
                "StartTime": new_start_time,
                "EndTime":   new_end_time,
                "HoleGroup": hole_group,
            }],
            "TeeBookingGroupMember": members,
        }

        logger.info(f"EditTeeBooking request body: {payload}")
        try:
            res = await self._client.post(
                f"{self.web_api_base}/api/TeeTimesV2/EditTeeBooking",
                headers=self._headers,
                json=payload,
                timeout=30.0,
            )
            if res.status_code >= 500:
                logger.error(f"edit_booking server error {res.status_code}: {res.text[:200]}")
                return {"success": False, "message": "Edit failed — server error. Please contact the pro shop."}
            data = res.json()
            logger.info(f"EditTeeBooking response ({res.status_code}): {data}")
        except Exception as e:
            logger.error(f"edit_booking request failed: {e}")
            return {"success": False, "message": "Edit request failed — network error"}

        if data.get("Status") == 1:
            return {"success": True}
        msg = data.get("Message") or data.get("message") or "Booking could not be modified."
        return {"success": False, "message": msg}

    # ── Cleanup ───────────────────────────────────────────────────────────────

    async def close(self):
        """Close the underlying HTTP client. Call on bot shutdown to release connections."""
        await self._client.aclose()


def golfler_from_env() -> "GolflerClient":
    """Create a GolflerClient from .env variables — for local dev and single-course testing."""
    return GolflerClient(
        api_key=settings.GOLFLER_API_KEY,
        course_id=settings.GOLFLER_COURSE_ID,
        web_api_base=settings.GOLFER_WEB_API_BASE,
        club_id=settings.GOLFLER_CLUB_ID,
    )


def golfler_from_course(course) -> "GolflerClient":
    """Create a GolflerClient from a Course ORM object (or SimpleNamespace) loaded from DB.

    Falls back to settings values for any missing field so courses without
    per-course credentials still get a working client during dev/staging.
    """
    return GolflerClient(
        api_key=course.pos_api_key or settings.GOLFLER_API_KEY,
        course_id=course.pos_course_id or settings.GOLFLER_COURSE_ID,
        web_api_base=course.pos_web_api_url or settings.GOLFER_WEB_API_BASE,
        club_id=getattr(course, "pos_club_id", None) or settings.GOLFLER_CLUB_ID,
    )
