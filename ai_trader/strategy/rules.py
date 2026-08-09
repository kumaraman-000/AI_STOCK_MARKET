from __future__ import annotations

from ai_trader.config import Settings
from ai_trader.models import TradeDecision, TradingSignal
from ai_trader.storage import PositionStore


class AutoTradePolicy:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.positions = PositionStore()

    def decide(self, signal: TradingSignal, exchange: str, product: str) -> TradeDecision:
        action = signal.suggested_action
        reasons = []

        if action == "HOLD":
            reasons.append("Signal action is HOLD.")
            return self._skip(signal, exchange, product, reasons)

        current_position = self.positions.quantity(signal.stock_name, exchange, product)
        if action == "BUY" and current_position > 0:
            reasons.append(f"Existing position quantity is {current_position}; repeated BUY is blocked.")
        if action == "SELL" and current_position <= 0:
            reasons.append("No open long position exists; SELL is blocked to avoid opening a short position.")

        if signal.confidence_score < self.settings.min_confidence:
            reasons.append(f"Confidence {signal.confidence_score}% is below {self.settings.min_confidence}%.")

        if signal.risk_level == "HIGH" and not self.settings.allow_high_risk:
            reasons.append("Risk level is HIGH and high-risk trades are disabled.")

        if reasons:
            return self._skip(signal, exchange, product, reasons)

        return TradeDecision(
            symbol=signal.stock_name,
            exchange=exchange,
            product=product,
            action=action,
            quantity=self.settings.max_quantity,
            reason="Auto-trade policy passed confidence and risk filters.",
            signal=signal,
        )

    @staticmethod
    def _skip(signal: TradingSignal, exchange: str, product: str, reasons: list[str]) -> TradeDecision:
        return TradeDecision(
            symbol=signal.stock_name,
            exchange=exchange,
            product=product,
            action="SKIP",
            quantity=0,
            reason=" ".join(reasons),
            signal=signal,
        )
