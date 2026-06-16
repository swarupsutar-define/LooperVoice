"""
tools.py — LLM tool definitions and handlers for LooperVoice × Golfler POS.

HOW TOOL CALLS WORK:
  1. GPT-4o reads the conversation history and decides to call a tool instead of speaking.
  2. It emits a tool call JSON: { "name": "lookup_customer", "arguments": {"search_text": "Kavita"} }
  3. Pipecat intercepts this (not text output) and looks up the handler in FUNCTION_HANDLERS.
  4. The _tool_* handler runs, calls the real GolferWebAPI, and returns a plain-English string.
  5. That string is fed back to GPT-4o via params.result_callback().
  6. GPT-4o reads the result and generates the spoken response to the caller.

WHAT TRIGGERS EACH TOOL (decided by GPT-4o based on tool descriptions, not keyword matching):
  - lookup_customer       → caller provides their name, phone, email, or customer ID
  - get_available_slots   → caller asks "what times are open?" or wants to book
  - book_tee_time         → caller confirms a specific date, time, and player count
  - cancel_booking        → caller confirms they want to cancel and provides booking ID
  - get_tee_schedule_info → caller asks about hours/schedule, or live slots unavailable
"""

import asyncio
import functools
from loguru import logger
from pipecat.adapters.schemas.function_schema import FunctionSchema
from pipecat.adapters.schemas.tools_schema import ToolsSchema
from pipecat.services.llm_service import FunctionCallParams
from golfler_client import GolflerClient
from services.call_log_service import call_log_service

_TOOL_STAGES = {
    "lookup_customer":     "lookup",
    "get_available_slots": "checking_slots",
    "book_tee_time":       "booking",
    "cancel_booking":      "cancelling",
    "get_tee_schedule_info": "schedule_info",
    "get_my_bookings":     "fetching_bookings",
    "modify_booking":      "modifying",
    "end_call":            "ending",
}


# ── Tool Schemas ──────────────────────────────────────────────────────────────
# These are sent to GPT-4o at startup via context.set_tools(TOOLS_SCHEMA).
# GPT-4o reads the name, description, and properties to decide:
#   - WHEN to call each tool (from the description)
#   - WHAT arguments to pass (from the properties)

