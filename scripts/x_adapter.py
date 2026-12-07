"""X 采集适配层。

默认使用 twscrape；第三方数据 API 可以在后续实现同一个接口后替换。
这一层只负责取数据，不做任何语义判断。
"""

from __future__ import annotations

import os
from datetime import datetime


class XAdapter:
    async def fetch_user_tweets(self, handle: str, start: datetime, end: datetime, limit: int = 50) -> list[dict]:
        raise NotImplementedError

    async def search(self, query: str, start: datetime, end: datetime, limit: int = 100) -> list[dict]:
        raise NotImplementedError


class TwscrapeAdapter(XAdapter):
    def __init__(self, accounts_db: str | None = None):
        default_db = os.path.expanduser("~/.config/ai-digest/x_accounts.db")
        self.accounts_db = os.path.expanduser(
            accounts_db or os.environ.get("X_ACCOUNTS_DB", default_db)
        )
        self._client = None

    async def _get_api(self):
        if self._client is None:
            try:
                from twscrape import API
            except ImportError as exc:
                raise RuntimeError("需要 twscrape：python3 -m pip install twscrape") from exc
            self._client = API(self.accounts_db)
        return self._client

    async def fetch_user_tweets(self, handle: str, start: datetime, end: datetime, limit: int = 50) -> list[dict]:
        handle = handle.lstrip("@")
        query = f"from:{handle} since:{start:%Y-%m-%d} until:{end:%Y-%m-%d}"
        return await self.search(query, start, end, limit=limit)

    async def search(self, query: str, start: datetime, end: datetime, limit: int = 100) -> list[dict]:
        try:
            from twscrape import gather
        except ImportError as exc:
            raise RuntimeError("需要 twscrape：python3 -m pip install twscrape") from exc

        api = await self._get_api()
        tweets = await gather(api.search(query, limit=limit))

        result: list[dict] = []
        for tweet in tweets:
            published = getattr(tweet, "date", None)
            if published is not None:
                if getattr(published, "tzinfo", None) is None:
                    published = published.replace(tzinfo=start.tzinfo)
                if published < start or published > end:
                    continue
            result.append(self._to_dict(tweet))
        return result

    @staticmethod
    def _to_dict(tweet) -> dict:
        user = getattr(tweet, "user", None)
        if isinstance(user, dict):
            author = user.get("username", "")
        else:
            author = getattr(user, "username", "") if user else ""

        published = getattr(tweet, "date", None)
        if hasattr(published, "isoformat"):
            published_str = published.isoformat()
        else:
            published_str = str(published) if published else ""

        links: list[str] = []
        for link in getattr(tweet, "links", []) or []:
            url = getattr(link, "url", None) or (link if isinstance(link, str) else None)
            if url:
                links.append(url)

        return {
            "id": str(getattr(tweet, "id", "") or ""),
            "url": getattr(tweet, "url", "") or "",
            "date": published_str,
            "text": (
                getattr(tweet, "rawContent", None)
                or getattr(tweet, "renderedContent", None)
                or getattr(tweet, "text", "")
                or ""
            ),
            "author": author,
            "links": links,
            "metrics": {
                "like_count": getattr(tweet, "likeCount", 0) or 0,
                "retweet_count": getattr(tweet, "retweetCount", 0) or 0,
                "reply_count": getattr(tweet, "replyCount", 0) or 0,
                "quote_count": getattr(tweet, "quoteCount", 0) or 0,
            },
        }


def build_x_adapter(config: dict | None) -> XAdapter:
    config = config or {}
    backend = config.get("default", "x_scrape")
    if backend in {"x_scrape", "twscrape"}:
        return TwscrapeAdapter(config.get("accounts_db"))
    raise RuntimeError(f"暂不支持的 X adapter：{backend}")
