import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload

from database import get_db
from middleware.auth import get_current_club, verify_course_ownership
from models.club import Club
from models.course import Course
from models.ivr_number import IvrNumber
from schemas import (
    ActivateIvrRequest,
    ActivateIvrResponse,
    AvailableNumber,
    AvailableNumbersResponse,
    BillingPreviewRequest,
    BillingPreviewResponse,
    DeactivateIvrResponse,
)
from services.billing_service import BillingError, billing_service
from services.provision_service import ProvisionService, ProvisioningError, provision_service

router = APIRouter(prefix="/api", tags=["ivr-admin"])


async def _provision_service_from_db(db: AsyncSession) -> ProvisionService:
    """Create a ProvisionService using credentials from system_settings (falls back to .env)."""
    from sqlalchemy.future import select as _select
    from models.system_setting import SystemSetting
    from config import settings as _settings
    result = await db.execute(_select(SystemSetting))
    smap = {r.key: r.value.strip() for r in result.scalars()}
    account_sid = smap.get("twilio_account_sid") or _settings.TWILIO_ACCOUNT_SID
    auth_token = smap.get("twilio_auth_token") or _settings.TWILIO_AUTH_TOKEN
    return ProvisionService(account_sid=account_sid, auth_token=auth_token)


# ── Available Numbers ─────────────────────────────────────────────────────────

@router.get(
    "/courses/{course_id}/ivr/available-numbers",
    response_model=AvailableNumbersResponse,
)
async def get_available_numbers(
    course_id: uuid.UUID,
    area_code: str | None = None,
    count: int = 5,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Fetch available local Twilio numbers near the course's area code.

    Called by the Angular POS wizard Step 2 when the admin opens the activation flow.
    The admin can override area_code if they want numbers from a different region.
    """
    await verify_course_ownership(course_id, club, db)

    # Load the course to get its area code if not overridden
    result = await db.execute(select(Course).where(Course.id == course_id))
    course = result.scalar_one_or_none()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")

    search_area_code = area_code or course.area_code or "800"

    svc = await _provision_service_from_db(db)
    try:
        numbers = svc.search_available_numbers(search_area_code, count=count)
    except ProvisioningError as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))

    if not numbers:
        suggestions = ProvisionService.suggest_area_codes(search_area_code)
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": "no_numbers_available",
                "message": f"No local numbers available in area code {search_area_code}.",
                "suggested_area_codes": suggestions,
            },
        )

    return AvailableNumbersResponse(
        area_code=search_area_code,
        numbers=[AvailableNumber(**n) for n in numbers],
    )


# ── Billing Preview ───────────────────────────────────────────────────────────

@router.post(
    "/courses/{course_id}/ivr/billing-preview",
    response_model=BillingPreviewResponse,
)
async def get_billing_preview(
    course_id: uuid.UUID,
    body: BillingPreviewRequest,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Return billing details for Step 3 of the activation wizard.

    Shows the admin exactly what they'll be charged before confirming.
    Prorated amount is calculated based on days remaining in the current month.
    """
    await verify_course_ownership(course_id, club, db)

    monthly_cost = 29.00
    today = datetime.utcnow()

    # Days remaining in current month (inclusive of today)
    if today.month == 12:
        next_month_start = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month_start = today.replace(month=today.month + 1, day=1)

    days_in_month = (next_month_start - today.replace(day=1)).days
    days_remaining = (next_month_start - today).days
    prorated_charge = round((monthly_cost / days_in_month) * days_remaining, 2)

    from services.provision_service import ProvisionService
    friendly_number = ProvisionService._format_number(body.phone_number)

    card_last4 = None
    card_brand = None
    if club.stripe_customer_id:
        pm = billing_service.get_payment_method(club.stripe_customer_id)
        if pm:
            card_last4 = pm["card_last4"]
            card_brand = pm["card_brand"]

    return BillingPreviewResponse(
        phone_number=body.phone_number,
        friendly_number=friendly_number,
        monthly_cost=monthly_cost,
        prorated_charge=prorated_charge,
        prorated_days_remaining=days_remaining,
        card_last4=card_last4,
        card_brand=card_brand,
        next_billing_date=next_month_start.strftime("%Y-%m-%d"),
    )


# ── Activate IVR ─────────────────────────────────────────────────────────────

@router.post(
    "/courses/{course_id}/ivr/activate",
    response_model=ActivateIvrResponse,
)
async def activate_ivr(
    course_id: uuid.UUID,
    body: ActivateIvrRequest,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Purchase the chosen Twilio number and activate IVR for the course.

    Steps:
      1. Validate course ownership
      2. Check no active IVR already exists for this course
      3. Purchase the number from Twilio (wires webhook automatically)
      4. Persist IvrNumber record
      5. Mark course.ivr_enabled = True

    Error codes:
      409 already_active   — course already has an active IVR number
      402 payment_required — billing not set up (Stripe wired in Task 13)
      503 number_taken     — Twilio error 21422, number grabbed by another buyer
      503 provision_failed — other Twilio error
    """
    await verify_course_ownership(course_id, club, db)

    # Load course with its IVR numbers
    result = await db.execute(
        select(Course)
        .where(Course.id == course_id)
        .options(selectinload(Course.ivr_numbers))
    )
    course = result.scalar_one_or_none()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")

    # Guard: only one active IVR number per course
    already_active = any(n.status == "active" for n in course.ivr_numbers)
    if already_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"error": "already_active", "message": "This course already has an active IVR number."},
        )

    # Guard: payment method must be on file before we provision anything
    if not club.stripe_customer_id or not billing_service.has_payment_method(club.stripe_customer_id):
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={
                "error": "payment_required",
                "message": "A payment method is required before activating IVR. Please add a card first.",
            },
        )

    # Purchase number from Twilio — this wires the webhook in one API call
    svc = await _provision_service_from_db(db)
    try:
        provisioned = svc.provision_number(
            course_id=str(course_id),
            phone_number=body.phone_number,
            course_name=course.name,
        )
    except ProvisioningError as e:
        if e.error_code == 21422:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"error": "number_taken", "message": "That number was just taken. Please choose another."},
            )
        if e.error_code == 21421:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"error": "invalid_number", "message": "The phone number format is invalid."},
            )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "provision_failed", "message": str(e)},
        )

    # Create Stripe subscription — $29/month for this course's IVR
    subscription_id = None
    billing_result = None
    try:
        billing_result = billing_service.create_subscription(club.stripe_customer_id, course.name)
        subscription_id = billing_result["subscription_id"]
    except BillingError as e:
        # Billing failed after Twilio purchase — release number to avoid orphaned billing
        try:
            svc.release_number(provisioned["twilio_sid"])
        except ProvisioningError:
            pass
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail={"error": "billing_failed", "message": str(e)},
        )

    # Persist the IVR number record
    now = datetime.utcnow()
    ivr_number = IvrNumber(
        id=uuid.uuid4(),
        course_id=course_id,
        phone_number=provisioned["phone_number"],
        twilio_sid=provisioned["twilio_sid"],
        status="active",
        stripe_subscription_id=subscription_id,
        activated_at=now,
    )
    db.add(ivr_number)

    # Mark course as IVR-enabled
    course.ivr_enabled = True

    try:
        await db.commit()
    except Exception:
        # DB write failed — clean up Twilio number and Stripe subscription
        await db.rollback()
        try:
            svc.release_number(provisioned["twilio_sid"])
        except ProvisioningError:
            pass
        if subscription_id:
            try:
                billing_service.cancel_subscription(subscription_id)
            except BillingError:
                pass
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save IVR activation. The phone number and subscription have been released.",
        )

    prorated_charge = billing_result["prorated_charge"] if billing_result else _calculate_proration(29.00)

    return ActivateIvrResponse(
        status="active",
        phone_number=provisioned["phone_number"],
        friendly_number=provisioned["friendly_number"],
        activated_at=now,
        monthly_cost=29.00,
        prorated_charge=prorated_charge,
    )


# ── Deactivate IVR ────────────────────────────────────────────────────────────

@router.delete(
    "/courses/{course_id}/ivr/deactivate",
    response_model=DeactivateIvrResponse,
)
async def deactivate_ivr(
    course_id: uuid.UUID,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Release the course's Twilio number and deactivate IVR.

    Releases the Twilio number immediately (stops billing per-minute).
    Stripe subscription cancellation at period end is handled in Task 13.
    """
    await verify_course_ownership(course_id, club, db)

    result = await db.execute(
        select(IvrNumber).where(
            IvrNumber.course_id == course_id,
            IvrNumber.status == "active",
        )
    )
    ivr_number = result.scalar_one_or_none()
    if not ivr_number:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No active IVR number found for this course.",
        )

    # Release the number from Twilio
    svc = await _provision_service_from_db(db)
    try:
        svc.release_number(ivr_number.twilio_sid)
    except ProvisioningError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Failed to release Twilio number: {e}",
        )

    # Cancel Stripe subscription at period end — service continues until already-paid period ends
    service_end_date = _next_billing_date()
    if ivr_number.stripe_subscription_id:
        try:
            service_end_date = billing_service.cancel_subscription(ivr_number.stripe_subscription_id)
        except BillingError as e:
            from loguru import logger
            logger.error(f"Stripe cancel failed for sub {ivr_number.stripe_subscription_id}: {e}")
            # Continue deactivation even if Stripe cancel fails — ops can clean up manually

    # Update DB records
    now = datetime.utcnow()
    ivr_number.status = "released"
    ivr_number.released_at = now

    course_result = await db.execute(select(Course).where(Course.id == course_id))
    course = course_result.scalar_one_or_none()
    if course:
        course.ivr_enabled = False

    await db.commit()

    return DeactivateIvrResponse(
        status="released",
        message=f"IVR deactivated. Your subscription ends on {service_end_date}.",
        service_end_date=service_end_date,
    )


