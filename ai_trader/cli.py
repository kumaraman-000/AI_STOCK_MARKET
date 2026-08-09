from __future__ import annotations

import argparse
import json

from ai_trader.app import TradingAssistant
from ai_trader.config import load_settings


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="AI stock market auto-trading assistant")
    parser.add_argument("--symbol", help="Stock symbol, for example RELIANCE, TCS, INFY")
    parser.add_argument("--days", type=int, default=60, help="Historical candle lookback")
    parser.add_argument("--interval", type=int, default=60, help="Polling interval in seconds")
    parser.add_argument("--exchange", default=None, help="Zerodha exchange, for example NSE or NFO")
    parser.add_argument("--product", default=None, help="Zerodha product, for example MIS, CNC, or NRML")
    parser.add_argument("--candle-interval", default="5minute", help="Kite candle interval, for example minute, 5minute, 15minute, day")
    parser.add_argument("--once", action="store_true", help="Run one analysis/trade cycle and exit")
    parser.add_argument("--check", action="store_true", help="Show configuration readiness without calling any API")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.check:
        settings = load_settings()
        print(json.dumps({
            "kite_market_data_ready": bool(settings.kite_api_key and settings.kite_access_token),
            "news_ready": bool(settings.news_api_key),
            "openai_ready": bool(settings.openai_api_key),
            "openai_research_enabled": settings.enable_openai_research,
            "openai_decision_enabled": settings.enable_openai_decision,
            "live_trading_enabled": settings.live_trading,
            "message": "No API calls were made.",
        }, indent=2))
        return

    symbol = args.symbol or input("Enter stock symbol: ").strip().upper()
    if not symbol:
        raise SystemExit("Stock symbol is required.")

    assistant = TradingAssistant(
        symbol=symbol,
        history_days=max(args.days, 7),
        poll_seconds=max(args.interval, 5),
        exchange=args.exchange,
        product=args.product,
        candle_interval=args.candle_interval,
    )

    if args.once:
        assistant.trade_once()
    else:
        assistant.run_forever()


if __name__ == "__main__":
    main()
