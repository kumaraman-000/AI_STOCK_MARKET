# AI Trader System Logic

This document explains the current system, which does not include simulated or fake-data behavior.

## High-Level Flow

```text
User enters stock symbol
        |
        v
TradingAssistant
        |
        +--> ZerodhaDataProvider
        |       |
        |       +--> Real Zerodha Kite quote
        |       +--> Open, previous close, live volume, circuit limits
        |       +--> Real Zerodha Kite historical candles
        |
        +--> FundamentalsProvider
        |       |
        |       +--> Real user/external fundamentals JSON, no fake fallback
        |
        +--> NewsSentimentProvider
        |       |
        |       +--> Real NewsAPI articles
        |
        +--> OpenAIWebResearchProvider
        |       |
        |       +--> OpenAI Responses API web_search
        |
        +--> TechnicalAnalyzer
        |
        +--> MathematicalModel
        |
        +--> OpenAI decision overlay
        |
        +--> DecisionEngine
        |
        +--> AutoTradePolicy
        |
        +--> ZerodhaBroker
        |
        v
Dashboard / CLI output / logs
```

## Data Source Behavior

### Market Data

Market data comes only from Zerodha Kite.

File:

```text
ai_trader/data/market.py
```

The system requires:

```text
KITE_API_KEY
KITE_ACCESS_TOKEN
kiteconnect package
```

If these are missing, the system raises an error. It does not generate fallback prices or candles.

Kite quote data is used for:

```text
open price
previous close price
live volume
lower circuit
upper circuit
last traded price
bid/ask order book
```

## Fundamentals

File:

```text
ai_trader/data/fundamentals.py
```

Fundamentals are loaded from:

```text
Testing_AI/data/fundamentals.json
```

Supported metrics:

```text
market cap
ROE
P/E ratio
EPS TTM
P/B ratio
dividend yield
industry P/E
book value
debt to equity
face value
```

The system does not invent missing fundamentals. If the JSON file or a metric is
missing, the field is passed as unavailable to the decision engine and OpenAI
decision overlay.

### News Data

News comes only from NewsAPI.

File:

```text
ai_trader/data/news.py
```

The system requires:

```text
NEWS_API_KEY
```

If the key is missing, the system raises an error. It does not generate fallback headlines.

## Configuration

Settings are loaded from:

```text
ai_trader/config.py
```

The loader reads environment variables and also loads:

```text
Testing_AI/.env
```

Important variables:

```text
KITE_API_KEY
KITE_ACCESS_TOKEN
NEWS_API_KEY
OPENAI_API_KEY
OPENAI_WEB_MODEL
OPENAI_DECISION_MODEL
ENABLE_OPENAI_WEB_RESEARCH
ENABLE_OPENAI_DECISION
AUTO_TRADE_LIVE
MAX_TRADE_QTY
MIN_TRADE_CONFIDENCE
ALLOW_HIGH_RISK_TRADES
KITE_EXCHANGE
KITE_PRODUCT
MACRO_SCORE
```

## Technical Analysis

File:

```text
ai_trader/analysis/indicators.py
```

The system calculates:

- SMA 5
- SMA 20
- EMA 12
- EMA 26
- MACD
- RSI
- Bollinger Bands
- ATR
- Realized volatility
- Volume ratio

The technical score ranges from `-1.0` to `+1.0`.

## OpenAI Web Research

File:

```text
ai_trader/data/openai_research.py
```

After NewsAPI sentiment, the system can call OpenAI's Responses API with the
`web_search` tool. It searches the live web for:

- recent market-moving company or index news
- earnings and guidance
- regulation and legal risk
- management changes
- credit rating changes
- large deals or order wins
- sector and macro news
- unusual negative events

The provider returns:

```text
sentiment_score  -1.0 to +1.0
risk_score        0.0 to 1.0
summary
catalysts
risks
citations
```

If OpenAI research succeeds, the system blends NewsAPI sentiment and OpenAI web
research into the single sentiment factor used by the decision engine:

```text
combined sentiment = NewsAPI 45% + OpenAI research 55% - web risk penalty
```

If OpenAI research is disabled or fails, the system continues with NewsAPI
sentiment only and explains that in the signal reasons.

## Mathematical Model

File:

```text
ai_trader/analysis/models.py
```

The model uses:

- recent returns
- momentum
- volatility
- Sharpe-like return-to-volatility ratio
- Monte Carlo simulation

It returns a score and a human-readable model insight.

## Decision Engine

File:

```text
ai_trader/strategy/decision.py
```

The traditional decision engine combines:

```text
Technical score   40%
News sentiment    30%
Historical score  20%
Macro score       10%
```

Then it applies the mathematical model overlay:

