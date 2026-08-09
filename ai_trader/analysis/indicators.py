from __future__ import annotations

import statistics
from typing import Dict, List, Sequence, Tuple

from ai_trader.models import Candle
from ai_trader.utils import clamp


class TechnicalAnalyzer:
    """Calculates rule-based technical signals from live/historical candles.

    The analyzer has two steps:
    1. summarize(): convert raw OHLCV candles into common indicators.
    2. score(): convert those indicators into a normalized signal from -1 to +1.

    Positive score means bullish pressure, negative score means bearish pressure,
    and values near zero mean mixed/sideways evidence.
    """

    def summarize(self, candles: Sequence[Candle]) -> Dict[str, float]:
        """Build the indicator set used by the decision engine.

        Metrics:
        - SMA 5 / SMA 20: short-term trend vs broader trend.
        - EMA 12 / EMA 26: fast and slow exponential trend lines.
        - MACD: EMA12 - EMA26, used as a momentum signal.
        - RSI: overbought/oversold pressure.
        - Bollinger Bands: price location relative to recent volatility.
        - Realized volatility: risk/uncertainty from close-to-close returns.
        - ATR: candle range volatility used for target and stop-loss distance.
        - Volume ratio: latest volume compared with recent average volume.
        """
        closes = [c.close for c in candles]
        highs = [c.high for c in candles]
        lows = [c.low for c in candles]
        volumes = [c.volume for c in candles]
        if len(closes) < 5:
            raise ValueError("At least 5 candles are required for analysis.")

        upper_band, middle_band, lower_band = bollinger_bands(closes, min(20, len(closes)))
        return {
            "sma_5": sma(closes, 5),
            "sma_20": sma(closes, min(20, len(closes))),
            "ema_12": ema(closes, min(12, len(closes))),
            "ema_26": ema(closes, min(26, len(closes))),
            "macd": ema(closes, min(12, len(closes))) - ema(closes, min(26, len(closes))),
            "rsi": rsi(closes, min(14, len(closes) - 1)),
            "bb_upper": upper_band,
            "bb_middle": middle_band,
            "bb_lower": lower_band,
            "volatility": realized_volatility(closes),
            "atr": atr(highs, lows, closes, min(14, len(closes) - 1)),
            "volume_ratio": _volume_ratio(volumes),
        }

    def score(self, candles: Sequence[Candle], indicators: Dict[str, float]) -> float:
        """Convert indicators into a single bullish/bearish score.

        Scoring logic:
        - SMA5 above SMA20 supports bullish trend; below supports bearish trend.
        - Positive MACD supports bullish momentum; negative supports bearish.
        - RSI below 30 is treated as oversold/bullish; above 70 as overbought/bearish.
        - Price near the lower Bollinger Band supports bullish reversal.
        - Price near the upper Bollinger Band supports bearish pressure.
        - Unusual volume strengthens the direction of the latest candle.
        """
        latest = candles[-1].close
        score = 0.0
        score += 0.25 if indicators["sma_5"] > indicators["sma_20"] else -0.25
        score += 0.20 if indicators["macd"] > 0 else -0.20
        if indicators["rsi"] < 30:
            score += 0.20
        elif indicators["rsi"] > 70:
            score -= 0.20
        if latest <= indicators["bb_lower"]:
            score += 0.15
        elif latest >= indicators["bb_upper"]:
            score -= 0.15
        if indicators["volume_ratio"] > 1.3:
            score += 0.10 if candles[-1].close > candles[-1].open else -0.10
        return clamp(score, -1.0, 1.0)


def sma(values: Sequence[float], period: int) -> float:
    """Simple moving average over the last `period` values."""
    return statistics.mean(values[-period:])


def ema(values: Sequence[float], period: int) -> float:
    """Exponential moving average; recent values receive more weight."""
    multiplier = 2 / (period + 1)
    value = values[0]
    for item in values[1:]:
        value = (item * multiplier) + (value * (1 - multiplier))
    return value


def rsi(values: Sequence[float], period: int) -> float:
    """Relative Strength Index: compares average gains with average losses."""
    gains: List[float] = []
    losses: List[float] = []
    for previous, current in zip(values[-period - 1:-1], values[-period:]):
        change = current - previous
        gains.append(max(change, 0))
        losses.append(abs(min(change, 0)))
    avg_gain = statistics.mean(gains) if gains else 0.0
    avg_loss = statistics.mean(losses) if losses else 0.0
    if avg_loss == 0:
        return 100.0
    return 100 - (100 / (1 + (avg_gain / avg_loss)))


def bollinger_bands(values: Sequence[float], period: int) -> Tuple[float, float, float]:
    """Upper/middle/lower bands using mean +/- two standard deviations."""
    window = values[-period:]
    middle = statistics.mean(window)
    deviation = statistics.pstdev(window) if len(window) > 1 else 0.0
    return middle + (2 * deviation), middle, middle - (2 * deviation)


def atr(highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], period: int) -> float:
    """Average True Range: average candle range including gaps from prior close."""
    ranges = [
        max(highs[index] - lows[index], abs(highs[index] - closes[index - 1]), abs(lows[index] - closes[index - 1]))
        for index in range(1, len(closes))
    ]
    return statistics.mean(ranges[-period:]) if ranges else closes[-1] * 0.015


def pct_returns(values: Sequence[float]) -> List[float]:
    """Percentage close-to-close returns."""
    return [(current - previous) / previous for previous, current in zip(values[:-1], values[1:]) if previous]


def realized_volatility(values: Sequence[float]) -> float:
    """Standard deviation of percentage returns."""
    returns = pct_returns(values)
    return statistics.pstdev(returns) if len(returns) > 1 else 0.0


def _volume_ratio(volumes: Sequence[int]) -> float:
    average = statistics.mean(volumes[-min(20, len(volumes)):])
    return volumes[-1] / average if average > 0 else 1.0
