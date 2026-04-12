"""
Run this once to create your admin account or upgrade an existing account to admin.
Usage: python scripts/create_admin.py
"""
import asyncio
import sys

sys.path.insert(0, '.')

from backend.database import AsyncSessionLocal, UserRecord, init_db
from backend.auth import hash_password
from backend import config
from sqlalchemy import select


async def create_admin():
    await init_db()

    email = config.ADMIN_EMAIL
    password = config.ADMIN_PASSWORD

    if not email or not password:
        print("ERROR: Set ADMIN_EMAIL and ADMIN_PASSWORD in .env first")
        return

    async with AsyncSessionLocal() as session:
        result = await session.execute(
            select(UserRecord).where(UserRecord.email == email)
        )
        user = result.scalar_one_or_none()

        if user:
            user.tier = "admin"
            user.is_verified = True
            await session.commit()
            print(f"SUCCESS: Upgraded existing account {email} to admin tier")
        else:
            user = UserRecord(
                email=email,
                name="Admin",
                password_hash=hash_password(password),
                is_verified=True,
                tier="admin",
            )
            session.add(user)
            await session.commit()
            print(f"SUCCESS: Created new admin account: {email}")

        print(f"Login at http://localhost:8000 with email: {email}")


asyncio.run(create_admin())
