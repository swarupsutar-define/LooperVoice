import uuid

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select

from config import settings
from database import get_db
from models.club import Club

bearer_scheme = HTTPBearer()


async def get_current_club(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Club:
    """Validate JWT from Angular POS and return the authenticated Club.

    The POS sends: Authorization: Bearer <jwt>
    JWT payload must contain: { "club_id": "<uuid>" }

    All /api/* admin endpoints use this as a dependency.
    Twilio webhook endpoints (/ivr/*) use Twilio signature validation instead.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
        )
        club_id_str: str | None = payload.get("club_id")
        if club_id_str is None:
            raise credentials_exception
        club_id = uuid.UUID(club_id_str)
    except (JWTError, ValueError):
        raise credentials_exception

    result = await db.execute(select(Club).where(Club.id == club_id))
    club = result.scalar_one_or_none()
    if club is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Club not found")

    return club


async def verify_course_ownership(course_id: uuid.UUID, club: Club, db: AsyncSession) -> None:
    """Raise 403 if the course does not belong to the authenticated club."""
    from models.course import Course
    result = await db.execute(
        select(Course).where(Course.id == course_id, Course.club_id == club.id)
    )
    if result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Course does not belong to your club",
        )