```python
combined = (weighted_score * 0.75) + (model_score * 0.25)
```

After that, the OpenAI decision overlay can review:

- live candle sequence
- open price, previous close, live volume, lower circuit, upper circuit
- fundamentals
- calculated indicators
- `TechnicalAnalyzer` score
- `MathematicalModel` score and insight
- NewsAPI headlines
- OpenAI web research summary, catalysts, and risks
- traditional score

When OpenAI decision overlay is enabled and succeeds, final score becomes:

```text
traditional score 70% + OpenAI decision score up to 30%
```

The OpenAI contribution is scaled by OpenAI's own confidence. If OpenAI is not
configured or fails, the system keeps the traditional score.

Direction:

```text
score >  0.18  -> UP
score < -0.18  -> DOWN
otherwise      -> SIDEWAYS
```

Action:

```text
score >  0.25  -> BUY
score < -0.25  -> SELL
otherwise      -> HOLD
```

## Risk And Trade Policy

Files:

```text
ai_trader/strategy/decision.py
ai_trader/strategy/rules.py
```

Risk is based on:

- volatility
- bid/ask spread
- signal conviction

Before an order is sent:

1. Signal must not be `HOLD`.
2. Confidence must be at least `MIN_TRADE_CONFIDENCE`.
3. High-risk trades are blocked unless `ALLOW_HIGH_RISK_TRADES=true`.
4. Repeated BUY is blocked when the system already has an open tracked position.
5. SELL is blocked when the system has no tracked long position, to avoid opening a short position by accident.

If checks fail, the decision becomes:

```text
SKIP
```

Tracked positions are stored in:

```text
Testing_AI/logs/positions.json
```

The position tracker is intentionally long-only. For F&O options, BUY opens a
tracked long position and SELL exits it.

## Execution

File:

```text
ai_trader/execution/broker.py
```

The only broker is `ZerodhaBroker`.

It places real Zerodha market orders only when:

```text
AUTO_TRADE_LIVE=true
KITE_API_KEY is present
KITE_ACCESS_TOKEN is present
```

If `AUTO_TRADE_LIVE=false`, the broker returns a blocked result and does not place an order.

If Zerodha rejects an order, the system returns a structured `FAILED` order
result instead of crashing the dashboard request.

## Equity, F&O, And Intraday Support

The system supports different Zerodha exchange/product combinations.

Dashboard modes:

```text
Equity Intraday  -> exchange NSE, product MIS
Equity Delivery  -> exchange NSE, product CNC
F&O Intraday     -> exchange NFO, product MIS
F&O Carry        -> exchange NFO, product NRML
```

The selected exchange is used for:

```text
quote lookup
historical candle lookup
order placement
```

The selected product is used for:

```text
order placement
```

For F&O, the user must enter the exact Zerodha tradingsymbol. The system does
not guess a contract from only `NIFTY23000`; an option also needs CE/PE and
expiry.

The dashboard includes an F&O contract builder:

```text
Underlying: NIFTY
Strike: 23000
Option type: CE or PE
Expiry: nearest or YYYY-MM-DD
```

The builder reads the live Zerodha NFO instrument list, finds the matching
contract, and uses its `tradingsymbol` for quote, candle, and order calls.

## Live Candle Analysis

The dashboard supports candle interval selection:

```text
minute
3minute
5minute
10minute
15minute
30minute
60minute
day
```

The selected interval is sent to:

```python
kite.historical_data(..., interval)
```

So if `5minute` is selected, BUY / SELL / HOLD is based on recent 5-minute Kite
candles plus the latest quote and order book.

For intraday intervals, the system uses a datetime range ending at the current
time, so it requests current intraday candles instead of date-only daily ranges.

## Dashboard

File:

```text
ai_trader/dashboard.py
```

Endpoints:

```text
GET  /              -> dashboard UI
GET  /api/status    -> config status
GET  /api/history   -> recent signal/order history
POST /api/run       -> run one analysis/trade cycle
```

When you click `Run Cycle`:

1. Browser sends symbol to `/api/run`.
2. Server creates `TradingAssistant`.
3. Assistant fetches real Kite market data.
4. Assistant fetches real NewsAPI articles.
5. Decision engine builds signal.
6. Auto-trade policy approves or skips.
7. Zerodha broker places or blocks the order.
8. Result is saved to history.
9. Dashboard updates.

History is saved in:

```text
Testing_AI/logs/trades.jsonl
```

## Final Answer To The Data Question

If Kite API is not present, the system no longer gets market data from anywhere.

It raises an error:

```text
Kite API credentials are missing. Set KITE_API_KEY and KITE_ACCESS_TOKEN.
```

There is no synthetic market data, no simulated news, and no fake filled broker order.