TOOLS_SCHEMA = ToolsSchema(standard_tools=[

    FunctionSchema(
        name="lookup_customer",
        description="Look up a customer by customer ID, phone number, name, or email. Call this at the start of every conversation to identify the caller.",
        properties={
            "search_text": {
                "type": "string",
                "description": "Customer ID (number), phone number, full name, or email of the caller.",
            },
        },
        required=["search_text"],
    ),

    FunctionSchema(
        name="get_available_slots",
        description="Get available tee time slots for a given date. Use when the caller asks what times are open or wants to book. Pass the caller's email from lookup_customer if available.",
        properties={
            "date":       {"type": "string",  "description": "Date in YYYY-MM-DD format."},
            "players":    {"type": "integer", "description": "Number of players. Default 1."},
            "holes":      {"type": "integer", "description": "9 or 18 holes. Default 18."},
            "start_time": {"type": "string",  "description": "Earliest time HH:MM. Default 07:00."},
            "end_time":   {"type": "string",  "description": "Latest time HH:MM. Default 18:00."},
            "email":      {"type": "string",  "description": "Caller's email address from lookup_customer result. Pass empty string if not known."},
        },
        required=["date"],
    ),

    FunctionSchema(
        name="book_tee_time",
        # "Only call AFTER the caller confirms" prevents GPT-4o from booking without consent.
        description="Book a tee time for the caller. Only call AFTER the caller confirms the date, time, and player count. Use uuid and tee_pricing_plan_id from get_available_slots.",
        properties={
            "customer_id":         {"type": "integer", "description": "Customer ID from lookup_customer."},
            "golfer_id":           {"type": "integer", "description": "Golfer ID from lookup_customer. Use 0 if unknown."},
            "first_name":          {"type": "string",  "description": "Customer first name from lookup_customer result."},
            "last_name":           {"type": "string",  "description": "Customer last name from lookup_customer result."},
            "email":               {"type": "string",  "description": "Customer email from lookup_customer result."},
            "date":                {"type": "string",  "description": "Date in YYYY-MM-DD format."},
            "start_time":          {"type": "string",  "description": "Start time HH:MM from the chosen slot."},
            "end_time":            {"type": "string",  "description": "End time HH:MM from the chosen slot."},
            "players":             {"type": "integer", "description": "Number of players."},
            "holes":               {"type": "integer", "description": "9 or 18 holes. Default 18."},
            "uuid":                {"type": "string",  "description": "UUID of the chosen slot. Pass empty string if unavailable — the backend resolves it automatically."},
            "tee_pricing_plan_id": {"type": "integer", "description": "TeePricingPlanId from the chosen slot in get_available_slots. Pass 0 if unavailable."},
            "price":               {"type": "number",  "description": "Price per player from the chosen slot in get_available_slots."},
            "hole_group":          {"type": "string",  "description": "HoleGroup from the chosen slot in get_available_slots, e.g. 'front' or 'back'. Default 'front'."},
        },
        required=["customer_id", "date", "start_time", "end_time", "players", "tee_pricing_plan_id", "price"],
    ),

    FunctionSchema(
        name="cancel_booking",
        # "Only call AFTER the caller confirms" prevents accidental cancellation.
        description=(
            "Cancel an existing tee time booking. Only call AFTER the caller confirms cancellation. "
            "For bookings with more than 1 player, you MUST first ask 'Would you like to cancel for "
            "everyone, just yourself, or a specific player?' and set cancel_for accordingly. "
            "For single-player bookings, use cancel_for='everyone' directly."
        ),
        properties={
            "booking_id":  {"type": "integer", "description": "The booking ID to cancel."},
            "customer_id": {"type": "integer", "description": "Customer ID from lookup_customer — required to verify ownership."},
            "cancel_for":  {
                "type": "string",
                "enum": ["everyone", "me", "member"],
                "description": (
                    "Who to cancel for: "
                    "'everyone' = cancel the entire booking for all players; "
                    "'me' = remove only the calling customer — only valid when the caller is NOT the organiser of a multi-player booking; "
                    "if the caller IS the organiser with other players present, tell them they must cancel for everyone or modify the player count instead; "
                    "'member' = remove one player from the group — set member_name for a named player; "
                    "for anonymous/unnamed players leave member_name empty and one anonymous slot will be removed."
                ),
            },
            "member_name": {"type": "string", "description": "Full name of the named player to remove. Leave empty when removing an anonymous player slot."},
        },
        required=["booking_id", "customer_id", "cancel_for"],
    ),

    FunctionSchema(
        name="get_tee_schedule_info",
        description="Get general tee time schedule info: interval, opening/closing times, max players. Use when no live availability is available.",
        properties={},
        required=[],
    ),

    FunctionSchema(
        name="get_my_bookings",
        description=(
            "Retrieve the caller's upcoming tee time bookings. "
            "Call this when the caller wants to cancel or modify a booking and you need to show them what they have. "
            "Requires customer_id from lookup_customer."
        ),
        properties={
            "customer_id": {
                "type": "integer",
                "description": "Customer ID from lookup_customer.",
            },
        },
        required=["customer_id"],
    ),

    FunctionSchema(
        name="modify_booking",
        description=(
            "Modify an existing tee time booking — change the date, time, number of players, and/or holes. "
            "Only call AFTER the caller confirms the specific change. "
            "Requires booking_id from get_my_bookings. "
            "For fields the caller is NOT changing, omit them or pass empty string/0 — "
            "the backend will keep the original booking values automatically. "
            "Example: if only changing players, omit new_date/new_start_time/new_end_time entirely."
        ),
        properties={
            "booking_id":     {"type": "integer", "description": "ID of the booking to modify, from get_my_bookings."},
            "customer_id":    {"type": "integer", "description": "Customer ID from lookup_customer."},
            "new_date":       {"type": "string",  "description": "New date in YYYY-MM-DD format. Omit to keep the original date."},
            "new_start_time": {"type": "string",  "description": "New start time in HH:MM format. Omit to keep the original start time."},
            "new_end_time":   {"type": "string",  "description": "New end time in HH:MM format. Omit to keep the original end time."},
            "players":        {"type": "integer", "description": "New number of players. Omit or pass 0 to keep unchanged."},
            "holes":               {"type": "integer", "description": "New hole count — 9 or 18. Omit or pass 0 to keep unchanged."},
            "remove_player_name":  {"type": "string",  "description": "Full name of the specific player to remove when reducing player count and the booking has named extra players. Only set after asking the caller which player to remove."},
            "first_name":          {"type": "string",  "description": "Organiser first name from lookup_customer."},
            "last_name":           {"type": "string",  "description": "Organiser last name from lookup_customer."},
            "email":               {"type": "string",  "description": "Organiser email from lookup_customer."},
        },
        required=["booking_id", "customer_id"],
    ),

    FunctionSchema(
        name="end_call",
        description=(
            "Hang up the phone call. Call this when the caller has nothing more to do — "
            "they said no, goodbye, thank you (after being asked if they need anything else), or nothing. "
            "IMPORTANT: call this IN THE SAME response as saying goodbye — include your farewell text "
            "AND this tool call together. Never say goodbye as text-only without calling this tool."
        ),
        properties={},
        required=[],
    ),
])


