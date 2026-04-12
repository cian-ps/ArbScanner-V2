"""Configuration scaffold for the arb scanner."""

import os
from typing import Iterable

from dotenv import load_dotenv


load_dotenv()


def _parse_csv(value: str, default: Iterable[str]) -> list[str]:
    items = [item.strip() for item in value.split(",") if item.strip()]
    return items or list(default)


APP_ENV = os.getenv("APP_ENV", "development").lower().strip()
PRODUCTION_MODE = APP_ENV in {"production", "prod"}

ODDS_API_KEY = os.getenv("ODDS_API_KEY")
ODDS_API_BASE_URL = "https://api.the-odds-api.com/v4"

SPORTS = ["tennis", "soccer", "basketball", "americanfootball", "cricket"]
POLL_INTERVAL_SECONDS = 3

ARB_THRESHOLD = 1.005
MIN_PRIORITY_SCORE = 0.0005
MIN_STAKE_PROPORTION = 0.01

SLIDING_WINDOW_SIZE = 10
CONSISTENCY_BAND = 0.002

SPORT_WEIGHTS = {
    "tennis": 1.2,
    "football": 1.0,
    "soccer": 1.0,
    "basketball": 0.9,
    "hockey": 0.8,
    "americanfootball": 0.9,
    "cricket": 0.85,
}

BOOKMAKER_RELIABILITY = {
    "draftkings": 0.98,
    "fanduel": 0.98,
    "betmgm": 0.97,
    "pointsbet": 0.96,
    "unibet": 0.97,
    "betfair": 0.98,
    "pinnacle": 0.99,
    "bet365": 0.98,
    "williamhill": 0.97,
    "bwin": 0.96,
    "888sport": 0.95,
    "betway": 0.95,
}
DEFAULT_RELIABILITY = 0.85

MAX_ACCEPTABLE_LATENCY_MS = 500
MAX_ACCEPTABLE_AGE_MS = 10000
STALE_DATA_THRESHOLD_MS = 30000

PERSISTENCE_PARAMS = {
    "tennis": {
        "base_persistence": 0.6,
        "large_arb_decay": 0.15,
        "volatility_penalty": 0.3,
    },
    "soccer": {
        "base_persistence": 0.65,
        "large_arb_decay": 0.12,
        "volatility_penalty": 0.2,
    },
    "basketball": {
        "base_persistence": 0.5,
        "large_arb_decay": 0.18,
        "volatility_penalty": 0.35,
    },
    "hockey": {
        "base_persistence": 0.55,
        "large_arb_decay": 0.14,
        "volatility_penalty": 0.25,
    },
    "football": {
        "base_persistence": 0.65,
        "large_arb_decay": 0.10,
        "volatility_penalty": 0.2,
    },
}

DATABASE_URL = "sqlite+aiosqlite:///./arb_scanner.db"

API_HOST = "0.0.0.0"
API_PORT = 8000
ALLOWED_ORIGINS = _parse_csv(
    os.getenv("ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000"),
    ["http://localhost:8000", "http://127.0.0.1:8000"],
)
MINIMAX_API_KEY = os.getenv("MINIMAX_API_KEY", "")
KIMI_API_KEY = os.getenv("KIMI_API_KEY", "")

# Authentication
SECRET_KEY = os.getenv("SECRET_KEY", "change-this-in-production-use-long-random-string")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7

# SendGrid Email
SENDGRID_API_KEY = os.getenv("SENDGRID_API_KEY", "")
SENDGRID_FROM_EMAIL = os.getenv("SENDGRID_FROM_EMAIL", "")
APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:8000")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_MIN_TIER = os.getenv("TELEGRAM_MIN_TIER", "A").strip().upper() or "A"

# Subscription tiers
FREE_DAILY_ALERT_LIMIT = 10
PRO_MONTHLY_PRICE = 29

# Lemon Squeezy
LEMONSQUEEZY_API_KEY = os.getenv("LEMONSQUEEZY_API_KEY", "")
LEMONSQUEEZY_STORE_ID = os.getenv("LEMONSQUEEZY_STORE_ID", "")
LEMONSQUEEZY_VARIANT_ID = os.getenv("LEMONSQUEEZY_VARIANT_ID", "")
LEMONSQUEEZY_WEBHOOK_SECRET = os.getenv("LEMONSQUEEZY_WEBHOOK_SECRET", "")
LEMONSQUEEZY_CHECKOUT_URL = os.getenv("LEMONSQUEEZY_CHECKOUT_URL", "")

# Admin account
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")


def validate_startup_config():
    if not PRODUCTION_MODE:
        return

    missing = []
    if not ODDS_API_KEY:
        missing.append("ODDS_API_KEY")
    if not SECRET_KEY or SECRET_KEY == "change-this-in-production-use-long-random-string":
        missing.append("SECRET_KEY")
    if not ADMIN_EMAIL:
        missing.append("ADMIN_EMAIL")
    if not ADMIN_PASSWORD:
        missing.append("ADMIN_PASSWORD")
    if not SENDGRID_API_KEY:
        missing.append("SENDGRID_API_KEY")
    if not SENDGRID_FROM_EMAIL:
        missing.append("SENDGRID_FROM_EMAIL")
    if not APP_BASE_URL:
        missing.append("APP_BASE_URL")
    if not ALLOWED_ORIGINS:
        missing.append("ALLOWED_ORIGINS")

    if missing:
        raise RuntimeError(
            "Missing required production environment variables: " + ", ".join(missing)
        )
