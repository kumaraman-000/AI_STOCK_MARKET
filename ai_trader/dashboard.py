from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict
from urllib.parse import parse_qs, urlparse

from ai_trader.app import TradingAssistant
from ai_trader.config import load_settings, update_local_settings
from ai_trader.data.market import ZerodhaDataProvider
from ai_trader.storage import HistoryStore


class DashboardState:
    def __init__(self) -> None:
        self.store = HistoryStore()


STATE = DashboardState()


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/":
            self._send_html(DASHBOARD_HTML)
            return
        if parsed.path == "/api/status":
            settings = load_settings()
            kite_ready = bool(settings.kite_api_key and settings.kite_access_token)
            self._send_json(
                {
                    "liveTrading": settings.live_trading,
                    "liveOrdersReady": bool(settings.live_trading and kite_ready),
                    "newsApiConfigured": bool(settings.news_api_key),
                    "openaiResearchEnabled": settings.enable_openai_research,
                    "openaiDecisionEnabled": settings.enable_openai_decision,
                    "openaiConfigured": bool(settings.openai_api_key),
                    "openaiModel": settings.openai_model,
                    "openaiDecisionModel": settings.openai_decision_model,
                    "kiteConfigured": kite_ready,
                    "maxQuantity": settings.max_quantity,
                    "minConfidence": settings.min_confidence,
                    "allowHighRisk": settings.allow_high_risk,
                }
            )
            return
        if parsed.path == "/api/history":
            query = parse_qs(parsed.query)
            limit = int((query.get("limit") or ["50"])[0])
            self._send_json({"records": STATE.store.latest(limit=max(1, min(limit, 200)))})
            return
        if parsed.path == "/api/config":
            settings = load_settings()
            self._send_json({"kiteConfigured": bool(settings.kite_api_key and settings.kite_access_token), "newsConfigured": bool(settings.news_api_key), "openaiConfigured": bool(settings.openai_api_key), "maxQuantity": settings.max_quantity, "minConfidence": settings.min_confidence, "maxOrderNotional": settings.max_order_notional, "liveTrading": settings.live_trading, "marketHours": settings.enforce_market_hours, "nfoLiveTrading": settings.allow_nfo_live_trading})
            return
        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path not in {"/api/run", "/api/config"}:
            self.send_error(HTTPStatus.NOT_FOUND, "Not found")
            return

        body = self.rfile.read(int(self.headers.get("Content-Length", "0") or 0))
        try:
            payload = json.loads(body.decode("utf-8") or "{}")
            if parsed.path == "/api/config":
                settings_payload = payload.get("settings")
                if not isinstance(settings_payload, dict):
                    raise ValueError("settings object is required")
                update_local_settings({str(key): str(value) for key, value in settings_payload.items()})
                self._send_json({"ok": True, "message": "Local settings saved."})
                return
            symbol = str(payload.get("symbol") or "").strip().upper()
            mode = str(payload.get("mode") or "equity_intraday").strip().lower()
            exchange, product = trading_mode_to_order_settings(mode)
            days = parse_int(payload.get("days"), "days", minimum=1, maximum=120)
            candle_interval = str(payload.get("candleInterval") or "5minute").strip()
            interval = parse_int(payload.get("interval"), "interval", minimum=5, maximum=3600, default=60)
            if exchange == "NFO" and payload.get("contractMode") == "builder":
                symbol = resolve_dashboard_option_symbol(payload)
            if not symbol:
                raise ValueError("symbol is required")

            assistant = TradingAssistant(
                symbol=symbol,
                history_days=max(days, 7),
                poll_seconds=max(interval, 5),
                exchange=exchange,
                product=product,
                candle_interval=candle_interval,
            )
            signal = assistant.analyze()
            decision = assistant.policy.decide(signal, exchange, product)
            order = assistant.broker.execute(decision)
            record: Dict[str, Any] = {
                "symbol": symbol,
                "mode": mode,
                "exchange": exchange,
                "product": product,
                "candleInterval": candle_interval,
                "signal": asdict(signal),
                "decision": asdict(decision),
                "order": asdict(order),
            }
            STATE.store.append(record)
            self._send_json({"ok": True, **record})
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, status=HTTPStatus.BAD_REQUEST)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send_html(self, html: str) -> None:
        payload = html.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, payload: Dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        encoded = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


