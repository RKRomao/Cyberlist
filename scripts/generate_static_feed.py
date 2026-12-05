#!/usr/bin/env python3
"""
Static feed generator for GitHub Pages deployment.
Reuses the exact crawler and classifier microservices logic without requiring Postgres/Redis.
Outputs:
  <out_dir>/data/articles.json        (list metadata for feed & inline view)
  <out_dir>/data/articles/<id>.json   (full article HTML/text for clickable reader)
  <out_dir>/data/stats.json           (precomputed stats & daily series)
  <out_dir>/data/fallback-<cat>.svg   (dark SVG fallback artwork per category)
"""
import argparse
import asyncio
import hashlib
import importlib.util
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent


def load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


classifier_mod = load_module("classifier_app", ROOT_DIR / "services" / "classifier" / "app.py")
crawler_mod = load_module("crawler_app", ROOT_DIR / "services" / "crawler" / "app.py")
api_mod = load_module("api_app", ROOT_DIR / "services" / "api" / "app.py")


def stable_int_id(url: str) -> int:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


async def fetch_existing_archive(existing_url: str) -> List[Dict[str, Any]]:
    if not existing_url:
        return []
    try:
        async with httpx.AsyncClient(follow_redirects=True) as client:
            r = await client.get(existing_url, timeout=10.0)
            if r.status_code == 200:
                data = r.json()
                if isinstance(data, list):
                    return data
    except Exception:
        pass
    return []


