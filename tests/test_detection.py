import asyncio
import time
from collections import deque

from backend.models import ArbitrageAlert, BookmakerOdds, ConstituentBet, EventSnapshot, Market, Outcome
from backend.detection import detect_arbitrage
from backend import detection as detection_module, config
from backend.ingestion import SPORT_KEY_MAP, _build_markets_from_event, _parse_last_update_ms
from backend.database import get_recent_alerts, init_db, save_alert
import backend.main as main_module
from backend.main import app


def make_snapshot(outcomes_data: dict, sport: str = "tennis") -> EventSnapshot:
    now = int(time.time() * 1000)
    outcomes = []
    for outcome_id, bookmakers in outcomes_data.items():
        bms = [
            BookmakerOdds(
                bookmaker_id=bm_id,
                odds_decimal=odds,
                last_updated=now,
                scrape_latency=50,
            )
            for bm_id, odds in bookmakers.items()
        ]
        outcomes.append(Outcome(outcome_id=outcome_id, bookmakers=bms))

    market = Market(market_type="h2h", outcomes=outcomes)
    return EventSnapshot(
        event_id=f"TEST_{sport.upper()}_001",
        timestamp=now,
        sport=sport,
        markets=[market],
    )


def test_supported_sports_present():
    assert SPORT_KEY_MAP["tennis"] == "tennis"
    assert SPORT_KEY_MAP["soccer"] == "soccer"


def test_database_symbols_exist():
    assert init_db is not None
    assert get_recent_alerts is not None
    assert save_alert is not None


def test_fastapi_app_exists():
    assert app.title == "Live Arbitrage Scanner"


def test_clear_arb_detected():
    snapshot = make_snapshot(
        {
            "player1_win": {"bookmaker_A": 1.85, "bookmaker_B": 1.92},
            "player2_win": {"bookmaker_C": 2.15, "bookmaker_D": 2.05},
        }
    )
    alerts = detect_arbitrage(snapshot)
    assert len(alerts) == 1
    assert alerts[0].arbitrage_percentage > 1.005
    assert alerts[0].arbitrage_percentage < 1.02


def test_no_arb_returns_empty():
    snapshot = make_snapshot(
        {
            "home_win": {"bookmaker_A": 1.80},
            "away_win": {"bookmaker_B": 2.15},
        }
    )
    alerts = detect_arbitrage(snapshot)
    assert len(alerts) == 0


def test_three_way_arb_soccer():
    snapshot = make_snapshot(
        {
            "home_win": {"bm1": 3.00},
            "draw": {"bm2": 3.40},
            "away_win": {"bm3": 3.20},
        },
        sport="soccer",
    )
    alerts = detect_arbitrage(snapshot)
    assert len(alerts) == 1
    assert alerts[0].arbitrage_percentage > 1.06


def test_different_bookmakers_enforced():
    snapshot = make_snapshot(
        {
            "player1_win": {"bookmaker_A": 2.10},
            "player2_win": {"bookmaker_A": 2.10},
        }
    )
    alerts = detect_arbitrage(snapshot)
    assert len(alerts) == 0


def test_empty_bookmakers_handled():
    now = int(time.time() * 1000)
    outcomes = [
        Outcome(outcome_id="home_win", bookmakers=[]),
        Outcome(
            outcome_id="away_win",
            bookmakers=[BookmakerOdds("bm1", 1.95, now, 50)],
        ),
    ]
    market = Market(market_type="h2h", outcomes=outcomes)
    snapshot = EventSnapshot("TEST_001", now, "tennis", [market])
    alerts = detect_arbitrage(snapshot)
    assert len(alerts) == 0


def test_valid_distinct_bookmaker_assignment_is_found():
    snapshot = make_snapshot(
        {
            "home": {"bm1": 3.2, "bm2": 3.0},
            "draw": {"bm1": 3.6, "bm3": 3.5},
            "away": {"bm2": 3.4, "bm3": 3.3},
        },
        sport="soccer",
    )
    alerts = detect_arbitrage(snapshot)
    assert len(alerts) == 1
    assert {bet.bookmaker_id for bet in alerts[0].constituent_bets} == {"bm1", "bm2", "bm3"}