DASHBOARD_HTML = r"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI Trader Dashboard</title>
  <style>
    :root {
      color-scheme: light;
      --ink: #19212a;
      --muted: #687381;
      --line: #d9e0e8;
      --panel: #ffffff;
      --bg: #f3f6f8;
      --green: #0f8a5f;
      --red: #c94545;
      --amber: #a16a12;
      --blue: #2367b2;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: Arial, Helvetica, sans-serif;
      background: var(--bg);
      color: var(--ink);
    }
    header {
      padding: 18px 24px;
      border-bottom: 1px solid var(--line);
      background: #ffffff;
      display: flex;
      justify-content: space-between;
      gap: 16px;
      align-items: center;
    }
    h1 { margin: 0; font-size: 22px; font-weight: 700; letter-spacing: 0; }
    main { max-width: 1180px; margin: 0 auto; padding: 22px; }
    .toolbar {
      display: grid;
      grid-template-columns: minmax(170px, 1fr) minmax(170px, 220px) 130px 110px 120px 120px;
      gap: 10px;
      align-items: end;
      margin-bottom: 18px;
    }
    label { display: block; font-size: 12px; color: var(--muted); margin-bottom: 6px; }
    input, select {
      width: 100%;
      min-height: 38px;
      border: 1px solid var(--line);
      border-radius: 6px;
      padding: 8px 10px;
      font-size: 14px;
      background: white;
    }
    button {
      min-height: 38px;
      border: 0;
      border-radius: 6px;
      background: var(--blue);
      color: white;
      font-weight: 700;
      cursor: pointer;
    }
    button:disabled { opacity: .6; cursor: wait; }
    .status {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      justify-content: flex-end;
    }
    .pill {
      border: 1px solid var(--line);
      background: white;
      border-radius: 999px;
      padding: 5px 9px;
      font-size: 12px;
      color: var(--muted);
      white-space: nowrap;
    }
    .grid {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 12px;
      margin-bottom: 16px;
    }
    .metric, .section {
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 14px;
    }
    .metric span { display: block; color: var(--muted); font-size: 12px; }
    .metric strong { display: block; margin-top: 6px; font-size: 20px; }
    .section { margin-bottom: 16px; }
    .section h2 { margin: 0 0 10px; font-size: 16px; }
    table { width: 100%; border-collapse: collapse; background: white; }
    th, td {
      border-bottom: 1px solid var(--line);
      padding: 9px 8px;
      text-align: left;
      vertical-align: top;
      font-size: 13px;
    }
    th { color: var(--muted); font-weight: 700; }
    .BUY, .UP, .FILLED, .PLACED { color: var(--green); font-weight: 700; }
    .SELL, .DOWN, .FAILED, .BLOCKED { color: var(--red); font-weight: 700; }
    .HOLD, .SIDEWAYS, .SKIPPED { color: var(--amber); font-weight: 700; }
    .reasons { margin: 0; padding-left: 17px; }
    .error { color: var(--red); font-weight: 700; margin-bottom: 12px; }
    .fo-panel {
      display: none;
      grid-template-columns: 1fr 120px 110px 150px;
      gap: 10px;
      align-items: end;
      margin: -6px 0 18px;
    }
    .fo-panel.active { display: grid; }
    @media (max-width: 780px) {
      header { display: block; }
      .status { justify-content: flex-start; margin-top: 12px; }
      .toolbar, .grid { grid-template-columns: 1fr; }
      main { padding: 14px; }
      table { display: block; overflow-x: auto; }
    }
  </style>
