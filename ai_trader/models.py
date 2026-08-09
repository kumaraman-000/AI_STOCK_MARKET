from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional


@dataclass(frozen=True)
class Candle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True)
class OrderBook:
    bid_price: float
    bid_qty: int
    ask_price: float
    ask_qty: int
    traded_qty: int


@dataclass(frozen=True)
class MarketSnapshot:
    open_price: Optional[float]
    previous_close: Optional[float]
    live_volume: Optional[int]
    lower_circuit: Optional[float]
    upper_circuit: Optional[float]
    last_price: float


@dataclass(frozen=True)
class Fundamentals:
    market_cap: Optional[float] = None
    roe: Optional[float] = None
    pe_ratio: Optional[float] = None
    eps_ttm: Optional[float] = None
    pb_ratio: Optional[float] = None
    dividend_yield: Optional[float] = None
    industry_pe: Optional[float] = None
    book_value: Optional[float] = None
    debt_to_equity: Optional[float] = None
    face_value: Optional[float] = None
    source: str = "unavailable"


@dataclass(frozen=True)
class NewsItem:
    title: str
    source: str
    published_at: str
    sentiment: float


@dataclass(frozen=True)
class WebResearchInsight:
    enabled: bool
    company_query: str
    sentiment_score: float
    risk_score: float
    summary: str
    catalysts: List[str]
    risks: List[str]
    citations: List[str]
    error: Optional[str] = None


@dataclass(frozen=True)
class OpenAIDecisionInsight:
    enabled: bool
    score: float
    confidence: float
    direction: str
    action: str
    risk_level: str
    reasoning: str
    warnings: List[str]
    error: Optional[str] = None


@dataclass(frozen=True)
class TradingSignal:
    stock_name: str
    current_price: float
    predicted_direction: str
    confidence_score: float
    suggested_action: str
    entry_price: float
    exit_target: float
    stop_loss: float
    risk_level: str
    key_reasons: List[str]


@dataclass(frozen=True)
class TradeDecision:
    symbol: str
    exchange: str
    product: str
    action: str
    quantity: int
    reason: str
    signal: TradingSignal


@dataclass(frozen=True)
class OrderResult:
    symbol: str
    exchange: str
    product: str
    action: str
    quantity: int
    mode: str
    status: str
    order_id: Optional[str]
    message: str