def test_build_markets_from_event_supports_multiple_market_types():
    now_ms = int(time.time() * 1000)
    event = {
        "bookmakers": [
            {
                "key": "bm1",
                "markets": [
                    {
                        "key": "h2h",
                        "last_update": "2026-04-03T20:00:00Z",
                        "outcomes": [
                            {"name": "Home", "price": 2.1},
                            {"name": "Away", "price": 1.9},
                        ],
                    },
                    {
                        "key": "spreads",
                        "last_update": "2026-04-03T20:00:10Z",
                        "outcomes": [
                            {"name": "Home", "price": 1.95, "point": -4.5},
                            {"name": "Away", "price": 2.0, "point": 4.5},
                        ],
                    },
                ],
            }
        ]
    }

    markets = _build_markets_from_event(event, now_ms, 120)
    market_types = {market.market_type for market in markets}
    assert market_types == {"h2h", "spreads"}


def test_parse_last_update_ms_parses_iso_timestamp():
    parsed = _parse_last_update_ms("2026-04-03T20:00:00Z", fallback_ms=123)
    assert parsed > 123


def test_health_reports_inactive_when_worker_task_is_done():
    async def run_test():
        original_task = main_module._ingestion_task
        completed_task = asyncio.create_task(asyncio.sleep(0))
        await completed_task
        main_module._ingestion_task = completed_task
        try:
            result = await main_module.health()
        finally:
            main_module._ingestion_task = original_task
        assert result["ingestion_active"] is False

    asyncio.run(run_test())


def test_get_alerts_clamps_negative_limit(monkeypatch):
    captured = {}

    async def fake_get_recent_alerts(limit: int = 50):
        captured["limit"] = limit
        return []

    monkeypatch.setattr(main_module, "get_recent_alerts", fake_get_recent_alerts)
    result = asyncio.run(main_module.get_alerts(-5))
    assert captured["limit"] == 1
    assert result == {"alerts": [], "count": 0}


def test_ingestion_worker_queues_telegram_delivery_without_waiting(monkeypatch):
    async def run_test():
        async def fake_run_ingestion_loop():
            yield object()

        alert = ArbitrageAlert(
            alert_id="ARB_TEST_QUEUE_001",
            event_id="TEST_QUEUE_EVENT",
            timestamp=int(time.time() * 1000),
            sport="tennis",
            market_type="h2h",
            arbitrage_percentage=1.02,
            constituent_bets=[
                ConstituentBet(
                    outcome_id="home",
                    bookmaker_id="bm1",
                    odds_decimal=2.1,
                    stake_proportion=0.5,
                ),
                ConstituentBet(
                    outcome_id="away",
                    bookmaker_id="bm2",
                    odds_decimal=2.1,
                    stake_proportion=0.5,
                ),
            ],
            confidence_score=0.8,
            persistence_prediction=0.7,
            priority_score=0.01,
        )

        saved = []
        original_queue = getattr(main_module, "_telegram_queue", None)

        async def fake_save_alert(item):
            saved.append(item)

        async def slow_send_telegram_alert(*args, **kwargs):
            await asyncio.sleep(0.05)

        monkeypatch.setattr(main_module, "run_ingestion_loop", fake_run_ingestion_loop)
        monkeypatch.setattr(main_module, "detect_arbitrage", lambda snapshot: [alert])
        monkeypatch.setattr(main_module, "save_alert", fake_save_alert)
        monkeypatch.setattr(main_module, "send_telegram_alert", slow_send_telegram_alert)
        main_module._telegram_queue = asyncio.Queue()

        started = time.perf_counter()
        try:
            await asyncio.wait_for(main_module.ingestion_worker(), timeout=0.02)
        finally:
            elapsed = time.perf_counter() - started
            queued = await asyncio.wait_for(main_module._telegram_queue.get(), timeout=0.01)
            main_module._telegram_queue = original_queue

        assert elapsed < 0.02
        assert saved == [alert]
        assert queued["stake"] == 200
        assert queued["alert"]["alert_id"] == alert.alert_id

    asyncio.run(run_test())


def test_stats_empty_state_returns_zero_profit_not_negative(monkeypatch):
    async def fake_get_recent_alerts(limit: int = 50):
        return []

    monkeypatch.setattr(main_module, "get_recent_alerts", fake_get_recent_alerts)
    result = asyncio.run(main_module.stats())
    assert result["avg_arb_pct"] == 1.0


def test_sliding_window_cleanup_removes_stale_events():
    stale_key = ("STALE_EVENT", "h2h")
    detection_module._sliding_windows[stale_key] = deque([1.01], maxlen=config.SLIDING_WINDOW_SIZE)
    detection_module._window_last_seen[stale_key] = 0

    detection_module._update_sliding_window(
        "FRESH_EVENT",
        "h2h",
        1.02,
        current_timestamp=config.STALE_DATA_THRESHOLD_MS + 1,
    )

    assert stale_key not in detection_module._sliding_windows
