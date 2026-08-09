from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List


class HistoryStore:
    def __init__(self, path: str | Path | None = None) -> None:
        root = Path(__file__).resolve().parents[1]
        self.path = Path(path) if path else root / "logs" / "trades.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, record: Dict[str, Any]) -> None:
        payload = {"timestamp": datetime.now().isoformat(timespec="seconds"), **record}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(_json_ready(payload)) + "\n")

    def latest(self, limit: int = 50) -> List[Dict[str, Any]]:
        if not self.path.exists():
            return []
        lines = self.path.read_text(encoding="utf-8").splitlines()
        records = []
        for line in lines[-limit:]:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
        return list(reversed(records))


class PositionStore:
    def __init__(self, path: str | Path | None = None) -> None:
        root = Path(__file__).resolve().parents[1]
        self.path = Path(path) if path else root / "logs" / "positions.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def quantity(self, symbol: str, exchange: str, product: str) -> int:
        return int(self._read().get(self._key(symbol, exchange, product), 0))

    def apply_fill(self, symbol: str, exchange: str, product: str, action: str, quantity: int) -> int:
        positions = self._read()
        key = self._key(symbol, exchange, product)
        current = int(positions.get(key, 0))
        if action == "BUY":
            current += quantity
        elif action == "SELL":
            current = max(0, current - quantity)
        positions[key] = current
        self.path.write_text(json.dumps(positions, indent=2), encoding="utf-8")
        return current

    def _read(self) -> Dict[str, int]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    @staticmethod
    def _key(symbol: str, exchange: str, product: str) -> str:
        return f"{exchange.upper()}:{symbol.upper()}:{product.upper()}"


def _json_ready(value: Any) -> Any:
    if is_dataclass(value):
        return _json_ready(asdict(value))
    if isinstance(value, dict):
        return {key: _json_ready(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_ready(item) for item in value]
    return value
