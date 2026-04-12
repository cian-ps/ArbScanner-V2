import json
import logging

from sqlalchemy import desc, select

from backend.database import AsyncSessionLocal, PnLRecord


logger = logging.getLogger(__name__)


async def log_bet(
    user_id: int,
    alert_id: str,
    event_name: str,
    sport: str,
    stake: float,
    arb_pct: float,
    expected_profit: float,
    bookmakers: list,
    notes: str = "",
) -> dict:
    try:
        async with AsyncSessionLocal() as session:
            record = PnLRecord(
                user_id=user_id,
                alert_id=alert_id,
                event_name=event_name,
                sport=sport,
                stake=stake,
                arb_pct=arb_pct,
                expected_profit=expected_profit,
                actual_profit=None,
                outcome="PENDING",
                bookmakers_json=json.dumps(bookmakers),
                notes=notes,
            )
            session.add(record)
            await session.commit()
            await session.refresh(record)
            return {"id": record.id, "status": "logged"}
    except Exception as exc:
        logger.error("Error logging bet: %s", exc)
        return {"error": str(exc)}


async def update_bet_outcome(
    record_id: int,
    user_id: int,
    actual_profit: float,
    outcome: str,
) -> dict:
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(PnLRecord).where(PnLRecord.id == record_id, PnLRecord.user_id == user_id)
            )
            record = result.scalar_one_or_none()
            if not record:
                return {"error": "Record not found"}
            record.actual_profit = actual_profit
            record.outcome = outcome
            await session.commit()
            return {"status": "updated"}
    except Exception as exc:
        logger.error("Error updating bet outcome: %s", exc)
        return {"error": str(exc)}


async def get_user_pnl(user_id: int) -> dict:
    try:
        async with AsyncSessionLocal() as session:
            result = await session.execute(
                select(PnLRecord).where(PnLRecord.user_id == user_id).order_by(desc(PnLRecord.id)).limit(100)
            )
            records = result.scalars().all()

            bets = []
            total_staked = 0.0
            total_profit = 0.0
            wins = 0
            losses = 0
            pending = 0

            for record in records:
                bets.append(
                    {
                        "id": record.id,
                        "alert_id": record.alert_id,
                        "event_name": record.event_name,
                        "sport": record.sport,
                        "stake": record.stake,
                        "arb_pct": record.arb_pct,
                        "expected_profit": record.expected_profit,
                        "actual_profit": record.actual_profit,
                        "outcome": record.outcome,
                        "bookmakers": json.loads(record.bookmakers_json),
                        "notes": record.notes,
                    }
                )
                total_staked += record.stake
                if record.outcome == "WIN" and record.actual_profit is not None:
                    total_profit += record.actual_profit
                    wins += 1
                elif record.outcome == "LOSS" and record.actual_profit is not None:
                    total_profit += record.actual_profit
                    losses += 1
                elif record.outcome == "PENDING":
                    pending += 1

            total_bets = wins + losses
            win_rate = (wins / total_bets * 100) if total_bets > 0 else 0
            roi = (total_profit / total_staked * 100) if total_staked > 0 else 0

            return {
                "bets": bets,
                "summary": {
                    "total_bets": len(bets),
                    "total_staked": round(total_staked, 2),
                    "total_profit": round(total_profit, 2),
                    "wins": wins,
                    "losses": losses,
                    "pending": pending,
                    "win_rate": round(win_rate, 1),
                    "roi": round(roi, 2),
                },
            }
    except Exception as exc:
        logger.error("Error getting P&L: %s", exc)
        return {"bets": [], "summary": {}}
