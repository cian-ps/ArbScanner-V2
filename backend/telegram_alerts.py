import logging
from datetime import datetime, timezone

import httpx

from backend import config as cfg


logger = logging.getLogger(__name__)
_TIER_RANK = {"C": 1, "B": 2, "A": 3, "S": 4}


def _value_from_alert(alert_or_values, key: str, default):
    if isinstance(alert_or_values, dict):
        return alert_or_values.get(key, default)
    return getattr(alert_or_values, key, default)


def _get_tier(alert_or_values) -> str:
    arbitrage_percentage = float(_value_from_alert(alert_or_values, "arbitrage_percentage", 1.0))
    confidence_score = float(_value_from_alert(alert_or_values, "confidence_score", 0.0))
    profit_pct = (arbitrage_percentage - 1.0) * 100

    if profit_pct >= 2.0 and confidence_score >= 0.7:
        return "S"
    if profit_pct >= 1.0 and confidence_score >= 0.6:
        return "A"
    if profit_pct >= 0.5 and confidence_score >= 0.4:
        return "B"
    return "C"


def _should_send_alert(alert_or_values) -> bool:
    if not cfg.TELEGRAM_BOT_TOKEN or not cfg.TELEGRAM_CHAT_ID:
        return False

    minimum_tier = (cfg.TELEGRAM_MIN_TIER or "A").strip().upper()
    minimum_rank = _TIER_RANK.get(minimum_tier, _TIER_RANK["A"])
    return _TIER_RANK[_get_tier(alert_or_values)] >= minimum_rank


def _format_alert_message(alert: dict, stake: float = 200.0) -> str:
    arbitrage_percentage = float(alert.get("arbitrage_percentage", 1.0))
    confidence_score = float(alert.get("confidence_score", 0.0))
    persistence_prediction = float(alert.get("persistence_prediction", 0.0))
    profit_pct = (arbitrage_percentage - 1.0) * 100
    guaranteed_profit = stake * (arbitrage_percentage - 1.0)
    tier = _get_tier(alert)

    event_id = str(alert.get("event_id", "unknown"))
    event_name = event_id.replace("_", " ").replace("-", " ").strip()
    sport = str(alert.get("sport", "unknown")).upper()
    market_type = str(alert.get("market_type", "unknown")).upper()
    timestamp = int(alert.get("timestamp", 0) or 0)
    timestamp_text = "unknown"
    if timestamp:
        if timestamp > 10_000_000_000:
            timestamp = int(timestamp / 1000)
        timestamp_text = datetime.fromtimestamp(timestamp, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    leg_lines = []
    for index, bet in enumerate(alert.get("constituent_bets", []), start=1):
        odds_decimal = float(bet.get("odds_decimal", 0.0))
        stake_proportion = float(bet.get("stake_proportion", 0.0))
        stake_amount = stake * stake_proportion
        leg_lines.append(
            f"{index}. {bet.get('outcome_id', 'outcome')} @ {bet.get('bookmaker_id', 'bookmaker')} | odds {odds_decimal:.3f} | stake ${stake_amount:.2f} ({stake_proportion * 100:.1f}%)"
        )

    lines = [
        f"ArbScanner V7 Instant Alert [{tier}]",
        f"Event: {event_name or event_id}",
        f"Sport: {sport}",
        f"Market: {market_type}",
        f"Profit: +{profit_pct:.2f}% | ${guaranteed_profit:.2f} on ${stake:.2f}",
        f"Confidence: {confidence_score * 100:.0f}%",
        f"Persistence: {persistence_prediction * 100:.0f}%",
        f"Detected: {timestamp_text}",
    ]

    if leg_lines:
        lines.append("Legs:")
        lines.extend(leg_lines)

    lines.append(f"Dashboard: {cfg.APP_BASE_URL}")
    return "\n".join(lines)


async def _post_telegram_message(text: str) -> dict:
    url = f"https://api.telegram.org/bot{cfg.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": cfg.TELEGRAM_CHAT_ID,
        "text": text,
        "disable_web_page_preview": True,
    }

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(url, json=payload)
        response.raise_for_status()
        return response.json()


async def send_telegram_alert(alert: dict, stake: float = 200.0) -> dict:
    tier = _get_tier(alert)
    if not _should_send_alert(alert):
        return {"sent": False, "tier": tier, "reason": "filtered_or_not_configured"}

    try:
        data = await _post_telegram_message(_format_alert_message(alert, stake=stake))
    except Exception as exc:
        logger.error("Telegram alert send failed: %s", exc)
        return {"sent": False, "tier": tier, "error": str(exc)}

    if not data.get("ok"):
        description = data.get("description", "Telegram API error")
        logger.error("Telegram alert rejected: %s", description)
        return {"sent": False, "tier": tier, "error": description}

    logger.info("Telegram alert sent for %s [%s]", alert.get("alert_id", "unknown"), tier)
    return {
        "sent": True,
        "tier": tier,
        "message_id": data.get("result", {}).get("message_id"),
    }


async def send_telegram_test_message() -> dict:
    if not cfg.TELEGRAM_BOT_TOKEN or not cfg.TELEGRAM_CHAT_ID:
        return {"sent": False, "reason": "telegram_not_configured"}

    message = "\n".join(
        [
            "ArbScanner V7 Telegram Test",
            f"Min tier: {(cfg.TELEGRAM_MIN_TIER or 'A').strip().upper()}",
            f"Base URL: {cfg.APP_BASE_URL}",
            f"Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        ]
    )

    try:
        data = await _post_telegram_message(message)
    except Exception as exc:
        logger.error("Telegram test message failed: %s", exc)
        return {"sent": False, "error": str(exc)}

    if not data.get("ok"):
        description = data.get("description", "Telegram API error")
        logger.error("Telegram test message rejected: %s", description)
        return {"sent": False, "error": description}

    return {"sent": True, "message_id": data.get("result", {}).get("message_id")}
