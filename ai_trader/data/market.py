from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Protocol, Tuple

from ai_trader.models import Candle, MarketSnapshot, OrderBook


class MarketDataProvider(Protocol):
    def get_quote(self, symbol: str, exchange: str = "NSE") -> Tuple[float, OrderBook]:
        ...

    def get_market_snapshot(self, symbol: str, exchange: str = "NSE") -> MarketSnapshot:
        ...

    def get_historical_candles(self, symbol: str, days: int, interval: str = "day", exchange: str = "NSE") -> List[Candle]:
        ...


class ZerodhaDataProvider:
    def __init__(self, api_key: Optional[str], access_token: Optional[str]) -> None:
        self.kite = None
        if not api_key or not access_token:
            raise RuntimeError("Kite API credentials are missing. Set KITE_API_KEY and KITE_ACCESS_TOKEN.")

        if api_key and access_token:
            try:
                from kiteconnect import KiteConnect  # type: ignore

                kite = KiteConnect(api_key=api_key)
                kite.set_access_token(access_token)
                self.kite = kite
            except ImportError:
                raise RuntimeError("kiteconnect is not installed. Run: pip install kiteconnect")
        self._nfo_instruments: Optional[List[Dict[str, Any]]] = None

    @property
    def is_live(self) -> bool:
        return self.kite is not None

    def get_quote(self, symbol: str, exchange: str = "NSE") -> Tuple[float, OrderBook]:
        if not self.kite:
            raise RuntimeError("Zerodha Kite is not configured.")

        instrument = self.kite_symbol(symbol, exchange)
        quote = self.kite.quote([instrument])[instrument]
        depth = quote.get("depth", {})
        buy = (depth.get("buy") or [{}])[0]
        sell = (depth.get("sell") or [{}])[0]
        last_price = float(quote["last_price"])
        if last_price <= 0:
            raise ValueError(f"Kite returned an invalid last price for {instrument}.")

        return last_price, OrderBook(
            bid_price=float(buy.get("price") or last_price),
            bid_qty=int(buy.get("quantity") or 0),
            ask_price=float(sell.get("price") or last_price),
            ask_qty=int(sell.get("quantity") or 0),
            traded_qty=int(quote.get("volume") or 0),
        )

    def get_market_snapshot(self, symbol: str, exchange: str = "NSE") -> MarketSnapshot:
        if not self.kite:
            raise RuntimeError("Zerodha Kite is not configured.")

        instrument = self.kite_symbol(symbol, exchange)
        quote = self.kite.quote([instrument])[instrument]
        ohlc = quote.get("ohlc") or {}
        last_price = float(quote["last_price"])
        return MarketSnapshot(
            open_price=_optional_float(ohlc.get("open")),
            previous_close=_optional_float(ohlc.get("close")),
            live_volume=_optional_int(quote.get("volume")),
            lower_circuit=_optional_float(quote.get("lower_circuit_limit")),
            upper_circuit=_optional_float(quote.get("upper_circuit_limit")),
            last_price=last_price,
        )

    def get_historical_candles(self, symbol: str, days: int, interval: str = "day", exchange: str = "NSE") -> List[Candle]:
        if not self.kite:
            raise RuntimeError("Zerodha Kite is not configured.")
        if days < 1:
            raise ValueError("days must be at least 1.")

        instrument = self.kite_symbol(symbol, exchange)
        quote = self.kite.quote([instrument])[instrument]
        from_date, to_date = self._historical_range(days, interval)
        raw = self.kite.historical_data(
            int(quote["instrument_token"]),
            from_date,
            to_date,
            interval,
        )
        candles = [
            Candle(
                timestamp=item["date"].replace(tzinfo=None),
                open=float(item["open"]),
                high=float(item["high"]),
                low=float(item["low"]),
                close=float(item["close"]),
                volume=int(item["volume"]),
            )
            for item in raw
        ]
        candles.sort(key=lambda candle: candle.timestamp)
        _validate_candles(candles, instrument)
        if len(candles) < 5:
            raise ValueError(f"Kite returned only {len(candles)} candles for {instrument}; at least 5 are required.")
        return candles

    def resolve_nfo_option(
        self,
        underlying: str,
        strike: float,
        option_type: str,
        expiry: str = "nearest",
    ) -> str:
        if not self.kite:
            raise RuntimeError("Zerodha Kite is not configured.")

        name = underlying.upper().strip()
        right = option_type.upper().strip()
        if right not in {"CE", "PE"}:
            raise ValueError("option_type must be CE or PE.")

        instruments = self._load_nfo_instruments()
        matches = [
            item
            for item in instruments
            if str(item.get("name", "")).upper() == name
            and str(item.get("instrument_type", "")).upper() == right
            and float(item.get("strike") or 0) == float(strike)
        ]
        if not matches:
            raise ValueError(f"No NFO option found for {name} {strike:g} {right}.")

        selected = self._select_expiry(matches, expiry)
        return str(selected["tradingsymbol"]).upper()

    def _load_nfo_instruments(self) -> List[Dict[str, Any]]:
        if self._nfo_instruments is None:
            self._nfo_instruments = list(self.kite.instruments("NFO"))
        return self._nfo_instruments

    @staticmethod
    def _select_expiry(matches: List[Dict[str, Any]], expiry: str) -> Dict[str, Any]:
        today = date.today()
        requested = expiry.strip().lower()

        if requested not in {"", "nearest", "auto"}:
            target = datetime.strptime(expiry, "%Y-%m-%d").date()
            for item in matches:
                if ZerodhaDataProvider._expiry_date(item.get("expiry")) == target:
                    return item
            raise ValueError(f"No matching contract found for expiry {expiry}.")

        future_matches = [item for item in matches if ZerodhaDataProvider._expiry_date(item.get("expiry")) >= today]
        if not future_matches:
            raise ValueError("No non-expired matching NFO contract found.")
        return sorted(future_matches, key=lambda item: ZerodhaDataProvider._expiry_date(item.get("expiry")))[0]

    @staticmethod
    def _expiry_date(value: Any) -> date:
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        if isinstance(value, str):
            return datetime.strptime(value[:10], "%Y-%m-%d").date()
        return date.min

    @staticmethod
    def _historical_range(days: int, interval: str) -> Tuple[date | datetime, date | datetime]:
        if interval == "day":
            return date.today() - timedelta(days=days), date.today()
        now = datetime.now()
        return now - timedelta(days=days), now

    @staticmethod
    def kite_symbol(symbol: str, exchange: str = "NSE") -> str:
        normalized = symbol.upper()
        return normalized if ":" in normalized else f"{exchange.upper()}:{normalized}"


def _optional_float(value: Any) -> Optional[float]:
    if value in {None, ""}:
        return None
    return float(value)


def _optional_int(value: Any) -> Optional[int]:
    if value in {None, ""}:
        return None
    return int(value)


def _validate_candles(candles: List[Candle], instrument: str) -> None:
    """Reject malformed or non-chronological market data before it reaches a signal."""
    previous = None
    for candle in candles:
        if candle.open <= 0 or candle.high <= 0 or candle.low <= 0 or candle.close <= 0:
            raise ValueError(f"Kite returned a non-positive OHLC value for {instrument}.")
        if candle.low > min(candle.open, candle.close) or candle.high < max(candle.open, candle.close):
            raise ValueError(f"Kite returned an invalid OHLC range for {instrument}.")
        if candle.volume < 0:
            raise ValueError(f"Kite returned a negative volume for {instrument}.")
        if previous and candle.timestamp <= previous:
            raise ValueError(f"Kite returned duplicate or non-chronological candles for {instrument}.")
        previous = candle.timestamp
