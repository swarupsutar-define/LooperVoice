import asyncio
import os
from datetime import date, timedelta
import httpx
from dotenv import load_dotenv

load_dotenv(override=True)

BASE_URL = os.getenv("GOLFLER_BASE_URL")
API_KEY = os.getenv("GOLFLER_API_KEY")
USERNAME = os.getenv("GOLFLER_ADMIN_USERNAME")
PASSWORD = os.getenv("GOLFLER_ADMIN_PASSWORD")
COURSE_ID = os.getenv("GOLFLER_COURSE_ID")
CLUB_ID = os.getenv("GOLFLER_CLUB_ID")

TODAY = date.today().isoformat()
TOMORROW = (date.today() + timedelta(days=1)).isoformat()
NEXT_WEEK = (date.today() + timedelta(days=7)).isoformat()
CUSTOMER_ID = 202788


async def login(client):
    res = await client.post(
        f"{BASE_URL}/CourseUsers/Login",
        headers={"ApiKey": API_KEY},
        json={"UserName": USERNAME, "Password": PASSWORD},
    )
    token = res.json()["Record"]["User"]["APIUserToken"]
    print(f"  [OK] Login")
    return token


async def probe(client, headers, method, path, params=None, json=None, label=None):
    try:
        kw = {"headers": headers}
        if params: kw["params"] = params
        if json:   kw["json"] = json
        res = await getattr(client, method.lower())(f"{BASE_URL}{path}", **kw)
        body = res.text[:250]
        exists = res.status_code in (200, 400, 405) or (
            res.status_code == 404 and "action" in res.text.lower()
        )
        tag = "OK " if res.status_code == 200 else str(res.status_code)
        ind = "+" if exists else "-"
        print(f"  [{ind}][{tag}] {method} {label or path}")
        if exists or res.status_code == 200:
            print(f"         {body}")
        return res.status_code, res.text
    except Exception as e:
        print(f"  [-][ERR] {method} {path} => {e}")
        return 0, ""


async def section(title):
    print(f"\n{'='*60}\n  {title}\n{'='*60}")


async def main():
    print("\n=== Golfler Focused Probe ===")
    async with httpx.AsyncClient(timeout=10.0) as client:
        token = await login(client)
        h = {"ApiKey": API_KEY, "APIUserToken": token, "Content-Type": "application/json"}

        # ── 1. LIVE TEE SHEET / AVAILABLE SLOTS ──────────────────
        await section("1. LIVE TEE SHEET (available slots for a date)")

        date_params = {"courseId": COURSE_ID, "date": TOMORROW}

        # Try every plausible action on TeeTime controller
        for action in [
            "GetTeeSheet", "TeeSheet", "GetSlots", "Slots",
            "GetAvailableSlots", "AvailableSlots", "GetSchedule",
            "Schedule", "GetByDate", "ByDate", "GetInterval",
            "GetOpenSlots", "OpenSlots", "TeeTimeSlots",
        ]:
            await probe(client, h, "GET", f"/TeeTime/{action}", params=date_params)

        # Try TeeBooking GET actions
        for action in [
            "GetTeeSheet", "GetByDate", "GetSlots", "TeeSheet",
            "Schedule", "GetSchedule", "GetOpenings",
        ]:
            await probe(client, h, "GET", f"/TeeBooking/{action}", params=date_params)

        # Try TeeBookingSlots with date
        await probe(client, h, "GET", "/TeeBookingSlots",
                    params={"courseId": COURSE_ID, "date": TOMORROW},
                    label="/TeeBookingSlots?date=tomorrow")

        # Try TeeTimeSlot (singular)
        await probe(client, h, "GET", "/TeeTimeSlot", params=date_params)

        # ── 2. CUSTOMER BOOKING HISTORY ──────────────────────────
        await section("2. CUSTOMER BOOKING HISTORY")

        # Try TeeBookings (plural) GET actions
        for action in [
            "GetByCustomer", "Customer", "History", "GetHistory",
            "CustomerHistory", "GetCustomerBookings",
            "Search", "Get",
        ]:
            await probe(client, h, "GET", f"/TeeBookings/{action}",
                        params={"customerId": CUSTOMER_ID, "courseId": COURSE_ID,
                                "startDate": TODAY, "endDate": NEXT_WEEK})

        # Try Customers controller actions for bookings
        for action in ["TeeBookings", "Bookings", "History", "GetBookings"]:
            await probe(client, h, "GET", f"/Customers/{action}",
                        params={"customerId": CUSTOMER_ID, "courseId": COURSE_ID})

        # Try TeeBooking/Get with customerId
        await probe(client, h, "GET", "/TeeBooking/Get",
                    params={"customerId": CUSTOMER_ID, "courseId": COURSE_ID,
                            "date": TODAY, "toDate": NEXT_WEEK})

        # ── 3. CANCEL / DELETE BOOKING ────────────────────────────
        await section("3. CANCEL BOOKING")

        # TeeBooking controller has Delete and Delete2 — try explicit action names
        for action in ["Delete", "Delete2", "Cancel", "CancelBooking", "Remove"]:
            await probe(client, h, "DELETE", f"/TeeBooking/{action}",
                        params={"id": 999999},
                        label=f"DELETE /TeeBooking/{action}?id=999999")

        # Try PUT with action names
        for action in ["Cancel", "CancelBooking", "Delete", "Delete2"]:
            await probe(client, h, "PUT", f"/TeeBooking/{action}",
                        json={"id": 999999, "courseId": int(COURSE_ID), "cancelledBy": "IVR"},
                        label=f"PUT /TeeBooking/{action}")

        # ── 4. INSPECT /TeeTime and /TeeBookingSlots responses ────
        await section("4. INSPECT KNOWN WORKING ENDPOINTS IN DETAIL")

        res = await client.get(f"{BASE_URL}/TeeTime",
                               headers=h, params={"courseId": COURSE_ID})
        print(f"\n  GET /TeeTime full response:\n  {res.text[:800]}")

        res = await client.get(f"{BASE_URL}/TeeBookingSlots",
                               headers=h, params={"courseId": COURSE_ID})
        print(f"\n  GET /TeeBookingSlots full response:\n  {res.text[:800]}")

        res = await client.get(f"{BASE_URL}/TeeTimeInterval",
                               headers=h, params={"courseId": COURSE_ID})
        print(f"\n  GET /TeeTimeInterval full response:\n  {res.text[:600]}")

    print(f"\n{'='*60}\n  Done.\n{'='*60}\n")


if __name__ == "__main__":
    asyncio.run(main())