async def build_static_bundle(out_dir: Path, existing_base_url: str = "", max_archive: int = 400):
    data_dir = out_dir / "data"
    articles_dir = data_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)

    # Generate guaranteed category fallback SVGs
    for cat_id in api_mod.CATEGORY_META.keys():
        svg = api_mod.build_fallback_svg(cat_id, title="CyberSec Feed", source="CYBERSEC.FEED", severity="INFO")
        (data_dir / f"fallback-{cat_id}.svg").write_bytes(svg)

    async with httpx.AsyncClient(follow_redirects=True) as client:
        tasks = [crawler_mod.fetch_cybersecuritynews_wp(client)]
        for name, domain, feed_url, hdrs, scrape_full in crawler_mod.RSS_SOURCES:
            tasks.append(crawler_mod.fetch_rss_source(client, name, domain, feed_url, hdrs, scrape_full))

        batches = await asyncio.gather(*tasks, return_exceptions=True)

    raw_articles: List[Dict[str, Any]] = []
    for batch in batches:
        if isinstance(batch, list):
            raw_articles.extend(batch)
        else:
            print(f"[WARN] Source fetch error: {batch}", file=sys.stderr)

    # Deduplicate by URL and classify
    by_url: Dict[str, Dict[str, Any]] = {}
    for art in raw_articles:
        url = art["url"].strip()
        if url in by_url:
            continue
        cls = classifier_mod.classify_article(
            classifier_mod.ArticleInput(
                title=art["title"],
                summary=art.get("summary", ""),
                content=art.get("content_text", "")[:4000],
                source_categories=art.get("source_categories", []),
            )
        )
        text_len = len(art.get("content_text", ""))
        words = max(1, len((art.get("content_text") or art.get("summary") or "").split()))
        reading_mins = max(1, math.ceil(words / 220))
        pub_dt = art["published_at"]
        if isinstance(pub_dt, datetime):
            pub_iso = pub_dt.astimezone(timezone.utc).isoformat()
        else:
            pub_iso = str(pub_dt)

        aid = stable_int_id(url)
        cat = cls.primary_category
        fallback_rel = f"data/fallback-{cat}.svg"
        img_url = art.get("image_url") or fallback_rel

        by_url[url] = {
            "id": aid,
            "url": url,
            "title": art["title"],
            "summary": art.get("summary", ""),
            "image_url": img_url,
            "fallback_image_url": fallback_rel,
            "source_name": art["source_name"],
            "source_domain": art["source_domain"],
            "author": art.get("author", art["source_name"]),
            "primary_category": cat,
            "secondary_categories": cls.secondary_categories,
            "severity": cls.severity,
            "cve_ids": cls.cve_ids,
            "published_at": pub_iso,
            "crawled_at": datetime.now(timezone.utc).isoformat(),
            "reading_time_minutes": reading_mins,
            "has_full_content": text_len > 250,
            "content_html": art.get("content_html", ""),
            "content_text": art.get("content_text", ""),
        }

    # Optionally merge previous archive index (keeping fresh crawl priority)
    if existing_base_url:
        prev_items = await fetch_existing_archive(f"{existing_base_url.rstrip('/')}/data/articles.json")
        async with httpx.AsyncClient(follow_redirects=True) as client:
            for old in prev_items:
                u = old.get("url")
                aid = old.get("id")
                if u and aid and u not in by_url and len(by_url) < max_archive:
                    try:
                        r = await client.get(f"{existing_base_url.rstrip('/')}/data/articles/{aid}.json", timeout=6.0)
                        if r.status_code == 200:
                            old_full = r.json()
                            by_url[u] = old_full
                            continue
                    except Exception:
                        pass
                    by_url[u] = old

    sorted_items = sorted(by_url.values(), key=lambda x: x["published_at"], reverse=True)[:max_archive]

    # Write per-article full JSON & compact list index
    index_items = []
    for item in sorted_items:
        aid = item["id"]
        full_payload = dict(item)
        # Write full article JSON if we have content (or preserve placeholder if merged)
        if "content_html" in full_payload or not (articles_dir / f"{aid}.json").exists():
            full_payload.setdefault("content_html", f"<p>{item.get('summary', '')}</p>")
            full_payload.setdefault("content_text", item.get("summary", ""))
            (articles_dir / f"{aid}.json").write_text(
                json.dumps(full_payload, ensure_ascii=False),
                encoding="utf-8",
            )

        compact = {k: v for k, v in item.items() if k not in ("content_html", "content_text")}
        index_items.append(compact)

    (data_dir / "articles.json").write_text(
        json.dumps(index_items, ensure_ascii=False),
        encoding="utf-8",
    )

    # Precompute stats (frontend will also dynamically adjust today_count to visitor timezone)
    now_utc = datetime.now(timezone.utc)
    today_prefix = now_utc.strftime("%Y-%m-%d")
    by_category: Dict[str, int] = {}
    by_severity: Dict[str, int] = {}
    by_source_map: Dict[str, int] = {}
    daily_map: Dict[str, Dict[str, int]] = {}
    today_count = 0

    for item in index_items:
        cat = item.get("primary_category", "software")
        sev = item.get("severity", "INFO")
        src = item.get("source_name", "Unknown")
        day = (item.get("published_at") or "")[:10]

        by_category[cat] = by_category.get(cat, 0) + 1
        by_severity[sev] = by_severity.get(sev, 0) + 1
        by_source_map[src] = by_source_map.get(src, 0) + 1
        if day == today_prefix:
            today_count += 1
        if day:
            bucket = daily_map.setdefault(
                day, {"day": day, "total": 0, "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "INFO": 0}
            )
            bucket["total"] += 1
            bucket[sev] = bucket.get(sev, 0) + 1

    daily_series = [daily_map[k] for k in sorted(daily_map.keys())[-10:]]
    by_source = [{"name": k, "count": v} for k, v in sorted(by_source_map.items(), key=lambda kv: kv[1], reverse=True)]

    stats_payload = {
        "date": today_prefix,
        "today_count": today_count,
        "total_count": len(index_items),
        "by_category": by_category,
        "by_severity": by_severity,
        "daily_series": daily_series,
        "by_source": by_source,
        "last_crawl": {
            "status": "completed",
            "finished_at": now_utc.isoformat(),
            "articles_fetched": len(raw_articles),
            "is_running": False,
        },
    }
    (data_dir / "stats.json").write_text(
        json.dumps(stats_payload, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"Static bundle generated: {len(index_items)} articles -> {data_dir}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=str(ROOT_DIR / "services" / "frontend" / "public"))
    parser.add_argument("--existing-url", default="")
    args = parser.parse_args()
    asyncio.run(build_static_bundle(Path(args.out_dir), existing_base_url=args.existing_url))


if __name__ == "__main__":
    main()