# ── Tool Handler Functions ────────────────────────────────────────────────────
# Each handler:
#   1. Calls the appropriate GolferWebAPI method
#   2. Formats the result as a plain-English string
#   3. Returns the string — GPT-4o reads it and speaks a natural response

async def handle_lookup_customer(client: GolflerClient, search_text: str) -> str:
    """Called when caller gives their name, phone, email, or customer ID."""
    logger.info(f"Tool: lookup_customer(search_text={search_text!r})")
    try:
        customers = await client.search_customer(search_text)
        if not customers:
            return (
                f"No customer found matching '{search_text}'. "
                "Ask the caller to confirm their name, phone number, or email."
            )
        c = customers[0]
        name = f"{c['first_name']} {c['last_name']}".strip() or "Unknown"
        parts = [f"Found customer: {name} (ID: {c['customer_id']}, GolferID: {c['golfer_id']})"]
        if c["email"]:
            parts.append(f"Email: {c['email']}")
        if c["phone"]:
            parts.append(f"Phone: {c['phone']}")
        if c["membership_id"]:
            parts.append(f"Membership: {c['membership_id']}")
        return ". ".join(parts) + "."
    except Exception as e:
        logger.error(f"lookup_customer error: {e}")
        return "I was unable to look up the customer record at this time."


async def handle_get_available_slots(
    client: GolflerClient,
    date: str,
    players: int = 1,
    holes: int = 18,
    start_time: str = "07:00",
    end_time: str = "18:00",
    email: str = "",
) -> str:
    """Called when caller asks what times are open or starts booking process."""
    logger.info(f"Tool: get_available_slots(date={date}, players={players}, holes={holes}, email={email!r})")
    try:
        if client.web_api_base:
            slots = await client.get_available_slots(
                date, start_time, end_time, players, holes, email
            )
            if slots:
                lines = [f"Available tee times on {date} for {players} player(s), {holes} holes:"]
                for s in slots[:6]:
                    price = f" — ${s['price']:.2f}" if s.get("price") else ""
                    lines.append(
                        f"  • {s['start_time']}{price} "
                        f"(PricingPlanId: {s['tee_pricing_plan_id']}, "
                        f"EndTime: {s['end_time']})"
                    )
                return "\n".join(lines)
            return f"No available tee times found on {date} for {players} player(s) between {start_time} and {end_time}."

        # Fallback: web_api_base not configured.
        settings = await client.get_tee_settings()
        return (
            f"Live availability is not yet connected. "
            f"Schedule info: slots every {settings['interval_minutes']} minutes, "
            f"from {settings['start_time'][:5]} to {settings['end_time'][:5]}, "
            f"max {settings['max_players']} players per slot. "
            f"Ask the caller what time they'd like and I'll attempt to book it."
        )
    except Exception as e:
        logger.error(f"get_available_slots error: {e}")
        return "I was unable to retrieve availability at this time. Ask the caller what time they'd prefer."