</head>
<body>
  <header>
    <h1>AI Trader Dashboard</h1>
    <div class="status" id="status"></div>
  </header>
  <main>
    <form class="toolbar" id="runForm">
      <div>
        <label for="symbol">Stock Symbol</label>
        <input id="symbol" name="symbol" placeholder="e.g. your NSE symbol" autocomplete="off" required>
      </div>
      <div>
        <label for="mode">Mode</label>
        <select id="mode" name="mode">
          <option value="equity_intraday">Equity Intraday - NSE MIS</option>
          <option value="equity_delivery">Equity Delivery - NSE CNC</option>
          <option value="fo_intraday">F&O Intraday - NFO MIS</option>
          <option value="fo_carry">F&O Carry - NFO NRML</option>
        </select>
      </div>
      <div>
        <label for="candleInterval">Candle</label>
        <select id="candleInterval" name="candleInterval">
          <option value="minute">1 minute</option>
          <option value="3minute">3 minute</option>
          <option value="5minute" selected>5 minute</option>
          <option value="10minute">10 minute</option>
          <option value="15minute">15 minute</option>
          <option value="30minute">30 minute</option>
          <option value="60minute">60 minute</option>
          <option value="day">Day</option>
        </select>
      </div>
      <div>
        <label for="days">Days</label>
        <input id="days" name="days" type="number" min="7" value="60">
      </div>
      <div>
        <label for="autoSeconds">Auto Sec</label>
        <input id="autoSeconds" name="autoSeconds" type="number" min="10" value="60">
      </div>
      <button id="runBtn" type="submit">Run Cycle</button>
      <button id="autoBtn" type="button">Start Auto</button>
    </form>
    <section class="section">
      <h2>Settings</h2>
      <p>Saved only to this computer's local <code>.env</code>. Leave secret fields blank to keep their current values.</p>
      <form class="toolbar" id="settingsForm">
        <div><label>Kite API Key</label><input id="kiteKey" type="password" autocomplete="off"></div>
        <div><label>Kite Access Token</label><input id="kiteToken" type="password" autocomplete="off"></div>
        <div><label>NewsAPI Key</label><input id="newsKey" type="password" autocomplete="off"></div>
        <div><label>OpenAI API Key</label><input id="openaiKey" type="password" autocomplete="off"></div>
        <div><label>OpenAI Model</label><input id="openaiModel" placeholder="gpt-5-mini" autocomplete="off"></div>
        <div><label>AI Web Research</label><select id="openaiResearch"><option value="false">Off</option><option value="true">On</option></select></div>
        <div><label>AI Decision Overlay</label><select id="openaiDecision"><option value="false">Off</option><option value="true">On</option></select></div>
        <div><label>Max Quantity</label><input id="maxQty" type="number" min="1"></div>
        <div><label>Max Order Value (INR)</label><input id="maxNotional" type="number" min="1"></div>
        <button type="submit">Save Settings</button>
      </form>
      <div id="settingsMessage"></div>
    </section>
    <section class="fo-panel" id="foPanel">
      <div>
        <label for="underlying">F&O Underlying</label>
        <input id="underlying" placeholder="Underlying" autocomplete="off">
      </div>
      <div>
        <label for="strike">Strike</label>
        <input id="strike" type="number" placeholder="Strike">
      </div>
      <div>
        <label for="optionType">Option</label>
        <select id="optionType">
          <option value="CE">CE</option>
          <option value="PE">PE</option>
        </select>
      </div>
      <div>
        <label for="expiry">Expiry</label>
        <input id="expiry" placeholder="nearest or YYYY-MM-DD">
      </div>
    </section>
    <div class="error" id="error"></div>
    <section class="grid" id="metrics"></section>
    <section class="section">
      <h2>Latest Reasons</h2>
      <ul class="reasons" id="reasons"></ul>
    </section>
    <section class="section">
      <h2>History</h2>
      <table>
        <thead>
          <tr>
            <th>Time</th><th>Symbol</th><th>Price</th><th>Direction</th>
            <th>Mode</th><th>Candle</th><th>Signal</th><th>Confidence</th><th>Risk</th><th>Order</th><th>Message</th>
          </tr>
        </thead>
        <tbody id="history"></tbody>
      </table>
    </section>
  </main>
  <script>
    const form = document.getElementById('runForm');
    const runBtn = document.getElementById('runBtn');
    const errorEl = document.getElementById('error');
    const metricsEl = document.getElementById('metrics');
    const reasonsEl = document.getElementById('reasons');
    const historyEl = document.getElementById('history');
    const statusEl = document.getElementById('status');
    const autoBtn = document.getElementById('autoBtn');
    const settingsForm = document.getElementById('settingsForm');
    let autoTimer = null;
    let cycleRunning = false;

    function badge(text) {
      const node = document.createElement('span');
      node.className = 'pill';
      node.textContent = text;
      return node;
    }

    async function loadStatus() {
      const res = await fetch('/api/status');
      const data = await res.json();
      statusEl.replaceChildren(
        badge(data.liveOrdersReady ? 'Live orders: ready' : 'Live orders: off'),
        badge(data.liveTrading ? 'Live requested: yes' : 'Live requested: no'),
        badge(data.kiteConfigured ? 'Kite: configured' : 'Kite: missing'),
        badge(data.newsApiConfigured ? 'News: configured' : 'News: missing'),
        badge(data.openaiResearchEnabled && data.openaiConfigured ? 'OpenAI research: on' : 'OpenAI research: off'),
        badge(data.openaiDecisionEnabled && data.openaiConfigured ? 'OpenAI decision: on' : 'OpenAI decision: off'),
        badge('Qty: ' + data.maxQuantity),
        badge('Min confidence: ' + data.minConfidence + '%')
      );
    }

    async function loadConfig() {
      const res = await fetch('/api/config');
      const data = await res.json();
      document.getElementById('maxQty').value = data.maxQuantity;
      document.getElementById('maxNotional').value = data.maxOrderNotional;
      document.getElementById('openaiResearch').value = String(data.openaiResearchEnabled);
      document.getElementById('openaiDecision').value = String(data.openaiDecisionEnabled);
      document.getElementById('openaiModel').placeholder = data.openaiModel || 'gpt-5-mini';
    }

    function renderRecord(record) {
      const signal = record.signal;
      const order = record.order;
      metricsEl.innerHTML = `
        <div class="metric"><span>Current Price</span><strong>${signal.current_price}</strong></div>
        <div class="metric"><span>Direction</span><strong class="${signal.predicted_direction}">${signal.predicted_direction}</strong></div>
        <div class="metric"><span>Action</span><strong class="${signal.suggested_action}">${signal.suggested_action}</strong></div>
        <div class="metric"><span>Confidence</span><strong>${signal.confidence_score}%</strong></div>
        <div class="metric"><span>Exchange</span><strong>${record.exchange || order.exchange || ''}</strong></div>
        <div class="metric"><span>Product</span><strong>${record.product || order.product || ''}</strong></div>
        <div class="metric"><span>Candle</span><strong>${record.candleInterval || ''}</strong></div>
        <div class="metric"><span>Entry</span><strong>${signal.entry_price}</strong></div>
        <div class="metric"><span>Target</span><strong>${signal.exit_target}</strong></div>
        <div class="metric"><span>Stop Loss</span><strong>${signal.stop_loss}</strong></div>
        <div class="metric"><span>Order</span><strong class="${order.status}">${order.status}</strong></div>
      `;
      reasonsEl.replaceChildren(...signal.key_reasons.map(reason => {
        const li = document.createElement('li');
        li.textContent = reason;
        return li;
      }));
    }

    async function loadHistory() {
      const res = await fetch('/api/history?limit=50');
      const data = await res.json();
      historyEl.replaceChildren(...data.records.map(record => {
        const tr = document.createElement('tr');
        const signal = record.signal;
        const order = record.order;
        tr.innerHTML = `
          <td>${record.timestamp || ''}</td>
          <td>${record.symbol}</td>
          <td>${signal.current_price}</td>
          <td class="${signal.predicted_direction}">${signal.predicted_direction}</td>
          <td>${record.exchange || ''} ${record.product || ''}</td>
          <td>${record.candleInterval || ''}</td>
          <td class="${signal.suggested_action}">${signal.suggested_action}</td>
          <td>${signal.confidence_score}%</td>
          <td>${signal.risk_level}</td>
          <td class="${order.status}">${order.mode} ${order.status}</td>
          <td>${order.message}</td>
        `;
        return tr;
      }));
      if (data.records.length) renderRecord(data.records[0]);
    }

    async function runCycle() {
      if (cycleRunning) return;
      cycleRunning = true;
      errorEl.textContent = '';
      runBtn.disabled = true;
      runBtn.textContent = 'Running';
      try {
        const payload = {
          symbol: document.getElementById('symbol').value,
          mode: document.getElementById('mode').value,
          candleInterval: document.getElementById('candleInterval').value,
          days: Number(document.getElementById('days').value || 60)
        };
        if (payload.mode === 'fo_intraday' || payload.mode === 'fo_carry') {
          payload.contractMode = 'builder';
          payload.underlying = document.getElementById('underlying').value;
          payload.strike = document.getElementById('strike').value;
          payload.optionType = document.getElementById('optionType').value;
          payload.expiry = document.getElementById('expiry').value;
        }
        const res = await fetch('/api/run', {
          method: 'POST',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || 'Run failed');
        renderRecord(data);
        await loadHistory();
      } catch (error) {
        errorEl.textContent = error.message;
      } finally {
        runBtn.disabled = false;
        runBtn.textContent = 'Run Cycle';
        cycleRunning = false;
      }
    }

    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      await runCycle();
    });

    settingsForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      const message = document.getElementById('settingsMessage');
      try {
        const settings = {
          KITE_API_KEY: document.getElementById('kiteKey').value,
          KITE_ACCESS_TOKEN: document.getElementById('kiteToken').value,
          NEWS_API_KEY: document.getElementById('newsKey').value,
          OPENAI_API_KEY: document.getElementById('openaiKey').value,
          OPENAI_WEB_MODEL: document.getElementById('openaiModel').value,
          OPENAI_DECISION_MODEL: document.getElementById('openaiModel').value,
          ENABLE_OPENAI_WEB_RESEARCH: document.getElementById('openaiResearch').value,
          ENABLE_OPENAI_DECISION: document.getElementById('openaiDecision').value,
          MAX_TRADE_QTY: document.getElementById('maxQty').value,
          MAX_ORDER_NOTIONAL: document.getElementById('maxNotional').value
        };
        const res = await fetch('/api/config', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({settings})});
        const data = await res.json();
        if (!data.ok) throw new Error(data.error || 'Save failed');
        message.textContent = data.message;
        settingsForm.reset();
        await loadStatus();
        await loadConfig();
      } catch (error) { message.textContent = error.message; }
    });

    autoBtn.addEventListener('click', async () => {
      if (autoTimer) {
        clearInterval(autoTimer);
        autoTimer = null;
        autoBtn.textContent = 'Start Auto';
        return;
      }
      await runCycle();
      const seconds = Math.max(10, Number(document.getElementById('autoSeconds').value || 60));
      autoTimer = setInterval(runCycle, seconds * 1000);
      autoBtn.textContent = 'Stop Auto';
    });

    loadStatus();
    loadConfig();
    loadHistory();
    document.getElementById('mode').addEventListener('change', () => {
      const mode = document.getElementById('mode').value;
      const isFo = mode === 'fo_intraday' || mode === 'fo_carry';
      document.getElementById('foPanel').classList.toggle('active', isFo);
      if (isFo) document.getElementById('symbol').value = '';
    });
    setInterval(loadHistory, 10000);
  </script>
