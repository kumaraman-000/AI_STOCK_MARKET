from __future__ import annotations

import statistics
from typing import Dict, Sequence, Tuple

from ai_trader.analysis.indicators import TechnicalAnalyzer, pct_returns
from ai_trader.analysis.models import MathematicalModel
from ai_trader.data.openai_decision import OpenAIDecisionProvider
from ai_trader.models import Candle, Fundamentals, MarketSnapshot, NewsItem, OpenAIDecisionInsight, OrderBook, TradingSignal, WebResearchInsight
from ai_trader.utils import clamp


class DecisionEngine:
    def __init__(self, openai_decision: OpenAIDecisionProvider | None = None) -> None:
        self.technical = TechnicalAnalyzer()
        self.model = MathematicalModel()
        self.openai_decision = openai_decision

    def build_signal(
        self,
        symbol: str,
        candles: Sequence[Candle],
        quote_price: float,
        order_book: OrderBook,
        news_items: Sequence[NewsItem],
        sentiment_score: float,
        web_research: WebResearchInsight | None = None,
        market_snapshot: MarketSnapshot | None = None,
        fundamentals: Fundamentals | None = None,
        exchange: str = "NSE",
        product: str = "MIS",
        macro_score: float = 0.0,
    ) -> TradingSignal:
        indicators = self.technical.summarize(candles)
        technical_score = self.technical.score(candles, indicators)
        model_score, model_insight = self.model.score(candles)
        historical_score = historical_pattern_score(candles)

        traditional_score = (
            technical_score * 0.40
            + sentiment_score * 0.30
            + historical_score * 0.20
            + macro_score * 0.10
        )
        traditional_score = clamp((traditional_score * 0.75) + (model_score * 0.25), -1.0, 1.0)
        openai_insight = self._openai_overlay(
            symbol=symbol,
            exchange=exchange,
            product=product,
            candles=candles,
            quote_price=quote_price,
            indicators=indicators,
            technical_score=technical_score,
            model_score=model_score,
            model_insight=model_insight,
            market_snapshot=market_snapshot,
            fundamentals=fundamentals,
            historical_score=historical_score,
            sentiment_score=sentiment_score,
            news_items=news_items,
            web_research=web_research,
            traditional_score=traditional_score,
        )
        combined = self._combined_score(traditional_score, openai_insight)

        entry, target, stop = price_plan(quote_price, combined, indicators["atr"])
        return TradingSignal(
            stock_name=symbol.upper(),
            current_price=round(quote_price, 2),
            predicted_direction=direction_from_score(combined),
            confidence_score=round(50 + abs(combined) * 45, 2),
            suggested_action=action_from_score(combined),
            entry_price=entry,
            exit_target=target,
            stop_loss=stop,
            risk_level=risk_level(indicators["volatility"], abs(combined), order_book),
            key_reasons=[
                technical_reason(indicators, technical_score),
                market_snapshot_reason(market_snapshot),
                fundamentals_reason(fundamentals),
                sentiment_reason(news_items, sentiment_score),
                web_research_reason(web_research),
                f"Mathematical model: {model_insight}",
                openai_decision_reason(openai_insight),
                "Decision weights: traditional score 70% + OpenAI decision overlay 30% when OpenAI is available.",
            ],
        )

    def _openai_overlay(
        self,
        symbol: str,
        exchange: str,
        product: str,
        candles: Sequence[Candle],
        quote_price: float,
        indicators: Dict[str, float],
        technical_score: float,
        model_score: float,
        model_insight: str,
        market_snapshot: MarketSnapshot | None,
        fundamentals: Fundamentals | None,
        historical_score: float,
        sentiment_score: float,
        news_items: Sequence[NewsItem],
        web_research: WebResearchInsight | None,
        traditional_score: float,
    ) -> OpenAIDecisionInsight | None:
        if not self.openai_decision:
            return None
        return self.openai_decision.review(
            symbol=symbol,
            exchange=exchange,
            product=product,
            candles=candles,
            current_price=quote_price,
            indicators=indicators,
            technical_score=technical_score,
            mathematical_score=model_score,
            mathematical_insight=model_insight,
            market_snapshot=market_snapshot,
            fundamentals=fundamentals,
            historical_score=historical_score,
            sentiment_score=sentiment_score,
            news_items=news_items,
            web_research=web_research,
            traditional_score=traditional_score,
        )

    @staticmethod
    def _combined_score(traditional_score: float, openai_insight: OpenAIDecisionInsight | None) -> float:
        if not openai_insight or openai_insight.error:
            return traditional_score
        confidence_weight = clamp(openai_insight.confidence / 100, 0.0, 1.0)
        openai_weight = 0.30 * confidence_weight
        traditional_weight = 1.0 - openai_weight
        return clamp((traditional_score * traditional_weight) + (openai_insight.score * openai_weight), -1.0, 1.0)