async def handle_book_tee_time(
    client: GolflerClient,
    customer_id: int,
    date: str,
    start_time: str,
    end_time: str,
    players: int,
    tee_pricing_plan_id: int,
    price: float,
    uuid: str = "",
    golfer_id: int = 0,
    first_name: str = "",
    last_name: str = "",
    email: str = "",
    holes: int = 18,
    hole_group: str = "front",
) -> str:
    """Called only after caller explicitly confirms date, time, and player count."""
    logger.info(f"Tool: book_tee_time(customer_id={customer_id}, name={first_name} {last_name}, date={date}, start={start_time}, players={players}, uuid={uuid!r})")
    try:
        # GET /TeeTimesV2/Get always returns null UUIDs — always resolve via SlotDetails.
        # Run customer + anonymous lookups in parallel when booking for multiple players.
        logger.info(f"Resolving UUID via SlotDetails for {date} {start_time}-{end_time}")
        if players > 1:
            plans, anon_plans = await asyncio.gather(
                client.get_slot_details(date, customer_id, start_time, end_time),
                client.get_slot_details(date, 0, start_time, end_time, is_organiser=False),
            )
        else:
            plans = await client.get_slot_details(date, customer_id, start_time, end_time)
            anon_plans = []
        matched = next((p for p in plans if p["id"] == tee_pricing_plan_id), None)
        if not matched:
            if holes == 18:
                matched = next((p for p in plans if p["hole_rate_18"] is not None), None)
            else:
                matched = next((p for p in plans if p["hole_rate_9"] is not None), None)
        if matched:
            uuid = matched["uuid"]
            if not tee_pricing_plan_id:
                tee_pricing_plan_id = matched["id"]
            if not price:
                price = matched[f"price_{holes}"] or matched.get("price_9") or matched.get("price_18") or 0
            logger.info(f"UUID resolved: {uuid!r}")
        else:
            return "Booking failed: could not retrieve slot details. Please try again or contact the pro shop."

        # Resolve anonymous UUID for extra players
        anon_uuid = uuid
        if players > 1 and anon_plans:
            logger.info(f"Resolving anonymous UUID for {players - 1} extra player(s)")
            anon_matched = next((p for p in anon_plans if p["id"] == tee_pricing_plan_id), None)
            if not anon_matched:
                anon_matched = next(
                    (p for p in anon_plans if p[f"hole_rate_{holes}"] is not None), None
                )
            if anon_matched:
                anon_uuid = anon_matched["uuid"]
                logger.info(f"Anonymous UUID resolved: {anon_uuid!r}")
            else:
                logger.warning("Could not resolve anonymous UUID — falling back to organiser UUID")

        result = await client.create_booking(
            customer_id=customer_id,
            golfer_id=golfer_id,
            tee_date=date,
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
            anon_uuid=anon_uuid,
        )
        if result["success"]:
            booking_id = result.get("booking_id")
            id_str = f" Confirmation number: {booking_id}." if booking_id else ""
            return (
                f"Booking confirmed! Tee time on {date} at {start_time} for {players} player(s), "
                f"{holes} holes.{id_str}"
            )
        return f"Booking failed: {result['message']}. Please try a different time or contact the pro shop."
    except Exception as e:
        logger.error(f"book_tee_time error: {e}")
        return "I was unable to complete the booking at this time. Please try again or contact the pro shop."


async def handle_cancel_booking(
    client: GolflerClient,
    booking_id: int,
    customer_id: int,
    cancel_for: str = "everyone",
    member_name: str = "",
) -> str:
    logger.info(
        f"Tool: cancel_booking(booking_id={booking_id}, customer_id={customer_id}, "
        f"cancel_for={cancel_for!r}, member_name={member_name!r})"
    )
    try:
        # Pre-fetch to verify the booking exists and is still Reserved.
        # get_customer_bookings already filters out non-Reserved bookings.
        bookings = await client.get_customer_bookings(customer_id)
        booking = next((b for b in bookings if b["id"] == booking_id), None)
        if not booking:
            return (
                f"Booking {booking_id} is not available for cancellation. "
                "It may have already been cancelled, checked in, or belong to a different customer."
            )

        members = booking.get("members", [])
        caller_member = next((m for m in members if m.get("customer_id") == customer_id), None)
        is_organiser = caller_member.get("is_organiser", False) if caller_member else False

        if cancel_for == "everyone":
            result = await client.cancel_booking_all(booking_id)
            success_msg = f"Booking {booking_id} has been cancelled for all players."

        elif cancel_for == "me":
            if is_organiser and len(members) > 1:
                # Organiser cannot self-remove from a group booking — they would orphan anonymous slots
                return (
                    "As the booking organiser you cannot cancel just your own spot while other players remain in the booking. "
                    "You can either cancel the entire booking for everyone, or modify it to reduce the player count. Which would you prefer?"
                )
            if caller_member:
                # Use member ID (Scenario 3) — more reliable than CustomerId lookup for all cases
                result = await client.cancel_booking_member(caller_member["id"])
            else:
                # Fall back to CustomerId-based cancel if member record not found
                result = await client.cancel_booking(booking_id, customer_id)
            success_msg = f"You have been removed from booking {booking_id}."

        elif cancel_for == "member":
            if not member_name:
                # No name given — remove one anonymous slot if available
                anon_members = [
                    m for m in members
                    if not m.get("is_organiser") and not m.get("first_name")
                ]
                if not anon_members:
                    return "Please specify which player's name to remove."
                member = anon_members[-1]
                logger.info(f"cancel_booking_member: removing anonymous member id={member['id']}")
                result = await client.cancel_booking_member(member["id"])
                success_msg = "One anonymous player slot has been removed from the booking."
            else:
                target = member_name.strip().lower()
                member = next(
                    (
                        m for m in members
                        if target in f"{m.get('first_name', '')} {m.get('last_name', '')}".strip().lower()
                        and not m.get("is_organiser")
                    ),
                    None,
                )
                if not member:
                    return (
                        f"Could not find a player named '{member_name}' in booking {booking_id}. "
                        "Please check the name and try again."
                    )
                logger.info(f"cancel_booking_member: found member id={member['id']} name={member_name!r}")
                result = await client.cancel_booking_member(member["id"])
                success_msg = f"{member_name} has been removed from booking {booking_id}."

        else:
            return "Please specify whether to cancel for everyone, just yourself, or a specific player."

        if result["success"]:
            return success_msg
        return f"Could not cancel booking {booking_id}: {result['message']}. Please contact the pro shop directly."

    except Exception as e:
        logger.error(f"cancel_booking error: {e}")
        return "I was unable to cancel the booking at this time. Please contact the pro shop directly."


