from __future__ import annotations

from .models import TradingSignal


def clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def format_signal(signal: TradingSignal) -> str:
    reasons = "\n".join(f"  - {reason}" for reason in signal.key_reasons)
    return f"""
Stock Name: {signal.stock_name}
Current Price: {signal.current_price}
Predicted Direction: {signal.predicted_direction}
Confidence Score: {signal.confidence_score}%
Suggested Action: {signal.suggested_action}
Entry Price: {signal.entry_price}
Exit Target: {signal.exit_target}
Stop Loss: {signal.stop_loss}
Risk Level: {signal.risk_level}
Key Reasons:
{reasons}
"""

