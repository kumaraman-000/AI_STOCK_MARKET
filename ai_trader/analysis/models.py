from __future__ import annotations

import math
import statistics
from typing import Sequence, Tuple

from ai_trader.analysis.indicators import pct_returns
from ai_trader.models import Candle
from ai_trader.utils import clamp


class MathematicalModel:
    """Lightweight statistical overlay for price direction.

    This model is intentionally simple and explainable. It does not replace the
    technical analyzer or OpenAI overlay; it adds a probability-style view using
    recent returns, momentum, volatility, and Monte Carlo simulation.
    """

    def score(self, candles: Sequence[Candle]) -> Tuple[float, str]:
        """Return a normalized model score and explanation.

        Metrics:
        - Percentage returns: close-to-close movement.
        - Recent momentum: latest close compared with around five candles ago.
        - Mean return: average recent return over up to 10 periods.
        - Volatility: standard deviation of returns.
        - Sharpe-like ratio: mean return divided by volatility.
        - Monte Carlo probability up: simulated chance price ends above current.

        Score range:
        - +1 means strongly bullish statistical evidence.
        - -1 means strongly bearish statistical evidence.
        - 0 means weak or balanced evidence.
        """
        closes = [c.close for c in candles]
        returns = pct_returns(closes)
        if len(returns) < 3:
            return 0.0, "Not enough history for statistical confirmation."

        lookback = closes[max(0, len(closes) - 6)]
        momentum = (closes[-1] - lookback) / lookback
        mean_return = statistics.mean(returns[-min(10, len(returns)):])
        volatility = statistics.pstdev(returns) if len(returns) > 1 else 0.0
        sharpe_like = mean_return / volatility if volatility else 0.0
        probability_up = probability_up_after_steps(mean_return, volatility)
        score = clamp((momentum * 8) + (sharpe_like * 0.2) + ((probability_up - 0.5) * 1.4), -1.0, 1.0)
        return score, f"Statistical up probability {probability_up:.1%}; recent momentum {momentum:.2%}; volatility {volatility:.2%}."


def probability_up_after_steps(mean_return: float, volatility: float, steps: int = 5) -> float:
    """Deterministic normal approximation of a positive multi-period return.

    A prior random Monte Carlo estimate changed the same signal between runs,
    which is unsuitable for an execution decision. This remains a lightweight
    statistical feature, not a calibrated forecast.
    """
    if volatility == 0:
        return 0.5
    mean = steps * mean_return
    deviation = math.sqrt(steps) * volatility
    z_score = mean / deviation
    return 0.5 * (1.0 + math.erf(z_score / math.sqrt(2.0)))
