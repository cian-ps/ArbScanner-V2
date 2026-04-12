import asyncio
from datetime import datetime, timezone
import logging
import time

import httpx

from backend import config
from backend.models import BookmakerOdds, EventSnapshot, Market, Outcome


logger = logging.getLogger(__name__)

SPORT_KEY_MAP = {
    "tennis": "tennis",
    "soccer": "soccer",
    "basketball": "basketball_nba",
    "americanfootball": "americanfootball_nfl",
    "cricket": "cricket_test_match",
}

_live_scores: dict[str, dict] = {}


def _build_event_id(sport: str, event: dict) -> str:
    home = (event.get("home_team") or "Home").strip().replace(" ", "_")
    away = (event.get("away_team") or "Away").strip().replace(" ", "_")
    return f"{sport.upper()}_{home}_vs_{away}"


def get_live_score(event_id: str) -> dict | None:
    return _live_scores.get(event_id)


def _extract_score_display(event: dict) -> dict | None:
    scores = event.get("scores") or []
    if len(scores) < 2:
        return None

    score_map = {entry.get("name"): entry.get("score") for entry in scores if entry.get("name")}
    home_name = event.get("home_team")
    away_name = event.get("away_team")
    home_score = score_map.get(home_name)
    away_score = score_map.get(away_name)
    if home_score is None or away_score is None:
        first = scores[0]
        second = scores[1]
        home_name = first.get("name", home_name or "Home")
        away_name = second.get("name", away_name or "Away")
        home_score = first.get("score", 0)
        away_score = second.get("score", 0)

    return {
        "home_team": home_name,
        "away_team": away_name,
        "home_score": home_score,
        "away_score": away_score,
        "completed": bool(event.get("completed", False)),
        "display": f"{home_score}-{away_score}",
        "updated_at": int(time.time() * 1000),
    }


async def fetch_live_scores(sport: str):
    sport_key = SPORT_KEY_MAP.get(sport, sport)
    url = f"{config.ODDS_API_BASE_URL}/sports/{sport_key}/scores"
    params = {
        "apiKey": config.ODDS_API_KEY,
        "daysFrom": 1,
    }
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
    except Exception as exc:
        logger.debug("Unable to refresh %s scores: %s", sport, exc)
        return

    for event in data:
        event_id = _build_event_id(sport, event)
        score = _extract_score_display(event)
        if score:
            _live_scores[event_id] = score


async def fetch_live_odds(sport: str) -> list[EventSnapshot]:
    sport_key = SPORT_KEY_MAP.get(sport, sport)
    url = f"{config.ODDS_API_BASE_URL}/sports/{sport_key}/odds"
    params = {
        "apiKey": config.ODDS_API_KEY,
        "regions": "eu,uk",
        "markets": "h2h",
        "oddsFormat": "decimal",
        "daysFrom": 1,
    }

    start_time = time.time()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, params=params)
            scrape_latency = int((time.time() - start_time) * 1000)
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPStatusError as exc:
        logger.error("HTTP error fetching %s odds: %s", sport, exc.response.status_code)
        return []
    except httpx.RequestError as exc:
        logger.error("Request error fetching %s odds: %s", sport, exc)
        return []
    except Exception as exc:
        logger.error("Unexpected error fetching %s odds: %s", sport, exc)
        return []

    snapshots = []
    now_ms = int(time.time() * 1000)

    for event in data:
        event_id = _build_event_id(sport, event)
        markets = [
            market
            for market in _build_markets_from_event(event, now_ms, scrape_latency)
            if market.market_type == "h2h"
        ]
        if not markets:
            continue

        snapshots.append(
            EventSnapshot(
                event_id=event_id,
                timestamp=now_ms,
                sport=sport,
                markets=markets,
            )
        )

    return snapshots


async def run_ingestion_loop():
    while True:
        for sport in config.SPORTS:
            try:
                await fetch_live_scores(sport)
                snapshots = await fetch_live_odds(sport)
                for snapshot in snapshots:
                    yield snapshot
            except Exception as exc:
                logger.error("Error in ingestion loop for %s: %s", sport, exc)
        await asyncio.sleep(config.POLL_INTERVAL_SECONDS)


def _build_markets_from_event(event: dict, fallback_ms: int, scrape_latency: int) -> list[Market]:
    markets_by_type: dict[str, dict[str, list[BookmakerOdds]]] = {}

    for bookmaker in event.get("bookmakers", []):
        bookmaker_id = bookmaker.get("key", "unknown")
        bookmaker_last_update_ms = _parse_last_update_ms(bookmaker.get("last_update"), fallback_ms)

        for market in bookmaker.get("markets", []):
            market_key = market.get("key")
            if "betfair" in bookmaker_id and market_key == "h2h_lay":
                continue

            if not market_key:
                continue

            market_outcomes = markets_by_type.setdefault(market_key, {})
            market_last_update_ms = _parse_last_update_ms(
                market.get("last_update"),
                bookmaker_last_update_ms,
            )

            for outcome in market.get("outcomes", []):
                odds_decimal = outcome.get("price")
                if odds_decimal is None:
                    continue

                outcome_id = _normalize_outcome_id(outcome)
                market_outcomes.setdefault(outcome_id, []).append(
                    BookmakerOdds(
                        bookmaker_id=bookmaker_id,
                        odds_decimal=float(odds_decimal),
                        last_updated=market_last_update_ms,
                        scrape_latency=scrape_latency,
                    )
                )

    normalized_markets = []
    for market_type, outcome_map in markets_by_type.items():
        outcomes = [
            Outcome(outcome_id=outcome_id, bookmakers=bookmakers)
            for outcome_id, bookmakers in outcome_map.items()
            if bookmakers
        ]
        if len(outcomes) >= 2:
            normalized_markets.append(Market(market_type=market_type, outcomes=outcomes))

    return normalized_markets


def _normalize_outcome_id(outcome: dict) -> str:
    base_name = str(outcome.get("name", "unknown")).lower().replace(" ", "_")
    point = outcome.get("point")
    if point is None:
        return base_name
    return f"{base_name}_{point}"


def _parse_last_update_ms(value: str | None, fallback_ms: int) -> int:
    if not value:
        return fallback_ms

    try:
        normalized = value.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return int(parsed.timestamp() * 1000)
    except ValueError:
        return fallback_ms
