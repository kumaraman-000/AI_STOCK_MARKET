from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ai_trader.models import Fundamentals


class FundamentalsProvider:
    """Loads real fundamentals supplied by the user or an external export.

    There is no synthetic fallback. Missing metrics stay None and the source explains
    why they are unavailable.
    """

    def __init__(self, path: str | Path | None = None) -> None:
        root = Path(__file__).resolve().parents[2]
        self.path = Path(path) if path else root / "data" / "fundamentals.json"

    def get(self, symbol: str) -> Fundamentals:
        clean_symbol = symbol.split(":")[-1].upper()
        if not self.path.exists():
            return Fundamentals(source=f"unavailable: {self.path}")

        payload = json.loads(self.path.read_text(encoding="utf-8"))
        record = payload.get(clean_symbol)
        if not isinstance(record, dict):
            return Fundamentals(source=f"unavailable: {clean_symbol}")

        return Fundamentals(
            market_cap=_optional_float(record.get("market_cap")),
            roe=_optional_float(record.get("roe")),
            pe_ratio=_optional_float(record.get("pe_ratio")),
            eps_ttm=_optional_float(record.get("eps_ttm")),
            pb_ratio=_optional_float(record.get("pb_ratio")),
            dividend_yield=_optional_float(record.get("dividend_yield")),
            industry_pe=_optional_float(record.get("industry_pe")),
            book_value=_optional_float(record.get("book_value")),
            debt_to_equity=_optional_float(record.get("debt_to_equity")),
            face_value=_optional_float(record.get("face_value")),
            source=str(record.get("source") or self.path),
        )


def _optional_float(value: Any) -> float | None:
    if value in {None, ""}:
        return None
    return float(value)
