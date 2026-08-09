from __future__ import annotations

import time
from datetime import datetime

from ai_trader.config import Settings, load_settings
from ai_trader.data.fundamentals import FundamentalsProvider
from ai_trader.data.market import MarketDataProvider, ZerodhaDataProvider
from ai_trader.data.news import NewsSentimentProvider
from ai_trader.data.openai_decision import OpenAIDecisionProvider
from ai_trader.data.openai_research import OpenAIWebResearchProvider
from ai_trader.execution.broker import Broker, ZerodhaBroker
from ai_trader.models import OrderResult, TradingSignal
from ai_trader.strategy.decision import DecisionEngine
from ai_trader.strategy.rules import AutoTradePolicy
from ai_trader.utils import format_signal


ALLOWED_EXCHANGES = {"NSE", "NFO"}
ALLOWED_PRODUCTS = {"MIS", "CNC", "NRML"}
ALLOWED_CANDLE_INTERVALS = {
    "minute",
    "3minute",
    "5minute",
    "10minute",
    "15minute",
    "30minute",
    "60minute",
    "day",
}


class TradingAssistant:
    def __init__(
        self,
        symbol: str,
        history_days: int,
        poll_seconds: int,
        exchange: str | None = None,
        product: str | None = None,
        candle_interval: str = "5minute",
        settings: Settings | None = None,
    ) -> None:
        self.settings = settings or load_settings()
        self.symbol = symbol.upper()
        self.exchange = (exchange or self.settings.exchange).upper()
        self.product = (product or self.settings.product).upper()
        self.candle_interval = candle_interval
        self.history_days = history_days
        self.poll_seconds = poll_seconds
        self._validate_inputs()
        self.market = self._build_market_provider()
        self.fundamentals = FundamentalsProvider()
        self.news = NewsSentimentProvider(self.settings.news_api_key)
        self.web_research = OpenAIWebResearchProvider(self.settings.openai_api_key, self.settings.openai_model)
        openai_decision = (
            OpenAIDecisionProvider(self.settings.openai_api_key, self.settings.openai_decision_model)
            if self.settings.enable_openai_decision
            else None
        )
        self.engine = DecisionEngine(openai_decision=openai_decision)
        self.policy = AutoTradePolicy(self.settings)
        self.broker = self._build_broker()

    def analyze(self) -> TradingSignal:
        candles = self.market.get_historical_candles(
            self.symbol,
            self.history_days,
            interval=self.candle_interval,
            exchange=self.exchange,
        )
        quote, order_book = self.market.get_quote(self.symbol, exchange=self.exchange)
        market_snapshot = self.market.get_market_snapshot(self.symbol, exchange=self.exchange)
        fundamentals = self.fundamentals.get(self.symbol)
        news_items = self.news.fetch(self.symbol)
        news_sentiment = self.news.aggregate_score(news_items)
        research = self.web_research.research(self._research_query()) if self.settings.enable_openai_research else None
        sentiment = self._combined_sentiment(news_sentiment, research)
        return self.engine.build_signal(
            symbol=self.symbol,
            candles=candles,
            quote_price=quote,
            order_book=order_book,
            news_items=news_items,
            sentiment_score=sentiment,
            web_research=research,
            market_snapshot=market_snapshot,
            fundamentals=fundamentals,
            exchange=self.exchange,
            product=self.product,
            macro_score=self.settings.macro_score,
        )

    def trade_once(self) -> OrderResult:
        signal = self.analyze()
        print(format_signal(signal))
        decision = self.policy.decide(signal, self.exchange, self.product)
        result = self.broker.execute(decision)
        print(format_order_result(result))
        return result

    def run_forever(self) -> None:
        while True:
            print(f"\n=== Auto Trader Update: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===")
            self.trade_once()
            time.sleep(self.poll_seconds)

    def _build_market_provider(self) -> MarketDataProvider:
        return ZerodhaDataProvider(self.settings.kite_api_key, self.settings.kite_access_token)

    def _build_broker(self) -> Broker:
        return ZerodhaBroker(self.settings)

    def _combined_sentiment(self, news_sentiment: float, research: object | None) -> float:
        if not research or getattr(research, "error", None):
            return news_sentiment
        research_sentiment = float(getattr(research, "sentiment_score", 0.0))
        research_risk = float(getattr(research, "risk_score", 0.0))
        risk_penalty = min(research_risk * 0.35, 0.35)
        return max(-1.0, min(1.0, (news_sentiment * 0.45) + (research_sentiment * 0.55) - risk_penalty))

    def _research_query(self) -> str:
        if self.exchange == "NFO":
            upper = self.symbol.upper()
            for name in ("BANKNIFTY", "FINNIFTY", "MIDCPNIFTY", "NIFTY"):
                if upper.startswith(name):
                    return f"{name} index India"
        return f"{self.symbol} India stock"

    def _validate_inputs(self) -> None:
        if not self.symbol:
            raise ValueError("symbol is required.")
        if self.exchange not in ALLOWED_EXCHANGES:
            raise ValueError(f"Unsupported exchange {self.exchange}. Allowed: {', '.join(sorted(ALLOWED_EXCHANGES))}.")
        if self.product not in ALLOWED_PRODUCTS:
            raise ValueError(f"Unsupported product {self.product}. Allowed: {', '.join(sorted(ALLOWED_PRODUCTS))}.")
        if self.exchange == "NSE" and self.product == "NRML":
            raise ValueError("NRML is not valid for NSE equity mode.")
        if self.exchange == "NFO" and self.product == "CNC":
            raise ValueError("CNC is not valid for NFO F&O mode.")
        if self.candle_interval not in ALLOWED_CANDLE_INTERVALS:
            raise ValueError(
                f"Unsupported candle interval {self.candle_interval}. "
                f"Allowed: {', '.join(sorted(ALLOWED_CANDLE_INTERVALS))}."
            )
        if self.history_days < 1:
            raise ValueError("history_days must be at least 1.")
        if self.poll_seconds < 5:
            raise ValueError("poll_seconds must be at least 5.")


def format_order_result(result: OrderResult) -> str:
    return (
        f"Order Mode: {result.mode}\n"
        f"Order Exchange: {result.exchange}\n"
        f"Order Product: {result.product}\n"
        f"Order Status: {result.status}\n"
        f"Order Action: {result.action}\n"
        f"Order Quantity: {result.quantity}\n"
        f"Order ID: {result.order_id or '-'}\n"
        f"Order Message: {result.message}\n"
    )