async def handle_get_tee_schedule_info(client: GolflerClient) -> str:
    """Called when caller asks about hours, schedule, or when live slots aren't available."""
    logger.info("Tool: get_tee_schedule_info()")
    try:
        settings = await client.get_tee_settings()
        return (
            f"Tee time schedule: slots every {settings['interval_minutes']} minutes, "
            f"from {settings['start_time'][:5]} to {settings['end_time'][:5]}. "
            f"Max {settings['max_players']} players per slot."
        )
    except Exception as e:
        logger.error(f"get_tee_schedule_info error: {e}")
        return "I was unable to retrieve schedule information at this time."


async def handle_get_my_bookings(client: GolflerClient, customer_id: int) -> str:
    """Called when the caller wants to see, cancel, or modify their bookings."""
    logger.info(f"Tool: get_my_bookings(customer_id={customer_id})")
    try:
        bookings = await client.get_customer_bookings(customer_id)
        if not bookings:
            return "No upcoming tee time bookings found."
        lines = [f"Upcoming bookings ({len(bookings)}):"]
        for b in bookings[:5]:  # cap at 5 to avoid TTS overload
            lines.append(
                f"  • Booking ID {b['id']}: {b['date']} at {b['start_time']}, "
                f"{b['holes']} holes, {b['players']} player(s)"
            )
        return "\n".join(lines)
    except Exception as e:
        logger.error(f"get_my_bookings error: {e}")
        return "I was unable to retrieve your bookings at this time. Please contact the pro shop."


