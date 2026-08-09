from __future__ import annotations

import argparse
import json
import statistics
import urllib.parse
import urllib.request
from dataclasses import asdict
from typing import Any, Dict, List, Optional, Sequence

from ai_trader.config import load_settings
from ai_trader.models import NewsItem
from ai_trader.utils import clamp

class NewsSentimentProvider:
    POSITIVE_WORDS = {
        "beat", "bullish", "buy", "growth", "gain", "higher", "profit", "rally",
        "record", "strong", "upgrade", "wins",
    }
    NEGATIVE_WORDS = {
        "bearish", "concern", "decline", "downgrade", "fall", "fraud", "loss",
        "miss", "probe", "risk", "weak",
    }

    def __init__(self, api_key: Optional[str]) -> None:
        self.api_key = api_key

    def fetch(self, symbol: str, limit: int = 8) -> List[NewsItem]:
        payload = self.fetch_raw(symbol, limit)

        items: List[NewsItem] = []
        for article in (payload.get("articles") or [])[:limit]:
            title = article.get("title") or ""
            items.append(
                NewsItem(
                    title=title,
                    source=(article.get("source") or {}).get("name") or "Unknown",
                    published_at=article.get("publishedAt") or "",
                    sentiment=self.score_text(title),
                )
            )
        return items

    def fetch_raw(self, symbol: str, limit: int = 8) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("NEWS_API_KEY is missing. Add it to Testing_AI/.env or your environment.")

        params = urllib.parse.urlencode(
            {
                "q": symbol,
                "language": "en",
                "sortBy": "publishedAt",
                "pageSize": limit,
                "apiKey": self.api_key,
            }
        )
        with urllib.request.urlopen(f"https://newsapi.org/v2/everything?{params}", timeout=8) as response:
            return json.loads(response.read().decode("utf-8"))

    def aggregate_score(self, news_items: Sequence[NewsItem]) -> float:
        if not news_items:
            return 0.0
        return clamp(statistics.mean(item.sentiment for item in news_items), -1.0, 1.0)

    def score_text(self, text: str) -> float:
        words = {word.strip(".,:;!?()[]{}'\"").lower() for word in text.split()}
        positive = len(words & self.POSITIVE_WORDS)
        negative = len(words & self.NEGATIVE_WORDS)
        if positive == negative == 0:
            return 0.0
        return clamp((positive - negative) / max(positive + negative, 1), -1.0, 1.0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check only the news provider response")
    parser.add_argument("--symbol", help="Stock symbol/company name, for example RELIANCE")
    parser.add_argument("--limit", type=int, default=8, help="Number of articles to request")
    parser.add_argument("--raw", action="store_true", help="Print raw NewsAPI response")
    return parser


def main() -> None:
    args = build_parser().parse_args()
    symbol = args.symbol or input("Enter stock symbol: ").strip().upper()
    if not symbol:
        raise SystemExit("Stock symbol is required.")

    settings = load_settings()
    provider = NewsSentimentProvider(settings.news_api_key)

    if args.raw:
        payload = provider.fetch_raw(symbol, args.limit)
        print(json.dumps(_safe_payload(payload), indent=2))
        return

    items = provider.fetch(symbol, args.limit)
    print(json.dumps(
        {
            "symbol": symbol,
            "mode": "newsapi",
            "aggregate_sentiment": provider.aggregate_score(items),
            "articles": [asdict(item) for item in items],
        },
        indent=2,
    ))


def _safe_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
    articles = payload.get("articles") or []
    return {
        "status": payload.get("status"),
        "totalResults": payload.get("totalResults"),
        "articleCountReturned": len(articles),
        "articles": [
            {
                "source": _article_source(article) if isinstance(article, dict) else None,
                "author": article.get("author") if isinstance(article, dict) else None,
                "title": article.get("title") if isinstance(article, dict) else None,
                "description": article.get("description") if isinstance(article, dict) else None,
                "url": article.get("url") if isinstance(article, dict) else None,
                "publishedAt": article.get("publishedAt") if isinstance(article, dict) else None,
            }
            for article in articles
        ],
    }


def _article_source(article: Dict[str, Any]) -> str | None:
    source = article.get("source")
    if isinstance(source, dict):
        return source.get("name")
    if isinstance(source, str):
        return source
    return None


if __name__ == "__main__":
    main()
