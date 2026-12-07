#!/usr/bin/env python3
"""采集信息源，把本次窗口的 JSON 输出到 stdout。

采集窗口 = 执行时刻往前 collection.window_hours 小时（默认 24）。
不写任何过程文件。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from zoneinfo import ZoneInfo

try:
    import yaml
except ImportError:
    yaml = None

from x_adapter import build_x_adapter

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "fbclid", "gclid", "yclid", "mc_cid", "mc_eid", "ref", "ref_src",
}

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


def iso(dt: datetime) -> str:
    return dt.isoformat()


def canonical_url(url: str) -> str:
    try:
        parsed = urlparse(url)
        query = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=True)
            if k.lower() not in TRACKING_PARAMS
        ]
        return urlunparse(
            (parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, parsed.params, urlencode(query), "")
        )
    except Exception:
        return url


def load_config(path: Path) -> dict:
    if yaml is None:
        raise RuntimeError("需要 PyYAML：python3 -m pip install PyYAML")
    with path.open(encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


def make_item(**kwargs) -> dict:
    item = {
        "item_id": "",
        "source_id": "",
        "source_name": "",
        "domain": "both",
        "method": "",
        "author": "",
        "published_at": "",
        "title": "",
        "text": "",
        "url": "",
        "links": [],
        "metrics": {},
        "content_type_hint": "unknown",
    }
    item.update(kwargs)
    item["links"] = [
        canonical_url(link)
        for link in item.get("links", [])
        if isinstance(link, str) and link.startswith("http")
    ]
    return item


def tweet_to_item(tweet: dict, source: dict) -> dict | None:
    tweet_id = str(tweet.get("id") or "")
    text = tweet.get("text") or ""
    if not tweet_id or not text:
        return None
    return make_item(
        item_id=f"x:{tweet_id}",
        source_id=source["id"],
        source_name=source["name"],
        domain=source.get("domain", "both"),
        method="x",
        author=tweet.get("author") or "",
        published_at=tweet.get("date") or "",
        title=text.split("\n", 1)[0][:120],
        text=text,
        url=tweet.get("url") or f"https://x.com/i/status/{tweet_id}",
        links=tweet.get("links") or [],
        metrics=tweet.get("metrics") or {},
    )


async def collect_x(sources: list[dict], adapter, start: datetime, end: datetime, limit: int, pause: float) -> list[dict]:
    items: list[dict] = []
    for source in sources:
        if source.get("method") != "x":
            continue
        handle = str(source.get("handle", "")).lstrip("@")
        if not handle:
            continue
        try:
            tweets = await adapter.fetch_user_tweets(handle, start, end, limit=limit)
        except Exception as exc:
            print(f"[warn] X {handle}: {exc}", file=sys.stderr)
            continue
        for tweet in tweets:
            item = tweet_to_item(tweet, source)
            if item:
                items.append(item)
        await asyncio.sleep(pause)
    return items


async def collect_keyword_search(config: dict, adapter, start: datetime, end: datetime, limit: int, pause: float) -> list[dict]:
    items: list[dict] = []
    for entry in config.get("keyword_search", []) or []:
        query = str(entry.get("query", "")).strip()
        if not query:
            continue
        full_query = f"{query} since:{start:%Y-%m-%d} until:{end:%Y-%m-%d}"
        try:
            tweets = await adapter.search(full_query, start, end, limit=limit)
        except Exception as exc:
            print(f"[warn] search {query}: {exc}", file=sys.stderr)
            continue
        source_id = f"x-search:{hashlib.sha1(query.encode('utf-8')).hexdigest()[:8]}"
        source = {
            "id": source_id,
            "name": f"X 搜索：{query[:40]}",
            "domain": entry.get("domain", "both"),
        }
        for tweet in tweets:
            item = tweet_to_item(tweet, source)
            if item:
                items.append(item)
        await asyncio.sleep(pause)
    return items


def collect_hf(source: dict, timeout: int) -> list[dict]:
    import requests

    response = requests.get(source["url"], timeout=timeout, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    entries = response.json()

    items: list[dict] = []
    for entry in entries:
        paper = entry.get("paper") if isinstance(entry, dict) else None
        paper = paper or entry
        paper_id = paper.get("id") or entry.get("id")
        title = paper.get("title") or ""
        if not paper_id or not title:
            continue
        authors = paper.get("authors") or []
        author = ", ".join(
            author.get("name", "") for author in authors if isinstance(author, dict)
        )[:200]
        url = f"https://huggingface.co/papers/{paper_id}"
        items.append(
            make_item(
                item_id=f"hf:{paper_id}",
                source_id=source["id"],
                source_name=source["name"],
                domain=source.get("domain", "both"),
                method="api",
                author=author,
                published_at=paper.get("publishedAt") or entry.get("publishedAt") or "",
                title=title,
                text=paper.get("summary") or "",
                url=url,
                links=[url],
                content_type_hint="research",
            )
        )
    return items


def html_to_text(html: str) -> str:
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "aside"]):
            tag.decompose()
        return "\n".join(line.strip() for line in soup.get_text("\n").splitlines() if line.strip())
    except Exception:
        return re.sub(r"<[^>]+>", " ", html)


def collect_website(source: dict, timeout: int) -> list[dict]:
    import requests

    response = requests.get(source["url"], timeout=timeout, headers={"User-Agent": USER_AGENT})
    response.raise_for_status()
    html = response.text

    title = source["name"]
    links: list[str] = []
    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        if soup.title and soup.title.string:
            title = soup.title.string.strip() or title
        base = urlparse(source["url"])
        for anchor in soup.find_all("a", href=True):
            href = anchor["href"]
            if href.startswith("http"):
                links.append(href)
            elif href.startswith("/"):
                links.append(f"{base.scheme}://{base.netloc}{href}")
    except Exception:
        pass

    return [
        make_item(
            item_id=f"web:{hashlib.sha1((source['url'] + title).encode('utf-8')).hexdigest()[:16]}",
            source_id=source["id"],
            source_name=source["name"],
            domain=source.get("domain", "both"),
            method="website",
            published_at="",
            title=title,
            text=html_to_text(html)[:20000],
            url=source["url"],
            links=links[:100],
        )
    ]


def collect_rss(source: dict, start: datetime, end: datetime) -> list[dict]:
    import feedparser

    feed_url = source.get("feed") or source.get("url")
    if not feed_url:
        return []

    parsed = feedparser.parse(feed_url)
    items: list[dict] = []
    for entry in parsed.entries:
        link = entry.get("link") or ""
        title = entry.get("title") or ""
        summary = entry.get("summary") or entry.get("description") or ""
        if not title and not link:
            continue
        published_dt = None
        if entry.get("published_parsed"):
            published_dt = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc)
            if published_dt < start or published_dt > end:
                continue
        items.append(
            make_item(
                item_id=f"rss:{entry.get('id') or link or title}",
                source_id=source["id"],
                source_name=source["name"],
                domain=source.get("domain", "both"),
                method="rss",
                author=entry.get("author", ""),
                published_at=iso(published_dt) if published_dt else "",
                title=title,
                text=summary,
                url=link,
                links=[link] if link else [],
            )
        )
    return items


def make_dry_run_items(sources: list[dict], start: datetime) -> list[dict]:
    items: list[dict] = []
    for source in sources:
        handle = str(source.get("handle", "")).lstrip("@")
        if source.get("method") == "x" and handle:
            url = f"https://x.com/{handle}"
        else:
            url = source.get("url") or f"https://example.com/{source['id']}"
        items.append(
            make_item(
                item_id=f"dry:{source['id']}",
                source_id=source["id"],
                source_name=source["name"],
                domain=source.get("domain", "both"),
                method=source.get("method", "x"),
                author=source.get("handle", ""),
                published_at=iso(start + timedelta(hours=1)),
                title=f"[dry-run] {source['name']}",
                text=f"[dry-run] {source['name']} 的样例内容，用于测试报告流程。这是一条占位数据，不代表真实信息。",
                url=url,
                links=[url],
            )
        )
    return items


async def run(args) -> int:
    config = load_config(Path(args.sources))
    window_hours = args.hours or float(config.get("collection", {}).get("window_hours", 24))
    if window_hours <= 0:
        raise SystemExit("window_hours 必须大于 0")

    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=window_hours)
    sources = [source for source in config.get("sources", []) if source.get("enabled", True)]

    report_cfg = config.get("report", {}) or {}
    output_dir = Path(os.path.expanduser(str(report_cfg.get("output_dir", "."))))
    try:
        local_tz = ZoneInfo(str(config.get("timezone", "Asia/Shanghai")))
    except Exception:
        local_tz = timezone.utc
    stamp = end.astimezone(local_tz).strftime("%Y-%m-%d-%H%M")
    output = {
        "dir": str(output_dir),
        "markdown": str(output_dir / f"report-{stamp}.md"),
        "json": str(output_dir / f"report-{stamp}.json"),
    }

    if args.dry_run:
        items = make_dry_run_items(sources, start)
    else:
        adapter = build_x_adapter(config.get("adapters", {}).get("x", {}))
        items = []
        items.extend(await collect_x(sources, adapter, start, end, args.tweet_limit, args.sleep))
        items.extend(await collect_keyword_search(config, adapter, start, end, args.tweet_limit, args.sleep))

        for source in sources:
            method = source.get("method")
            try:
                if method == "api":
                    items.extend(collect_hf(source, args.timeout))
                elif method == "website":
                    items.extend(collect_website(source, args.timeout))
                elif method == "rss":
                    items.extend(collect_rss(source, start, end))
            except Exception as exc:
                print(f"[warn] {source['id']}: {exc}", file=sys.stderr)

        deduped: dict[str, dict] = {}
        for item in items:
            deduped.setdefault(item["item_id"], item)
        items = list(deduped.values())

    items.sort(key=lambda entry: entry.get("published_at") or "", reverse=True)

    if not args.dry_run and items:
        output_dir.mkdir(parents=True, exist_ok=True)

    payload = {
        "period": {"start": iso(start), "end": iso(end)},
        "window_hours": window_hours,
        "output": output,
        "items": items,
    }
    json.dump(payload, sys.stdout, ensure_ascii=False)
    sys.stdout.write("\n")
    print(
        f"[info] window {iso(start)} .. {iso(end)} ({window_hours}h), items={len(items)}",
        file=sys.stderr,
    )
    return 0 if items else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="采集执行时刻前 N 小时的 AI / 具身智能信息")
    parser.add_argument("--sources", default="sources.yaml")
    parser.add_argument("--hours", type=float, default=0, help="覆盖配置里的 collection.window_hours")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--tweet-limit", type=int, default=50)
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument("--sleep", type=float, default=1.5)
    args = parser.parse_args()

    try:
        return asyncio.run(run(args))
    except RuntimeError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
