"""
seed_dev.py — One-time script to seed a Club + Course from .env credentials.

Run from the server/ directory:
    .venv\Scripts\python.exe seed_dev.py
"""

import asyncio
import uuid
from dotenv import load_dotenv

load_dotenv(override=True)

from database import AsyncSessionLocal
from models.club import Club
from models.course import Course
from sqlalchemy.future import select


async def seed():
    async with AsyncSessionLocal() as db:

        # ── Check if course already exists ────────────────────────────────────
        existing = await db.execute(
            select(Course).where(Course.pos_course_id == 103275)
        )
        if existing.scalar_one_or_none():
            print("Course pos_course_id=103275 already exists — nothing to do.")
            return

        # ── Create Club ────────────────────────────────────────────────────────
        club_id = uuid.uuid4()
        club = Club(
            id=club_id,
            name="Club Caddie Golf",
            slug="Define Course 1",
            billing_email="admin@clubcaddie.com",
            country="US",
        )
        db.add(club)
        print(f"Created club: {club.name}  (id={club_id})")

        # ── Create Course ──────────────────────────────────────────────────────
        course_id = uuid.uuid4()
        course = Course(
            id=course_id,
            club_id=club_id,
            name="Define Course 1",
            city="Phoenix",
            state="AZ",
            zip_code="85001",
            area_code="480",
            timezone="America/Phoenix",
            ivr_enabled=False,
            # Golfler POS credentials from .env
            pos_base_url="http://localhost:49521",
            pos_api_key="OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA",
            pos_username="gophie421",
            pos_password="12345678!",
            pos_course_id=103275,
            pos_club_id=103273,
            pos_web_api_url="http://localhost:58947",
        )
        db.add(course)
        print(f"Created course: {course.name}  (id={course_id}, pos_course_id=103275)")

        await db.commit()
        print("\nDone! The Angular POS LooperVoice settings should now load correctly.")
        print(f"  Club ID  : {club_id}")
        print(f"  Course ID: {course_id}")


if __name__ == "__main__":
    asyncio.run(seed())
