from __future__ import annotations

import unittest
from datetime import datetime

from ai_trader.analysis.indicators import TechnicalAnalyzer
from ai_trader.analysis.models import MathematicalModel, probability_up_after_steps
from ai_trader.data.market import _validate_candles
from ai_trader.models import Candle
from ai_trader.risk import INDIA, is_regular_market_entry_window


def candle(index: int, close: float, volume: int = 100) -> Candle:
    return Candle(datetime(2026, 1, 1, 9, 15 + index), close - 1, close + 1, close - 2, close, volume)


class StatisticalModelTests(unittest.TestCase):
    def test_probability_is_deterministic(self) -> None:
        values = [100, 101, 102, 101, 103, 104, 105]
        candles = [candle(index, value) for index, value in enumerate(values)]
        model = MathematicalModel()
        first = model.score(candles)
        second = model.score(candles)
        self.assertEqual(first, second)
        self.assertGreater(probability_up_after_steps(0.01, 0.02), 0.5)
        self.assertLess(probability_up_after_steps(-0.01, 0.02), 0.5)


class DataSafetyTests(unittest.TestCase):
    def test_zero_volume_does_not_crash_indicators(self) -> None:
        candles = [candle(index, 100 + index, volume=0) for index in range(8)]
        summary = TechnicalAnalyzer().summarize(candles)
        self.assertEqual(summary["volume_ratio"], 1.0)

    def test_invalid_ohlc_is_rejected(self) -> None:
        bad = Candle(datetime(2026, 1, 1, 9, 15), 100, 99, 98, 100, 1)
        with self.assertRaises(ValueError):
            _validate_candles([bad], "NSE:TEST")

    def test_market_window_uses_ist(self) -> None:
        self.assertTrue(is_regular_market_entry_window(datetime(2026, 1, 5, 9, 15, tzinfo=INDIA)))
        self.assertFalse(is_regular_market_entry_window(datetime(2026, 1, 5, 15, 21, tzinfo=INDIA)))
        self.assertFalse(is_regular_market_entry_window(datetime(2026, 1, 4, 10, 0, tzinfo=INDIA)))


if __name__ == "__main__":
    unittest.main()
