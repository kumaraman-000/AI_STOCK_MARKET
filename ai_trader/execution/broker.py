from __future__ import annotations

from typing import Optional, Protocol

from ai_trader.config import Settings
from ai_trader.models import OrderResult, TradeDecision
from ai_trader.risk import is_regular_market_entry_window
from ai_trader.storage import PositionStore


class Broker(Protocol):
    def execute(self, decision: TradeDecision) -> OrderResult:
        ...


class ZerodhaBroker:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.kite = None
        if not settings.kite_api_key or not settings.kite_access_token:
            raise RuntimeError("Kite API credentials are missing. Set KITE_API_KEY and KITE_ACCESS_TOKEN.")
        try:
            from kiteconnect import KiteConnect  # type: ignore

            kite = KiteConnect(api_key=settings.kite_api_key)
            kite.set_access_token(settings.kite_access_token)
            self.kite = kite
        except ImportError:
            raise RuntimeError("Install kiteconnect before using live trading: pip install kiteconnect")
        self.positions = PositionStore()

    def execute(self, decision: TradeDecision) -> OrderResult:
        if decision.action == "SKIP":
            return OrderResult(decision.symbol, decision.exchange, decision.product, "SKIP", 0, "live", "SKIPPED", None, decision.reason)
        if not self.settings.live_trading:
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "BLOCKED", None, "AUTO_TRADE_LIVE is not enabled.")
        if self.settings.live_trading_confirmation != "ENABLE_LIVE_TRADING":
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "BLOCKED", None, "Live trading requires LIVE_TRADING_CONFIRMATION=ENABLE_LIVE_TRADING.")
        if self.settings.enforce_market_hours and not is_regular_market_entry_window():
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "BLOCKED", None, "New automated orders are allowed only on weekdays from 09:15 to 15:20 IST.")
        if decision.exchange == "NFO" and not self.settings.allow_nfo_live_trading:
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "BLOCKED", None, "NFO live trading is disabled until lot sizing, margin, and contract-specific risk are validated.")
        order_value = decision.quantity * decision.signal.current_price
        if order_value > self.settings.max_order_notional:
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "BLOCKED", None, f"Order value {order_value:.2f} exceeds MAX_ORDER_NOTIONAL {self.settings.max_order_notional:.2f}.")
        if not self.kite:
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "FAILED", None, "Kite client is unavailable.")

        broker_quantity = self._broker_position_quantity(decision)
        if decision.action == "BUY" and broker_quantity > 0:
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "BLOCKED", None, "Broker reports an existing long position; repeated BUY is blocked.")
        if decision.action == "SELL" and broker_quantity <= 0:
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "BLOCKED", None, "Broker reports no long position; short selling is blocked.")

        transaction_type = self.kite.TRANSACTION_TYPE_BUY if decision.action == "BUY" else self.kite.TRANSACTION_TYPE_SELL
        try:
            order_id: Optional[str] = self.kite.place_order(
                variety=self.kite.VARIETY_REGULAR,
                exchange=decision.exchange,
                tradingsymbol=decision.symbol.split(":")[-1],
                transaction_type=transaction_type,
                quantity=decision.quantity,
                product=decision.product,
                order_type=self.kite.ORDER_TYPE_MARKET,
                market_protection=-1,
                tag="ai_trader_v1",
            )
        except Exception as exc:
            return OrderResult(
                decision.symbol,
                decision.exchange,
                decision.product,
                decision.action,
                decision.quantity,
                "live",
                "FAILED",
                None,
                f"Zerodha order failed: {exc}",
            )

        status, filled_quantity = self._order_status(str(order_id))
        if status == "COMPLETE" and filled_quantity > 0:
            self.positions.apply_fill(decision.symbol, decision.exchange, decision.product, decision.action, filled_quantity)
            return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, filled_quantity, "live", "COMPLETE", str(order_id), "Order confirmed complete by Zerodha. Protective exit orders are not implemented; monitor the position manually.")
        return OrderResult(decision.symbol, decision.exchange, decision.product, decision.action, decision.quantity, "live", "SUBMITTED", str(order_id), f"Order submitted to Zerodha with status {status}; it is not recorded as filled. Verify order status and manage the protective stop manually.")

    def _broker_position_quantity(self, decision: TradeDecision) -> int:
        try:
            positions = self.kite.positions().get("net", [])
            symbol = decision.symbol.split(":")[-1].upper()
            for position in positions:
                if str(position.get("exchange", "")).upper() == decision.exchange and str(position.get("tradingsymbol", "")).upper() == symbol and str(position.get("product", "")).upper() == decision.product:
                    return int(position.get("quantity") or 0)
        except Exception as exc:
            raise RuntimeError(f"Unable to verify broker position before live order: {exc}") from exc
        return 0

    def _order_status(self, order_id: str) -> tuple[str, int]:
        try:
            history = self.kite.order_history(order_id)
            latest = history[-1] if history else {}
            return str(latest.get("status") or "UNKNOWN").upper(), int(latest.get("filled_quantity") or 0)
        except Exception:
            return "UNKNOWN", 0
