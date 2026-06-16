import uuid
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy.orm import selectinload
from sqlalchemy import func

from database import get_db
from middleware.auth import get_current_club
from models import CallLog
from models.club import Club
from models.course import Course
from models.ivr_number import IvrNumber
from schemas import (
    BillingSetupRequest,
    BillingSetupResponse,
    ClubResponse,
    CourseResponse,
    CoursesListResponse,
    CreateClubRequest,
    CreateCourseRequest,
    IvrStatusResponse,
)
from services.billing_service import BillingError, billing_service

router = APIRouter(prefix="/api", tags=["admin"])


# ── Clubs ─────────────────────────────────────────────────────────────────────

@router.post("/clubs", response_model=ClubResponse, status_code=status.HTTP_201_CREATED)
async def create_club(
    body: CreateClubRequest,
    db: AsyncSession = Depends(get_db),
):
    """Create a new club. Called during POS onboarding."""
    existing = await db.execute(select(Club).where(Club.slug == body.slug))
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A club with slug '{body.slug}' already exists",
        )
    club = Club(
        id=uuid.uuid4(),
        name=body.name,
        slug=body.slug,
        billing_email=body.billing_email,
        country=body.country,
    )
    db.add(club)
    await db.commit()
    await db.refresh(club)
    return club


@router.get("/clubs/me", response_model=ClubResponse)
async def get_my_club(
    club: Club = Depends(get_current_club),
):
    """Return the authenticated club's details."""
    return club


# ── Courses ───────────────────────────────────────────────────────────────────

@router.get("/clubs/{club_id}/courses", response_model=CoursesListResponse)
async def get_courses(
    club_id: uuid.UUID,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Return all courses for a club with their IVR status and 30-day call counts.

    This is the primary endpoint the Angular POS overview page calls on load.
    """
    if club.id != club_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    result = await db.execute(
        select(Course)
        .where(Course.club_id == club_id)
        .options(selectinload(Course.ivr_numbers))
        .order_by(Course.name)
    )
    courses = result.scalars().all()

    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    course_responses = []

    for course in courses:
        # Find the active IVR number for this course (at most one)
        active_ivr = next(
            (n for n in course.ivr_numbers if n.status == "active"), None
        )

        ivr_data = None
        if active_ivr:
            # call_log.course_id is now the integer Golfler POS course ID;
            # use pos_course_id if available, otherwise default to 0
            pos_cid = course.pos_course_id or 0
            if pos_cid:
                count_result = await db.execute(
                    select(func.count()).select_from(CallLog).where(
                        CallLog.course_id == pos_cid,
                        CallLog.started_at >= thirty_days_ago,
                    )
                )
                calls_count = count_result.scalar() or 0
            else:
                calls_count = 0

            ivr_data = IvrStatusResponse(
                phone_number=active_ivr.phone_number,
                friendly_number=_format_number(active_ivr.phone_number),
                status=active_ivr.status,
                activated_at=active_ivr.activated_at,
                calls_last_30_days=calls_count,
                monthly_cost=29.00,
                next_billing_date=_next_billing_date(),
            )

        course_responses.append(
            CourseResponse(
                id=course.id,
                name=course.name,
                city=course.city,
                state=course.state,
                area_code=course.area_code,
                ivr_enabled=course.ivr_enabled,
                ivr=ivr_data,
            )
        )

    # Billing summary for the club
    active_count = sum(1 for c in course_responses if c.ivr_enabled)
    has_pm = (
        bool(club.stripe_customer_id)
        and billing_service.has_payment_method(club.stripe_customer_id)
    )
    billing = {
        "has_payment_method": has_pm,
        "monthly_total": active_count * 29.00,
        "active_courses": active_count,
    }

    return CoursesListResponse(courses=course_responses, billing=billing)


@router.post(
    "/clubs/{club_id}/courses",
    response_model=CourseResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_course(
    club_id: uuid.UUID,
    body: CreateCourseRequest,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Add a course under a club. Called during onboarding or when a new course is added."""
    if club.id != club_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    course = Course(
        id=uuid.uuid4(),
        club_id=club_id,
        name=body.name,
        city=body.city,
        state=body.state,
        zip_code=body.zip_code,
        area_code=body.area_code,
        timezone=body.timezone,
        pos_base_url=body.pos_base_url,
        pos_api_key=body.pos_api_key,
        pos_username=body.pos_username,
        pos_password=body.pos_password,
        pos_course_id=body.pos_course_id,
        pos_club_id=body.pos_club_id,
        pos_web_api_url=body.pos_web_api_url,
    )
    db.add(course)
    await db.commit()
    await db.refresh(course)

    return CourseResponse(
        id=course.id,
        name=course.name,
        city=course.city,
        state=course.state,
        area_code=course.area_code,
        ivr_enabled=course.ivr_enabled,
        ivr=None,
    )


@router.get("/courses/{course_id}", response_model=CourseResponse)
async def get_course(
    course_id: uuid.UUID,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Fetch a single course by ID."""
    result = await db.execute(
        select(Course)
        .where(Course.id == course_id, Course.club_id == club.id)
        .options(selectinload(Course.ivr_numbers))
    )
    course = result.scalar_one_or_none()
    if not course:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Course not found")

    active_ivr = next((n for n in course.ivr_numbers if n.status == "active"), None)
    ivr_data = None
    if active_ivr:
        ivr_data = IvrStatusResponse(
            phone_number=active_ivr.phone_number,
            friendly_number=_format_number(active_ivr.phone_number),
            status=active_ivr.status,
            activated_at=active_ivr.activated_at,
            calls_last_30_days=0,
            monthly_cost=29.00,
            next_billing_date=_next_billing_date(),
        )

    return CourseResponse(
        id=course.id,
        name=course.name,
        city=course.city,
        state=course.state,
        area_code=course.area_code,
        ivr_enabled=course.ivr_enabled,
        ivr=ivr_data,
    )


# ── Billing Setup ─────────────────────────────────────────────────────────────

@router.post(
    "/clubs/{club_id}/billing/setup",
    response_model=BillingSetupResponse,
)
async def get_billing_setup_url(
    club_id: uuid.UUID,
    body: BillingSetupRequest,
    club: Club = Depends(get_current_club),
    db: AsyncSession = Depends(get_db),
):
    """Return a Stripe Customer Portal URL for adding/updating a payment method.

    Called by the Angular POS when the admin clicks "Add payment method".
    Creates a Stripe Customer record for the club on first call (idempotent).
    After the admin completes the portal flow, Stripe redirects to body.return_url.
    """
    if club.id != club_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    # Create Stripe customer on first call; persist the ID so future calls reuse it
    if not club.stripe_customer_id:
        try:
            customer_id = billing_service.get_or_create_customer(club.name, club.billing_email)
        except BillingError as e:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Could not create billing account: {e}",
            )
        club.stripe_customer_id = customer_id
        await db.commit()

    try:
        setup_url = billing_service.create_billing_setup_url(club.stripe_customer_id, body.return_url)
    except BillingError as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Could not open billing portal: {e}",
        )

    return BillingSetupResponse(setup_url=setup_url)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _format_number(e164: str) -> str:
    digits = e164.lstrip("+1")
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    return e164


def _next_billing_date() -> str:
    today = datetime.utcnow()
    if today.month == 12:
        next_bill = today.replace(year=today.year + 1, month=1, day=1)
    else:
        next_bill = today.replace(month=today.month + 1, day=1)
    return next_bill.strftime("%Y-%m-%d")
