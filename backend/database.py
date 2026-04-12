import json
import datetime
import logging
from typing import Optional

from sqlalchemy import Float, Integer, String, Text, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from backend import config
from backend.models import ArbitrageAlert


logger = logging.getLogger(__name__)

engine = create_async_engine(config.DATABASE_URL, echo=False)
AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class AlertRecord(Base):
    __tablename__ = "alerts"

    alert_id: Mapped[str] = mapped_column(String, primary_key=True)
    event_id: Mapped[str] = mapped_column(String, index=True)
    timestamp: Mapped[int] = mapped_column(Integer, index=True)
    sport: Mapped[str] = mapped_column(String)
    market_type: Mapped[str] = mapped_column(String)
    arbitrage_percentage: Mapped[float] = mapped_column(Float)
    constituent_bets_json: Mapped[str] = mapped_column(Text)
    confidence_score: Mapped[float] = mapped_column(Float)
    persistence_prediction: Mapped[float] = mapped_column(Float)
    priority_score: Mapped[float] = mapped_column(Float)


class UserRecord(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    name: Mapped[str] = mapped_column(String)
    password_hash: Mapped[str] = mapped_column(String)
    is_verified: Mapped[bool] = mapped_column(default=False)
    tier: Mapped[str] = mapped_column(String, default="free")
    created_at: Mapped[int] = mapped_column(Integer, default=lambda: int(datetime.datetime.utcnow().timestamp() * 1000))
    daily_alert_count: Mapped[int] = mapped_column(Integer, default=0)
    daily_reset_date: Mapped[str] = mapped_column(String, default="")
    subscription_id: Mapped[str] = mapped_column(String, default="", nullable=True)


class PnLRecord(Base):
    __tablename__ = "pnl"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, index=True)
    alert_id: Mapped[str] = mapped_column(String)
    event_name: Mapped[str] = mapped_column(String)
    sport: Mapped[str] = mapped_column(String)
    stake: Mapped[float] = mapped_column(Float)
    arb_pct: Mapped[float] = mapped_column(Float)
    expected_profit: Mapped[float] = mapped_column(Float)
    actual_profit: Mapped[float] = mapped_column(Float, nullable=True)
    outcome: Mapped[str] = mapped_column(String, default="PENDING")
    bookmakers_json: Mapped[str] = mapped_column(Text)
    notes: Mapped[str] = mapped_column(String, default="")


async def init_db():
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    logger.info("Database initialized")


async def save_alert(alert: ArbitrageAlert):
    try:
        bets_json = json.dumps(
            [
                {
                    "outcome_id": bet.outcome_id,
                    "bookmaker_id": bet.bookmaker_id,
                    "odds_decimal": bet.odds_decimal,
                    "stake_proportion": bet.stake_proportion,
                }
                for bet in alert.constituent_bets
            ]
        )
        record = AlertRecord(
            alert_id=alert.alert_id,
            event_id=alert.event_id,
            timestamp=alert.timestamp,
            sport=alert.sport,
            market_type=alert.market_type,
            arbitrage_percentage=alert.arbitrage_percentage,
            constituent_bets_json=bets_json,
            confidence_score=alert.confidence_score,
            persistence_prediction=alert.persistence_prediction,
            priority_score=alert.priority_score,
        )
        async with AsyncSessionLocal() as session:
            session.add(record)
            await session.commit()
    except Exception as exc:
        logger.error("Error saving alert: %s", exc)


async def get_recent_alerts(limit: int = 50) -> list[dict]:
    normalized_limit = max(1, min(limit, 500))
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(AlertRecord).order_by(desc(AlertRecord.timestamp)).limit(normalized_limit)
            )
            records = result.scalars().all()
    except Exception as exc:
        logger.error("Error fetching alerts: %s", exc)
        return []

    alerts = []
    for record in records:
        alerts.append(
            {
                "alert_id": record.alert_id,
                "event_id": record.event_id,
                "timestamp": record.timestamp,
                "sport": record.sport,
                "market_type": record.market_type,
                "arbitrage_percentage": record.arbitrage_percentage,
                "constituent_bets": json.loads(record.constituent_bets_json),
                "confidence_score": record.confidence_score,
                "persistence_prediction": record.persistence_prediction,
                "priority_score": record.priority_score,
            }
        )
    return alerts


