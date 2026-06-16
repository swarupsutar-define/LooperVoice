"""Test full booking flow via PosAPI (correct path for IVR)."""
import asyncio, httpx, os, json
from datetime import date, timedelta
from dotenv import load_dotenv

load_dotenv(override=True)

BASE_URL  = os.getenv("GOLFLER_BASE_URL")       # http://localhost:49521  (PosAPI)
API_KEY   = os.getenv("GOLFLER_API_KEY")
USERNAME  = os.getenv("GOLFLER_ADMIN_USERNAME")
PASSWORD  = os.getenv("GOLFLER_ADMIN_PASSWORD")
COURSE_ID = int(os.getenv("GOLFLER_COURSE_ID"))
tomorrow  = (date.today() + timedelta(days=1)).isoformat()

async def main():
    async with httpx.AsyncClient(timeout=10.0) as client:

        # Step 1: Check if PosAPI is reachable
        print(f"=== Checking PosAPI at {BASE_URL} ===")
        try:
            r = await client.post(f"{BASE_URL}/CourseUsers/Login",
                headers={"ApiKey": API_KEY},
                json={"UserName": USERNAME, "Password": PASSWORD},
            )
            data = r.json()
            if data.get("Status") != 1:
                print(f"Login FAILED: {data.get('Message')}")
                return
            token = data["Record"]["User"]["APIUserToken"]
            print(f"Login OK — token: {token[:20]}...")
        except Exception as e:
            print(f"PosAPI is DOWN: {e}")
            return

        h = {"ApiKey": API_KEY, "APIUserToken": token, "Content-Type": "application/json"}

        # Step 2: Get tee types (needed for booking)
        print("\n=== GET /TeeBookingSlots (tee types) ===")
        r2 = await client.get(f"{BASE_URL}/TeeBookingSlots", headers=h, params={"courseId": COURSE_ID})
        tee_types = (r2.json().get("Record") or {}).get("TeeTypes") or []
        tee_type_id = tee_types[0]["ID"] if tee_types else 0
        print(f"Tee types: {[(t['ID'], t.get('Title')) for t in tee_types[:5]]}")
        print(f"Using tee_type_id: {tee_type_id}")

        # Step 3: Attempt booking via POST /TeeBooking/Add
        print(f"\n=== POST /TeeBooking/Add (booking for {tomorrow} at 09:00) ===")
        body = {
            "courseId":   COURSE_ID,
            "customerId": 202788,   # Kavita Nair
            "golferId":   0,
            "players":    1,
            "carts":      0,
            "holes":      18,
            "teeDate":    tomorrow,
            "teeBookingSlots": [{
                "id":        tee_type_id,
                "startTime": "09:00",
                "endTime":   "09:30",
                "holeGroup": "front",
            }],
            "teeBookingGroupMember": [{
                "customerId": 202788, "golferId": 0, "players": 1,
                "isOrganiser": True, "firstName": "Kavita", "lastName": "Nair",
            }],
            "bookingSource": "IVR",
            "cancelledBy": "",
        }
        r3 = await client.post(f"{BASE_URL}/TeeBooking/Add", headers=h, json=body)
        print(f"Status: {r3.status_code}")
        resp = r3.json()
        print(f"API Status: {resp.get('Status')}  Message: {resp.get('Message')}")
        rec = resp.get("Record") or {}
        print(f"Booking ID: {rec.get('ID')}  CheckInStatus: {rec.get('CheckInStatus')}  BookingSource: {rec.get('BookingSource')}")
        print(json.dumps(resp, indent=2)[:1200])

asyncio.run(main())
