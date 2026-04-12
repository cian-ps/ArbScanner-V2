import time
from collections import deque

from backend.config import ARB_THRESHOLD
from backend.models import ArbitrageAlert, BookmakerOdds, EventSnapshot
from backend.scoring import calculate_confidence_score, calculate_persistence_prediction


def make_bm(bookmaker_id: str = "bm_a", odds: float = 2.0, latency: int = 100, age_ms: int = 500):
    now = int(time.time() * 1000)
    return BookmakerOdds(
        bookmaker_id=bookmaker_id,
        odds_decimal=odds,
        last_updated=now - age_ms,
        scrape_latency=latency,
    )


def test_models_and_config_import():
    assert ARB_THRESHOLD > 1.0
    assert EventSnapshot.__name__ == "EventSnapshot"
    assert ArbitrageAlert.__name__ == "ArbitrageAlert"


def test_high_confidence_fresh_consistent():
    bms = [
        make_bm("pinnacle", latency=50, age_ms=100),
        make_bm("bet365", latency=80, age_ms=200),
    ]
    window = deque([1.015, 1.014, 1.016, 1.015], maxlen=10)
    score = calculate_confidence_score(bms, int(time.time() * 1000), window, 1.015)
    assert score > 0.7
    assert round(score, 3) == 0.968


def test_low_confidence_stale_data():
    bms = [make_bm("unknown_bm", latency=600, age_ms=25000)]
    window = deque([None, None, None, None], maxlen=10)
    score = calculate_confidence_score(bms, int(time.time() * 1000), window, 1.010)
    assert score < 0.4


def test_low_quality_signal_is_heavily_penalized():
    bms = [
        make_bm("unknown_bm", latency=450, age_ms=2000),
        make_bm("unknown_bm", latency=100, age_ms=100),
    ]
    window = deque([None, None, None, None, 1.5], maxlen=10)
    score = calculate_confidence_score(bms, int(time.time() * 1000), window, 1.012)
    assert round(score, 3) == 0.439


def test_persistence_tennis_small_arb():
    prediction = calculate_persistence_prediction("tennis", 1.008, "h2h")
    assert 0.4 < prediction < 0.8


def test_persistence_large_arb_decays_faster():
    small = calculate_persistence_prediction("soccer", 1.005, "h2h")
    large = calculate_persistence_prediction("soccer", 1.06, "h2h")
    assert large < small
