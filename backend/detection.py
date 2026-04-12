import logging
import uuid
from collections import deque

from backend import config
from backend.models import ArbitrageAlert, ConstituentBet, EventSnapshot
from backend.scoring import calculate_confidence_score, calculate_persistence_prediction


logger = logging.getLogger(__name__)

_sliding_windows: dict[tuple[str, str], deque] = {}
_window_last_seen: dict[tuple[str, str], int] = {}


def detect_arbitrage(snapshot: EventSnapshot) -> list[ArbitrageAlert]:
    alerts = []

    for market in snapshot.markets:
        best_odds_per_outcome = {}
        for outcome in market.outcomes:
            if not outcome.bookmakers:
                continue
            best_odds_per_outcome[outcome.outcome_id] = max(
                outcome.bookmakers,
                key=lambda bookmaker: bookmaker.odds_decimal,
            )

        if len(best_odds_per_outcome) < 2:
            _update_sliding_window(
                snapshot.event_id,
                market.market_type,
                None,
                snapshot.timestamp,
            )
            continue

        best_odds_per_outcome = _enforce_different_bookmakers(market.outcomes, best_odds_per_outcome)
        if best_odds_per_outcome is None:
            _update_sliding_window(
                snapshot.event_id,
                market.market_type,
                None,
                snapshot.timestamp,
            )
            continue

        implied_sum = sum(
            1.0 / bookmaker.odds_decimal
            for bookmaker in best_odds_per_outcome.values()
            if bookmaker.odds_decimal > 0
        )

        if implied_sum >= 1.0:
            _update_sliding_window(
                snapshot.event_id,
                market.market_type,
                None,
                snapshot.timestamp,
            )
            continue

        arb_pct = 1.0 / implied_sum
        if arb_pct > 1.15:
            logger.warning(
                "Skipping likely data artifact: %s | %s | arb_pct=%.4f",
                snapshot.event_id,
                market.market_type,
                arb_pct,
            )
            _update_sliding_window(
                snapshot.event_id,
                market.market_type,
                None,
                snapshot.timestamp,
            )
            continue

        _update_sliding_window(
            snapshot.event_id,
            market.market_type,
            arb_pct,
            snapshot.timestamp,
        )

        if arb_pct < config.ARB_THRESHOLD:
            continue

        constituent_bets = []
        for outcome_id, bookmaker in best_odds_per_outcome.items():
            implied_probability = 1.0 / bookmaker.odds_decimal
            stake_proportion = implied_probability / implied_sum
            if stake_proportion < config.MIN_STAKE_PROPORTION:
                break
            constituent_bets.append(
                ConstituentBet(
                    outcome_id=outcome_id,
                    bookmaker_id=bookmaker.bookmaker_id,
                    odds_decimal=bookmaker.odds_decimal,
                    stake_proportion=round(stake_proportion, 4),
                )
            )

        if len(constituent_bets) != len(best_odds_per_outcome):
            continue

        window_key = (snapshot.event_id, market.market_type)
        sliding_window = _sliding_windows.get(window_key, deque())
        confidence = calculate_confidence_score(
            constituent_bets=list(best_odds_per_outcome.values()),
            current_timestamp=snapshot.timestamp,
            sliding_window=sliding_window,
            arb_pct=arb_pct,
        )
        persistence = calculate_persistence_prediction(
            sport=snapshot.sport,
            arb_pct=arb_pct,
            market_type=market.market_type,
        )
        sport_weight = config.SPORT_WEIGHTS.get(snapshot.sport, 1.0)
        priority = (arb_pct - 1.0) * confidence * persistence * sport_weight

        if priority < config.MIN_PRIORITY_SCORE:
            continue

        alerts.append(
            ArbitrageAlert(
                alert_id=f"ARB_{snapshot.sport.upper()}_{snapshot.timestamp}_{uuid.uuid4().hex[:6]}",
                event_id=snapshot.event_id,
                timestamp=snapshot.timestamp,
                sport=snapshot.sport,
                market_type=market.market_type,
                arbitrage_percentage=round(arb_pct, 6),
                constituent_bets=constituent_bets,
                confidence_score=round(confidence, 4),
                persistence_prediction=round(persistence, 4),
                priority_score=round(priority, 6),
            )
        )
        logger.info(
            "ARB DETECTED: %s | %s | %.4f | confidence=%.2f | priority=%.6f",
            snapshot.event_id,
            market.market_type,
            arb_pct,
            confidence,
            priority,
        )

    return alerts


def _update_sliding_window(
    event_id: str,
    market_type: str,
    arb_pct: float | None,
    current_timestamp: int,
):
    _prune_stale_windows(current_timestamp)
    key = (event_id, market_type)
    if key not in _sliding_windows:
        _sliding_windows[key] = deque(maxlen=config.SLIDING_WINDOW_SIZE)
    _sliding_windows[key].append(arb_pct)
    _window_last_seen[key] = current_timestamp


def _prune_stale_windows(current_timestamp: int):
    stale_keys = [
        key
        for key, last_seen in _window_last_seen.items()
        if current_timestamp - last_seen > config.STALE_DATA_THRESHOLD_MS
    ]
    for key in stale_keys:
        _window_last_seen.pop(key, None)
        _sliding_windows.pop(key, None)


def _enforce_different_bookmakers(outcomes, best_odds_per_outcome: dict) -> dict | None:
    candidate_outcomes = [
        outcome
        for outcome in outcomes
        if outcome.outcome_id in best_odds_per_outcome and outcome.bookmakers
    ]
    candidate_outcomes.sort(key=lambda outcome: len(outcome.bookmakers))

    best_assignment = None
    best_implied_sum = float("inf")

    def search(index: int, used_bookmakers: set[str], assignment: dict):
        nonlocal best_assignment, best_implied_sum

        if index == len(candidate_outcomes):
            if len(assignment) < 2:
                return
            implied_sum = sum(1.0 / bookmaker.odds_decimal for bookmaker in assignment.values())
            if implied_sum < best_implied_sum:
                best_implied_sum = implied_sum
                best_assignment = assignment.copy()
            return

        outcome = candidate_outcomes[index]
        for bookmaker in sorted(
            outcome.bookmakers,
            key=lambda entry: entry.odds_decimal,
            reverse=True,
        ):
            if bookmaker.odds_decimal <= 0 or bookmaker.bookmaker_id in used_bookmakers:
                continue
            assignment[outcome.outcome_id] = bookmaker
            used_bookmakers.add(bookmaker.bookmaker_id)
            search(index + 1, used_bookmakers, assignment)
            used_bookmakers.remove(bookmaker.bookmaker_id)
            assignment.pop(outcome.outcome_id, None)

    search(0, set(), {})
    return best_assignment
