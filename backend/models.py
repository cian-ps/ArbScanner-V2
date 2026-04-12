from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict


@dataclass
class BookmakerOdds:
    bookmaker_id: str
    odds_decimal: float
    last_updated: int
    scrape_latency: int


@dataclass
class Outcome:
    outcome_id: str
    bookmakers: list[BookmakerOdds]


@dataclass
class Market:
    market_type: str
    outcomes: list[Outcome]


@dataclass
class EventSnapshot:
    event_id: str
    timestamp: int
    sport: str
    markets: list[Market]


@dataclass
class ConstituentBet:
    outcome_id: str
    bookmaker_id: str
    odds_decimal: float
    stake_proportion: float


@dataclass
class ArbitrageAlert:
    alert_id: str
    event_id: str
    timestamp: int
    sport: str
    market_type: str
    arbitrage_percentage: float
    constituent_bets: list[ConstituentBet]
    confidence_score: float
    persistence_prediction: float
    priority_score: float


class ConstituentBetResponse(BaseModel):
    outcome_id: str
    bookmaker_id: str
    odds_decimal: float
    stake_proportion: float


class ArbitrageAlertResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    alert_id: str
    event_id: str
    timestamp: int
    sport: str
    market_type: str
    arbitrage_percentage: float
    constituent_bets: list[ConstituentBetResponse]
    confidence_score: float
    persistence_prediction: float
    priority_score: float