</body>
</html>
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the AI Trader dashboard")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    return parser


def trading_mode_to_order_settings(mode: str) -> tuple[str, str]:
    modes = {
        "equity_intraday": ("NSE", "MIS"),
        "equity_delivery": ("NSE", "CNC"),
        "fo_intraday": ("NFO", "MIS"),
        "fo_carry": ("NFO", "NRML"),
    }
    if mode not in modes:
        raise ValueError(f"Unsupported trading mode: {mode}")
    return modes[mode]


def parse_int(value: Any, field: str, minimum: int, maximum: int, default: int | None = None) -> int:
    if (value is None or value == "") and default is not None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{field} must be a number.")
    if parsed < minimum or parsed > maximum:
        raise ValueError(f"{field} must be between {minimum} and {maximum}.")
    return parsed


def resolve_dashboard_option_symbol(payload: Dict[str, Any]) -> str:
    settings = load_settings()
    provider = ZerodhaDataProvider(settings.kite_api_key, settings.kite_access_token)
    underlying = str(payload.get("underlying") or "").strip().upper()
    try:
        strike = float(payload.get("strike") or 0)
    except (TypeError, ValueError):
        raise ValueError("F&O strike must be a number.")
    option_type = str(payload.get("optionType") or "").strip().upper()
    expiry = str(payload.get("expiry") or "nearest").strip()
    if not underlying or strike <= 0:
        raise ValueError("F&O underlying and strike are required.")
    return provider.resolve_nfo_option(underlying, strike, option_type, expiry)


def main() -> None:
    args = build_parser().parse_args()
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"Dashboard running at http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    main()
