import asyncio
import sys
import time

sys.path.insert(0, '.')

from sqlalchemy import delete
from backend.database import engine, AlertRecord
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def clean():
    async with AsyncSessionLocal() as session:
        # Delete alerts with unrealistic arb percentages above 15%
        result = await session.execute(
            delete(AlertRecord).where(AlertRecord.arbitrage_percentage > 1.15)
        )
        deleted = result.rowcount
        await session.commit()
        print(f"Deleted {deleted} corrupted alert records")

        # Also delete very old alerts (older than 7 days) to keep DB clean
        cutoff = int(time.time() * 1000) - (7 * 24 * 60 * 60 * 1000)
        result2 = await session.execute(
            delete(AlertRecord).where(AlertRecord.timestamp < cutoff)
        )
        deleted2 = result2.rowcount
        await session.commit()
        print(f"Deleted {deleted2} old alert records older than 7 days")


asyncio.run(clean())