async def get_filtered_alerts(
    limit: int = 200,
    offset: int = 0,
    sport: str = None,
    min_confidence: float = 0.0,
    min_arb: float = 1.0,
) -> list[dict]:
    try:
        async with AsyncSessionLocal() as session:
            query = select(AlertRecord).order_by(desc(AlertRecord.timestamp))
            if sport:
                query = query.where(AlertRecord.sport == sport)
            if min_confidence > 0:
                query = query.where(AlertRecord.confidence_score >= min_confidence)
            if min_arb > 1.0:
                query = query.where(AlertRecord.arbitrage_percentage >= min_arb)
            query = query.offset(max(0, offset)).limit(max(1, min(limit, 500)))
            result = await session.execute(query)
            records = result.scalars().all()
            alerts = []
            for record in records:
                alerts.append(
                    {
                        "alert_id": record.alert_id,
                        "event_id": record.event_id,
                        "timestamp": record.timestamp,
                        "sport": record.sport,
                        "market_type": record.market_type,
                        "arbitrage_percentage": record.arbitrage_percentage,
                        "constituent_bets": json.loads(record.constituent_bets_json),
                        "confidence_score": record.confidence_score,
                        "persistence_prediction": record.persistence_prediction,
                        "priority_score": record.priority_score,
                    }
                )
            return alerts
    except Exception as exc:
        logger.error("Error in get_filtered_alerts: %s", exc)
        return []


async def get_alert_count() -> int:
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(select(func.count()).select_from(AlertRecord))
            count = result.scalar_one()
            return int(count)
    except Exception as exc:
        logger.error("Error counting alerts: %s", exc)
        return 0


async def create_user(email: str, name: str, password_hash: str) -> UserRecord:
    async with AsyncSessionLocal() as session:
        user = UserRecord(email=email, name=name, password_hash=password_hash)
        session.add(user)
        await session.commit()
        await session.refresh(user)
        return user


async def get_user_by_email(email: str) -> Optional[UserRecord]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(UserRecord).where(UserRecord.email == email))
        return result.scalar_one_or_none()


async def verify_user_email(email: str) -> bool:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(UserRecord).where(UserRecord.email == email))
        user = result.scalar_one_or_none()
        if user:
            user.is_verified = True
            await session.commit()
            return True
        return False


async def get_user_by_id(user_id: int) -> Optional[UserRecord]:
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(UserRecord).where(UserRecord.id == user_id))
        return result.scalar_one_or_none()


async def increment_daily_alert_count(user_id: int) -> int:
    today = datetime.date.today().isoformat()
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(UserRecord).where(UserRecord.id == user_id))
        user = result.scalar_one_or_none()
        if not user:
            return 0
        if user.daily_reset_date != today:
            user.daily_alert_count = 0
            user.daily_reset_date = today
        user.daily_alert_count += 1
        await session.commit()
        return user.daily_alert_count


async def update_user_tier(email: str, tier: str, subscription_id: str = None) -> bool:
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserRecord).where(UserRecord.email == email)
            )
            user = result.scalar_one_or_none()
            if not user:
                logger.error(f"update_user_tier: user not found for email {email}")
                return False
            user.tier = tier
            user.subscription_id = subscription_id or ""
            await session.commit()
            logger.info(f"Updated {email} tier to {tier}")
            return True
    except Exception as e:
        logger.error(f"Error updating user tier: {e}")
        return False


async def get_all_users(limit: int = 100, offset: int = 0) -> list[dict]:
    """Return all registered users for admin view."""
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(UserRecord)
                .order_by(desc(UserRecord.created_at))
                .limit(limit)
                .offset(offset)
            )
            users = result.scalars().all()
            return [
                {
                    "id": u.id,
                    "email": u.email,
                    "name": u.name,
                    "tier": u.tier,
                    "is_verified": u.is_verified,
                    "daily_alert_count": u.daily_alert_count,
                    "created_at": u.created_at,
                }
                for u in users
            ]
    except Exception as e:
        logger.error(f"Error fetching all users: {e}")
        return []


async def get_user_stats() -> dict:
    """Return aggregate user statistics for admin dashboard."""
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(select(UserRecord))
            users = result.scalars().all()
            total = len(users)
            pro = sum(1 for u in users if u.tier == "pro")
            free = sum(1 for u in users if u.tier == "free")
            admin_count = sum(1 for u in users if u.tier == "admin")
            verified = sum(1 for u in users if u.is_verified)
            return {
                "total_users": total,
                "pro_users": pro,
                "free_users": free,
                "admin_users": admin_count,
                "verified_users": verified,
                "unverified_users": total - verified,
            }
    except Exception as e:
        logger.error(f"Error getting user stats: {e}")
        return {}
