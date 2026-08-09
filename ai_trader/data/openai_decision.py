from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Dict, List, Sequence

from dataclasses import asdict

from ai_trader.models import Candle, Fundamentals, MarketSnapshot, NewsItem, OpenAIDecisionInsight, WebResearchInsight
from ai_trader.utils import clamp


class OpenAIDecisionProvider:
    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def review(
        self,
        symbol: str,
        exchange: str,
        product: str,
        candles: Sequence[Candle],
        current_price: float,
        indicators: Dict[str, float],
        technical_score: float,
        mathematical_score: float,
        mathematical_insight: str,
        market_snapshot: MarketSnapshot | None,
        fundamentals: Fundamentals | None,
        historical_score: float,
        sentiment_score: float,
        news_items: Sequence[NewsItem],
        web_research: WebResearchInsight | None,
        traditional_score: float,
    ) -> OpenAIDecisionInsight:
        if not self.api_key:
            return OpenAIDecisionInsight(
                enabled=False,
                score=traditional_score,
                confidence=0.0,
                direction="SIDEWAYS",
                action="HOLD",
                risk_level="HIGH",
                reasoning="OpenAI decision overlay skipped because OPENAI_API_KEY is missing.",
                warnings=["OPENAI_API_KEY is missing."],
                error="OPENAI_API_KEY is missing.",
            )

        try:
            payload = self._request(
                symbol=symbol,
                exchange=exchange,
                product=product,
                candles=candles,
                current_price=current_price,
                indicators=indicators,
                technical_score=technical_score,
                mathematical_score=mathematical_score,
                mathematical_insight=mathematical_insight,
                market_snapshot=market_snapshot,
                fundamentals=fundamentals,
                historical_score=historical_score,
                sentiment_score=sentiment_score,
                news_items=news_items,
                web_research=web_research,
                traditional_score=traditional_score,
            )
            parsed = self._parse_json(self._extract_text(payload))
            return OpenAIDecisionInsight(
                enabled=True,
                score=clamp(float(parsed.get("score", traditional_score)), -1.0, 1.0),
                confidence=clamp(float(parsed.get("confidence", 0.0)), 0.0, 100.0),
                direction=self._choice(str(parsed.get("direction", "SIDEWAYS")).upper(), {"UP", "DOWN", "SIDEWAYS"}, "SIDEWAYS"),
                action=self._choice(str(parsed.get("action", "HOLD")).upper(), {"BUY", "SELL", "HOLD"}, "HOLD"),
                risk_level=self._choice(str(parsed.get("risk_level", "HIGH")).upper(), {"LOW", "MEDIUM", "HIGH"}, "HIGH"),
                reasoning=str(parsed.get("reasoning", "")).strip(),
                warnings=[str(item) for item in parsed.get("warnings", [])][:5],
            )
        except Exception as exc:
            return OpenAIDecisionInsight(
                enabled=True,
                score=traditional_score,
                confidence=0.0,
                direction="SIDEWAYS",
                action="HOLD",
                risk_level="HIGH",
                reasoning="OpenAI decision overlay failed; traditional signal was used.",
                warnings=[],
                error=str(exc),
            )

    def _request(self, **context: Any) -> Dict[str, Any]:
        body = {
            "model": self.model,
            "input": self._prompt(context),
        }
        request = urllib.request.Request(
            "https://api.openai.com/v1/responses",
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=35) as response:
            return json.loads(response.read().decode("utf-8"))

    def _prompt(self, context: Dict[str, Any]) -> str:
        compact_context = {
            "symbol": context["symbol"],
            "exchange": context["exchange"],
            "product": context["product"],
            "current_price": context["current_price"],
            "latest_candles": [self._candle_dict(candle) for candle in context["candles"][-40:]],
            "indicators": self._round_dict(context["indicators"]),
            "technical_score": round(float(context["technical_score"]), 4),
            "mathematical_score": round(float(context["mathematical_score"]), 4),
            "mathematical_insight": context["mathematical_insight"],
            "market_snapshot": asdict(context["market_snapshot"]) if context.get("market_snapshot") else {},
            "fundamentals": asdict(context["fundamentals"]) if context.get("fundamentals") else {},
            "historical_score": round(float(context["historical_score"]), 4),
            "sentiment_score": round(float(context["sentiment_score"]), 4),
            "traditional_score": round(float(context["traditional_score"]), 4),
            "news_headlines": [item.title for item in context["news_items"][:8]],
            "web_research": self._research_dict(context["web_research"]),
        }
        return (
            "You are a cautious Indian equity and F&O market decision reviewer. "
            "Use the provided technical indicators, mathematical model output, live candle sequence, "
            "news sentiment, and web research. Do not guarantee profit. Prefer HOLD when evidence is weak, "
            "contradictory, illiquid, or high-risk. Return only valid JSON with keys: "
            "score (-1 to 1), confidence (0 to 100), direction (UP/DOWN/SIDEWAYS), "
            "action (BUY/SELL/HOLD), risk_level (LOW/MEDIUM/HIGH), reasoning (short), warnings (array). "
            f"Context: {json.dumps(compact_context)}"
        )

    @staticmethod
    def _candle_dict(candle: Candle) -> Dict[str, Any]:
        return {
            "time": candle.timestamp.isoformat(),
            "open": candle.open,
            "high": candle.high,
            "low": candle.low,
            "close": candle.close,
            "volume": candle.volume,
        }

    @staticmethod
    def _research_dict(research: WebResearchInsight | None) -> Dict[str, Any]:
        if not research:
            return {}
        return {
            "sentiment_score": research.sentiment_score,
            "risk_score": research.risk_score,
            "summary": research.summary,
            "catalysts": research.catalysts,
            "risks": research.risks,
            "error": research.error,
        }

    @staticmethod
    def _round_dict(values: Dict[str, float]) -> Dict[str, float]:
        return {key: round(float(value), 4) for key, value in values.items()}

    @staticmethod
    def _extract_text(payload: Dict[str, Any]) -> str:
        if payload.get("output_text"):
            return str(payload["output_text"])
        chunks: List[str] = []
        for item in payload.get("output", []):
            if item.get("type") != "message":
                continue
            for content in item.get("content", []):
                if "text" in content:
                    chunks.append(str(content["text"]))
        if not chunks:
            raise ValueError("OpenAI decision response did not include text output.")
        return "\n".join(chunks)

    @staticmethod
    def _parse_json(text: str) -> Dict[str, Any]:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", text, flags=re.DOTALL)
            if not match:
                raise
            return json.loads(match.group(0))

    @staticmethod
    def _choice(value: str, allowed: set[str], default: str) -> str:
        return value if value in allowed else default
