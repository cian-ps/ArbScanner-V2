from collections import deque

from backend import config
from backend.models import BookmakerOdds


def calculate_confidence_score(
    constituent_bets: list[BookmakerOdds],
    current_timestamp: int,
    sliding_window: deque,
    arb_pct: float,
) -> float:
    freshness_scores = []
    for bookmaker in constituent_bets:
        latency_score = max(
            0.0,
            1.0 - (bookmaker.scrape_latency / config.MAX_ACCEPTABLE_LATENCY_MS),
        )

        age_ms = current_timestamp - bookmaker.last_updated
        if age_ms > config.STALE_DATA_THRESHOLD_MS:
            age_score = 0.0
        elif age_ms > config.MAX_ACCEPTABLE_AGE_MS:
            age_score = 0.3
        else:
            age_score = max(0.0, 1.0 - (age_ms / config.MAX_ACCEPTABLE_AGE_MS))

        freshness_scores.append((latency_score + age_score) / 2.0)

    freshness = sum(freshness_scores) / len(freshness_scores) if freshness_scores else 0.5

    if len(sliding_window) < 2:
        consistency = 0.5
    else:
        matching = [
            value
            for value in sliding_window
            if value is not None and abs(value - arb_pct) <= config.CONSISTENCY_BAND
        ]
        consistency = len(matching) / len(sliding_window)

    reliabilities = [
        config.BOOKMAKER_RELIABILITY.get(bookmaker.bookmaker_id, config.DEFAULT_RELIABILITY)
        for bookmaker in constituent_bets
    ]
    reliability = sum(reliabilities) / len(reliabilities) if reliabilities else config.DEFAULT_RELIABILITY

    confidence = (0.40 * freshness) + (0.40 * consistency) + (0.20 * reliability)
    return min(1.0, max(0.0, confidence))


def calculate_persistence_prediction(sport: str, arb_pct: float, market_type: str) -> float:
    params = config.PERSISTENCE_PARAMS.get(sport, config.PERSISTENCE_PARAMS["soccer"])
    base = params["base_persistence"]

    profit_margin = arb_pct - 1.0
    arb_decay = params["large_arb_decay"] * (profit_margin / 0.02)
    arb_decay = min(arb_decay, 0.4)

    market_bonus = 0.0
    if "moneyline" in market_type or "h2h" in market_type:
        market_bonus = 0.05
    elif "spread" in market_type:
        market_bonus = -0.05

    persistence = base - arb_decay + market_bonus
    return min(1.0, max(0.05, persistence))