async def handle_modify_booking(
    client: GolflerClient,
    booking_id: int,
    customer_id: int,
    new_date: str = "",
    new_start_time: str = "",
    new_end_time: str = "",
    players: int = 0,
    holes: int = 0,
    remove_player_name: str = "",
    first_name: str = "",
    last_name: str = "",
    email: str = "",
) -> str:
    """Called after the caller confirms changes to an existing booking."""
    logger.info(f"Tool: modify_booking(booking_id={booking_id}, customer_id={customer_id}, new_date={new_date!r}, new_start={new_start_time!r}, players={players or 'unchanged'}, holes={holes or 'unchanged'})")
    try:
        bookings = await client.get_customer_bookings(customer_id)
        booking = next((b for b in bookings if b["id"] == booking_id), None)
        if not booking:
            return f"Booking {booking_id} not found in your upcoming bookings. Please verify the booking ID."

        # Fall back to original booking values for any fields the caller isn't changing
        new_date       = new_date       or booking["date"]
        new_start_time = new_start_time or booking["start_time"]
        new_end_time   = new_end_time   or booking["end_time"]
        holes          = holes          or booking["holes"]
        players        = players        or booking["players"]
        hole_group     = booking["hole_group"]

        # ── Player reduction logic ────────────────────────────────────────────
        if players < len(booking["members"]):
            non_organisers = [m for m in booking["members"] if not m.get("is_organiser")]
            named_extras   = [m for m in non_organisers if m.get("first_name")]

            if named_extras and not remove_player_name:
                # Ask the caller which named player to remove
                names = ", ".join(
                    f"{m['first_name']} {m.get('last_name', '')}".strip()
                    for m in named_extras
                )
                return (
                    f"Your booking has named players: {names}. "
                    f"Which player would you like to remove?"
                )

            if remove_player_name:
                # Reorder so the specified player is last — edit_booking trims from the end
                target = remove_player_name.strip().lower()
                organiser_list = [m for m in booking["members"] if m.get("is_organiser")]
                others = [m for m in booking["members"] if not m.get("is_organiser")]
                to_remove = next(
                    (m for m in others
                     if target in f"{m.get('first_name','')} {m.get('last_name','')}".strip().lower()),
                    None,
                )
                if to_remove:
                    others.remove(to_remove)
                    others.append(to_remove)
                booking["members"] = organiser_list + others
                logger.info(f"Reordered members to drop '{remove_player_name}' last")

        start_hms = new_start_time if len(new_start_time) > 5 else new_start_time + ":00"
        end_hms   = new_end_time   if len(new_end_time)   > 5 else new_end_time   + ":00"

        plans = await client.get_slot_details_for_edit(
            date=new_date,
            customer_id=customer_id,
            start_time=start_hms,
            end_time=end_hms,
            hole_group=hole_group,
            booking_id=booking_id,
        )
        if not plans:
            return (
                f"Could not retrieve pricing for {new_date} at {new_start_time}. "
                "The slot may not be available. Please try a different time."
            )

        plan = plans[0]
        organiser = {
            "first_name":  first_name,
            "last_name":   last_name,
            "email":       email,
            "customer_id": customer_id,
        }

        result = await client.edit_booking(
            booking=booking,
            plan=plan,
            new_date=new_date,
            new_start_time=start_hms,
            new_end_time=end_hms,
            hole_group=hole_group,
            holes=holes,
            players=players,
            organiser=organiser,
        )

        if result["success"]:
            return (
                f"Booking {booking_id} successfully updated: "
                f"{new_date} at {new_start_time}, {holes} holes, {players} player(s)."
            )
        return f"Could not modify booking {booking_id}: {result['message']}. Please contact the pro shop."
    except Exception as e:
        logger.error(f"modify_booking error: {e}")
        return "I was unable to modify the booking at this time. Please contact the pro shop directly."


# ── Pipecat Bridge ────────────────────────────────────────────────────────────

_HANDLER_MAP = {
    "lookup_customer":       handle_lookup_customer,
    "get_available_slots":   handle_get_available_slots,
    "book_tee_time":         handle_book_tee_time,
    "cancel_booking":        handle_cancel_booking,
    "get_tee_schedule_info": handle_get_tee_schedule_info,
    "get_my_bookings":       handle_get_my_bookings,
    "modify_booking":        handle_modify_booking,
}


_TOOL_TIMEOUTS: dict[str, float] = {
    "cancel_booking": 35.0,
    "modify_booking":  35.0,
}

def register_tools(llm, client: GolflerClient, call_sid: str | None = None) -> None:
    """Register all tool handlers with the LLM service, bound to a specific GolflerClient."""
    for name, handler in _HANDLER_MAP.items():
        bound_handler = _make_pipecat_handler(name, handler, client, call_sid)
        timeout = _TOOL_TIMEOUTS.get(name, 10.0)
        llm.register_function(name, bound_handler, timeout_secs=timeout)
    logger.info(f"Registered {len(_HANDLER_MAP)} tools with LLM for course client")


def _make_pipecat_handler(tool_name: str, handler, client: GolflerClient, call_sid: str | None = None):
    """Wrap a handler function into the Pipecat FunctionCallParams signature."""
    stage = _TOOL_STAGES.get(tool_name, "")

    async def pipecat_handler(params: FunctionCallParams) -> None:
        if call_sid:
            call_log_service.update_last_tool(call_sid, tool_name)
            if stage:
                call_log_service.update_call_stage(call_sid, stage)
        result = await handler(client, **params.arguments)
        if call_sid:
            call_log_service.update_call_stage(call_sid, "listening")
        await params.result_callback(result)
    return pipecat_handler