# ── IVR Status ────────────────────────────────────────────────────────────────

@router.get("/courses/{course_id}/ivr/status")
async def get_ivr_status(
    course_id: uuid.UUID,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Return current IVR status for a course. Used by the Angular POS to poll after activation."""
    await verify_course_ownership(course_id, club, db)

    result = await db.execute(
        select(IvrNumber).where(
            IvrNumber.course_id == course_id,
            IvrNumber.status == "active",
        )
    )
    ivr_number = result.scalar_one_or_none()

    if not ivr_number:
        return {"ivr_enabled": False, "ivr": None}

    from services.provision_service import ProvisionService
    return {
        "ivr_enabled": True,
        "ivr": {
            "phone_number": ivr_number.phone_number,
            "friendly_number": ProvisionService._format_number(ivr_number.phone_number),
            "status": ivr_number.status,
            "activated_at": ivr_number.activated_at,
        },
    }


# ── Helpers ───────────────────────────────────────────────────────────────────

def _calculate_proration(monthly_cost: float) -> float:
    today = datetime.utcnow()
    if today.month == 12:
        next_month = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_month = today.replace(month=today.month + 1, day=1)
    days_in_month = (next_month - today.replace(day=1)).days
    days_remaining = (next_month - today).days
    return round((monthly_cost / days_in_month) * days_remaining, 2)


def _next_billing_date() -> str:
    today = datetime.utcnow()
    if today.month == 12:
        next_bill = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_bill = today.replace(month=today.month + 1, day=1)
    return next_bill.strftime("%Y-%m-%d")