def historical_pattern_score(candles: Sequence[Candle]) -> float:
    closes = [c.close for c in candles]
    returns = pct_returns(closes)
    if not returns:
        return 0.0
    recent = statistics.mean(returns[-min(5, len(returns)):])
    longer = statistics.mean(returns)
    return clamp((recent - longer) * 20, -1.0, 1.0)


def price_plan(price: float, score: float, atr_value: float) -> Tuple[float, float, float]:
    buffer = max(atr_value, price * 0.01)
    if score > 0.18:
        return round(price, 2), round(price + (1.8 * buffer), 2), round(price - buffer, 2)
    if score < -0.18:
        return round(price, 2), round(price - (1.8 * buffer), 2), round(price + buffer, 2)
    return round(price, 2), round(price, 2), round(price, 2)


def risk_level(volatility: float, conviction: float, order_book: OrderBook) -> str:
    spread = abs(order_book.ask_price - order_book.bid_price)
    midpoint = (order_book.ask_price + order_book.bid_price) / 2 or 1.0
    spread_pct = spread / midpoint
    if volatility > 0.035 or spread_pct > 0.004 or conviction < 0.25:
        return "HIGH"
    if volatility > 0.02 or conviction < 0.45:
        return "MEDIUM"
    return "LOW"


def direction_from_score(score: float) -> str:
    if score > 0.18:
        return "UP"
    if score < -0.18:
        return "DOWN"
    return "SIDEWAYS"


def action_from_score(score: float) -> str:
    if score > 0.25:
        return "BUY"
    if score < -0.25:
        return "SELL"
    return "HOLD"


def technical_reason(indicators: Dict[str, float], score: float) -> str:
    trend = "bullish" if score > 0 else "bearish" if score < 0 else "mixed"
    return (
        f"Technical signals: {trend}; RSI {indicators['rsi']:.1f}, MACD {indicators['macd']:.2f}, "
        f"SMA5 {indicators['sma_5']:.2f} vs SMA20 {indicators['sma_20']:.2f}, volume {indicators['volume_ratio']:.2f}x."
    )


def sentiment_reason(news_items: Sequence[NewsItem], score: float) -> str:
    label = "positive" if score > 0.15 else "negative" if score < -0.15 else "neutral"
    headlines = "; ".join(item.title for item in news_items[:2])
    return f"News sentiment: {label} ({score:+.2f}). Recent headlines: {headlines}"


def market_snapshot_reason(snapshot: MarketSnapshot | None) -> str:
    if not snapshot:
        return "Market snapshot: unavailable."
    return (
        "Market snapshot: "
        f"open {snapshot.open_price}, previous close {snapshot.previous_close}, "
        f"live volume {snapshot.live_volume}, lower circuit {snapshot.lower_circuit}, "
        f"upper circuit {snapshot.upper_circuit}."
    )


def fundamentals_reason(fundamentals: Fundamentals | None) -> str:
    if not fundamentals:
        return "Fundamentals: unavailable."
    return (
        "Fundamentals: "
        f"market cap {fundamentals.market_cap}, ROE {fundamentals.roe}, P/E {fundamentals.pe_ratio}, "
        f"EPS TTM {fundamentals.eps_ttm}, P/B {fundamentals.pb_ratio}, dividend yield {fundamentals.dividend_yield}, "
        f"industry P/E {fundamentals.industry_pe}, book value {fundamentals.book_value}, "
        f"debt/equity {fundamentals.debt_to_equity}, face value {fundamentals.face_value}. "
        f"Source: {fundamentals.source}"
    )


def web_research_reason(web_research: WebResearchInsight | None) -> str:
    if not web_research:
        return "OpenAI web research: not configured for this run."
    if web_research.error:
        return f"OpenAI web research: unavailable ({web_research.error})."
    catalysts = "; ".join(web_research.catalysts[:2]) or "none highlighted"
    risks = "; ".join(web_research.risks[:2]) or "none highlighted"
    citations = ", ".join(web_research.citations[:3]) or "no citations returned"
    return (
        "OpenAI web research: "
        f"sentiment {web_research.sentiment_score:+.2f}, risk {web_research.risk_score:.2f}. "
        f"Summary: {web_research.summary} Catalysts: {catalysts}. Risks: {risks}. Sources: {citations}"
    )


def openai_decision_reason(insight: OpenAIDecisionInsight | None) -> str:
    if not insight:
        return "OpenAI decision overlay: not configured for this run."
    if insight.error:
        return f"OpenAI decision overlay: unavailable ({insight.error})."
    warnings = "; ".join(insight.warnings[:2]) or "none"
    return (
        "OpenAI decision overlay: "
        f"score {insight.score:+.2f}, confidence {insight.confidence:.1f}%, "
        f"direction {insight.direction}, action {insight.action}, risk {insight.risk_level}. "
        f"Reasoning: {insight.reasoning} Warnings: {warnings}"
    )
