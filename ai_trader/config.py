from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    kite_api_key: str
    kite_access_token: str
    news_api_key: str
    openai_api_key: str
    openai_model: str
    openai_decision_model: str
    enable_openai_research: bool
    enable_openai_decision: bool
    macro_score: float
    live_trading: bool
    product: str
    exchange: str
    max_quantity: int
    min_confidence: float
    allow_high_risk: bool
    live_trading_confirmation: str
    allow_nfo_live_trading: bool
    max_order_notional: float
    enforce_market_hours: bool


def load_settings() -> Settings:
    load_env_file()
    return Settings(
        kite_api_key=os.getenv("KITE_API_KEY", ""),
        kite_access_token=os.getenv("KITE_ACCESS_TOKEN", ""),
        news_api_key=os.getenv("NEWS_API_KEY", ""),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        openai_model=os.getenv("OPENAI_WEB_MODEL", "gpt-5-mini"),
        openai_decision_model=os.getenv("OPENAI_DECISION_MODEL", os.getenv("OPENAI_WEB_MODEL", "gpt-5-mini")),
        # Optional external services must be explicitly enabled.  This keeps a
        # fresh checkout offline-safe and avoids accidental API usage.
        enable_openai_research=_bool_env("ENABLE_OPENAI_WEB_RESEARCH", False),
        enable_openai_decision=_bool_env("ENABLE_OPENAI_DECISION", False),
        macro_score=_float_env("MACRO_SCORE", 0.0, -1.0, 1.0),
        live_trading=_bool_env("AUTO_TRADE_LIVE", False),
        product=os.getenv("KITE_PRODUCT", "MIS"),
        exchange=os.getenv("KITE_EXCHANGE", "NSE"),
        max_quantity=max(1, _int_env("MAX_TRADE_QTY", 1)),
        min_confidence=_float_env("MIN_TRADE_CONFIDENCE", 62.0, 50.0, 95.0),
        allow_high_risk=_bool_env("ALLOW_HIGH_RISK_TRADES", False),
        live_trading_confirmation=os.getenv("LIVE_TRADING_CONFIRMATION", ""),
        allow_nfo_live_trading=_bool_env("ALLOW_NFO_LIVE_TRADING", False),
        max_order_notional=_float_env("MAX_ORDER_NOTIONAL", 10_000.0, 1.0, 10_000_000.0),
        enforce_market_hours=_bool_env("ENFORCE_MARKET_HOURS", True),
    )


def load_env_file(path: str | None = None) -> None:
    env_path = Path(path) if path else Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        return

    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def update_local_settings(values: dict[str, str]) -> None:
    """Persist dashboard-managed settings without exposing them in responses."""
    allowed = {
        "KITE_API_KEY", "KITE_ACCESS_TOKEN", "NEWS_API_KEY", "OPENAI_API_KEY",
        "OPENAI_WEB_MODEL", "OPENAI_DECISION_MODEL", "ENABLE_OPENAI_WEB_RESEARCH",
        "ENABLE_OPENAI_DECISION", "AUTO_TRADE_LIVE", "LIVE_TRADING_CONFIRMATION",
        "ALLOW_NFO_LIVE_TRADING", "MAX_ORDER_NOTIONAL", "ENFORCE_MARKET_HOURS",
        "MAX_TRADE_QTY", "MIN_TRADE_CONFIDENCE", "ALLOW_HIGH_RISK_TRADES",
        "KITE_EXCHANGE", "KITE_PRODUCT", "MACRO_SCORE",
    }
    invalid = set(values) - allowed
    if invalid:
        raise ValueError(f"Unsupported settings: {', '.join(sorted(invalid))}")
    env_path = Path(__file__).resolve().parents[1] / ".env"
    existing: dict[str, str] = {}
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                existing[key.strip()] = value.strip()
    for key, value in values.items():
        if value != "":
            existing[key] = value.strip()
            os.environ[key] = value.strip()
    env_path.write_text("\n".join(f"{key}={value}" for key, value in sorted(existing.items())) + "\n", encoding="utf-8")


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _float_env(name: str, default: float, lower: float, upper: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
    except ValueError:
        value = default
    return max(lower, min(upper, value))
