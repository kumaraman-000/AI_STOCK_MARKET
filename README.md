# AI Stock Auto Trader

This project analyzes a user-entered stock symbol using configured live data
sources. It does not ship with simulated prices, sample signals, or test orders.

For the full system logic and data-source explanation, read:

```text
SYSTEM_LOGIC.md
```

Market analysis requires Zerodha Kite and NewsAPI credentials. Optional OpenAI
features are disabled by default. The dashboard and configuration check can run
without any API credentials; they make no external calls.

## Project Structure

```text
Testing_AI/
  testing.py                  # Backward-compatible launcher
  requirements.txt
  README.md
  ai_trader/
    cli.py                    # Command line interface
    app.py                    # Main assistant workflow
    config.py                 # Environment settings
    models.py                 # Shared dataclasses
    data/
      market.py               # Zerodha market data
      news.py                 # NewsAPI sentiment
    analysis/
      indicators.py           # SMA, EMA, RSI, MACD, Bollinger, ATR
      models.py               # Monte Carlo/statistical model
    strategy/
      decision.py             # Multi-factor signal engine
      rules.py                # Auto-trade risk filters
    execution/
      broker.py               # Zerodha broker
```

## Install

```powershell
cd Testing_AI
py -3 --version
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Use Python 3.10 or newer. If `py -3 --version` fails, install Python from
[python.org](https://www.python.org/downloads/) and select **Add Python to PATH**.
After activating the virtual environment, use `python` for all commands below.

## Run Without APIs

Copy the empty configuration template (or leave `.env` absent), then inspect
the local configuration. This makes no network request and cannot place orders:

```powershell
Copy-Item .env.example .env
python testing.py --check
```

You can also start the local dashboard to inspect configuration and saved local
history. Running an analysis remains unavailable until the required live-data
credentials are supplied.

```powershell
python -m ai_trader.dashboard --port 8080
```

Open `http://127.0.0.1:8080`.

## Configure APIs And Run Analysis

Copy `.env.example` to `.env`, then replace the empty values for
`KITE_API_KEY`, `KITE_ACCESS_TOKEN`, and `NEWS_API_KEY` with your own values.
To use either OpenAI feature, also add `OPENAI_API_KEY` and set its matching
`ENABLE_OPENAI_*` value to `true`. Do not commit `.env`.

```powershell
python testing.py --symbol YOUR_SYMBOL --once
```

If you do not pass `--symbol`, the app asks:

```text
Enter stock symbol:
```

Continuous mode:

```powershell
python testing.py --symbol YOUR_SYMBOL --interval 60
```

The dashboard lets you enter a stock symbol, run one analysis/trade cycle, and
track signal history, risk, confidence, order mode, and order status. History is
saved to `logs/trades.jsonl`.

Dashboard trading modes:

```text
Equity Intraday  -> NSE + MIS
Equity Delivery  -> NSE + CNC
F&O Intraday     -> NFO + MIS
F&O Carry        -> NFO + NRML
```

For F&O, enter the exact Zerodha tradingsymbol for the future or option contract.
Examples are contract-dependent, such as an index option or stock future symbol
shown in your Kite instruments list.

The dashboard also has an F&O builder. Provide your own contract inputs:

```text
Mode: F&O Intraday
Underlying: your underlying
Strike: your strike
Option: CE or PE
Expiry: nearest or YYYY-MM-DD
Candle: 1 minute, 5 minute, 15 minute, etc.
```

The system resolves the matching Zerodha NFO tradingsymbol from the live
instrument list, fetches live candles for the selected interval, then generates
BUY / SELL / HOLD.

Keep all API values empty when those services are not required. The safe
non-API defaults are:

```powershell
$env:ENABLE_OPENAI_WEB_RESEARCH="false"
$env:ENABLE_OPENAI_DECISION="false"
$env:AUTO_TRADE_LIVE="false"
$env:LIVE_TRADING_CONFIRMATION=""
$env:ALLOW_NFO_LIVE_TRADING="false"
$env:MAX_ORDER_NOTIONAL="10000"
$env:ENFORCE_MARKET_HOURS="true"
$env:MAX_TRADE_QTY="1"
$env:MIN_TRADE_CONFIDENCE="65"
$env:ALLOW_HIGH_RISK_TRADES="false"
```

The application reads `.env` first and then uses those values for its process.
Keep `AUTO_TRADE_LIVE=false` until live ordering has been separately reviewed.

Optional macro input:

```powershell
$env:MACRO_SCORE="0"
```

For a live equity order, both `AUTO_TRADE_LIVE=true` and
`LIVE_TRADING_CONFIRMATION=ENABLE_LIVE_TRADING` are required. NFO automation is
separately disabled by default. A submitted order is not treated as filled until
Kite confirms it; this application does not yet place protective stop-loss
orders, so live positions must be monitored and protected manually.

## Live-trading readiness

The signal is an explainable research heuristic, not a proven profitable
strategy. Its displayed confidence is a conviction score and is not a calibrated
probability of profit. Before enabling live orders, paper-trade the exact symbol,
interval, and settings for a meaningful out-of-sample period, then backtest with
brokerage, taxes, slippage, rejected orders, and realistic fills. Do not enable
automatic entries until protective stop-loss order management and daily loss
limits have been added and verified.

OpenAI web research runs after NewsAPI sentiment. It searches the live web for
recent company/index catalysts and risks, then adds a web-research reason and
blends its score into the sentiment factor.

OpenAI decision overlay runs after the traditional `TechnicalAnalyzer` and
`MathematicalModel`. It reviews the live candle sequence, indicators,
mathematical model output, NewsAPI headlines, and OpenAI web research, then
contributes up to 30% of the final score depending on its confidence.

## Fundamentals Input

Kite quote data supplies open price, previous close, live volume, and circuit
limits where Zerodha returns them.

Fundamentals are not faked. To include them, create:

```text
Testing_AI/data/fundamentals.json
```

Use [fundamentals.example.json](data/fundamentals.example.json) as the shape:

```json
{
  "YOUR_SYMBOL": {
    "market_cap": 0,
    "roe": 0,
    "pe_ratio": 0,
    "eps_ttm": 0,
    "pb_ratio": 0,
    "dividend_yield": 0,
    "industry_pe": 0,
    "book_value": 0,
    "debt_to_equity": 0,
    "face_value": 0,
    "source": "your real data source"
  }
}
```

Then run:

```powershell
python testing.py --symbol YOUR_SYMBOL --once
```

CLI examples:

```powershell
python testing.py --symbol YOUR_SYMBOL --exchange NSE --product MIS --once
python testing.py --symbol "YOUR_NFO_TRADINGSYMBOL" --exchange NFO --product MIS --candle-interval 5minute --once
```

## Safety Notes

- There is no simulated market-data or news fallback.
- If `AUTO_TRADE_LIVE=false`, orders are blocked after analysis.
- Live mode places market orders through Zerodha Kite when `AUTO_TRADE_LIVE=true`.
- The strategy skips HOLD signals, low-confidence signals, and high-risk signals
  unless explicitly allowed.
- This is not financial advice and cannot guarantee profit.

## Before Pushing To Git

This repository's Git root may be the folder above `Testing_AI`. Stage only
this project and inspect the result before committing:

```powershell
cd ..
git status --short
git add Testing_AI
git status --short
git diff --cached --check
```

Do not stage `.env`, `.venv`, `logs`, or `data/fundamentals.json`; they are
excluded by `.gitignore`. If `git status` shows unrelated folders, leave them
unstaged.
