#!/usr/bin/env python3
"""Create an admin user in the database.

Run from the server/ directory:
    uv run python scripts/create_admin.py <username> <password> [--email EMAIL]

Example:
    uv run python scripts/create_admin.py swarup MySecurePass123 --email swarup@example.com
"""
import argparse
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bcrypt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from config import settings
from models.admin_user import AdminUser


async def create_admin(username: str, password: str, email: str | None = None) -> None:
    url = settings.DATABASE_URL
    if url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+asyncpg://", 1)

    engine = create_async_engine(url)
    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    try:
        async with session_factory() as db:
            existing = await db.execute(
                select(AdminUser).where(AdminUser.username == username)
            )
            if existing.scalar_one_or_none() is not None:
                print(f"Error: admin user '{username}' already exists.")
                sys.exit(1)

            hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
            user = AdminUser(
                username=username,
                email=email,
                hashed_password=hashed,
            )
            db.add(user)
            await db.commit()
            print(f"Admin user '{username}' created successfully.")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Create an admin user for the LooperVoice dashboard")
    parser.add_argument("username", help="Admin username")
    parser.add_argument("password", help="Admin password (min 8 characters)")
    parser.add_argument("--email", default=None, help="Admin email address (optional)")
    args = parser.parse_args()

    if len(args.password) < 8:
        print("Error: password must be at least 8 characters long.")
        sys.exit(1)

    asyncio.run(create_admin(args.username, args.password, args.email))


if __name__ == "__main__":
    main()
