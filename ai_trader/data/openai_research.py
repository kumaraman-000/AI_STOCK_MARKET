from __future__ import annotations

import json
import re
import urllib.request
from typing import Any, Dict, List

from ai_trader.models import WebResearchInsight
from ai_trader.utils import clamp


class OpenAIWebResearchProvider:
    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def research(self, company_query: str) -> WebResearchInsight:
        if not self.api_key:
            return WebResearchInsight(
                enabled=False,
                company_query=company_query,
                sentiment_score=0.0,
                risk_score=0.0,
                summary="OpenAI web research skipped because OPENAI_API_KEY is missing.",
                catalysts=[],
                risks=[],
                citations=[],
                error="OPENAI_API_KEY is missing.",
            )

        try:
            payload = self._request(company_query)
            text = self._extract_text(payload)
            parsed = self._parse_json(text)
            citations = self._extract_citations(payload)
            return WebResearchInsight(
                enabled=True,
                company_query=company_query,
                sentiment_score=clamp(float(parsed.get("sentiment_score", 0.0)), -1.0, 1.0),
                risk_score=clamp(float(parsed.get("risk_score", 0.0)), 0.0, 1.0),
                summary=str(parsed.get("summary", "")).strip(),
                catalysts=[str(item) for item in parsed.get("catalysts", [])][:5],
                risks=[str(item) for item in parsed.get("risks", [])][:5],
                citations=citations[:8],
            )
        except Exception as exc:
            return WebResearchInsight(
                enabled=True,
                company_query=company_query,
                sentiment_score=0.0,
                risk_score=0.0,
                summary="OpenAI web research failed.",
                catalysts=[],
                risks=[],
                citations=[],
                error=str(exc),
            )

    def _request(self, company_query: str) -> Dict[str, Any]:
        body = {
            "model": self.model,
            "tools": [{"type": "web_search"}],
            "tool_choice": "auto",
            "include": ["web_search_call.action.sources"],
            "input": self._prompt(company_query),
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

    @staticmethod
    def _prompt(company_query: str) -> str:
        return (
            "Search the live web for recent market-moving information about "
            f"{company_query} relevant to Indian stock/F&O trading. Check earnings, "
            "guidance, regulation, management changes, litigation, credit rating, "
            "large deals, sector news, macro links, and unusual negative events. "
            "Return only valid JSON with these keys: sentiment_score (-1 to 1), "
            "risk_score (0 to 1), summary (short), catalysts (array), risks (array). "
            "Do not include trading advice or guaranteed outcomes."
        )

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
            raise ValueError("OpenAI response did not include text output.")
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
    def _extract_citations(payload: Dict[str, Any]) -> List[str]:
        urls: List[str] = []
        for item in payload.get("output", []):
            if item.get("type") == "message":
                for content in item.get("content", []):
                    for annotation in content.get("annotations", []):
                        url = annotation.get("url")
                        if url and url not in urls:
                            urls.append(url)
            if item.get("type") == "web_search_call":
                for source in (item.get("action") or {}).get("sources", []):
                    url = source.get("url")
                    if url and url not in urls:
                        urls.append(url)
        return urls
