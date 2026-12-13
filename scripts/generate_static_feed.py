#!/usr/bin/env python3
"""
Static feed + JSON database generator for GitHub Pages deployment.
Maintains a persistent JSON database at database/news_db.json containing full
historical cybersecurity articles since 2026-10-01 with cross-source references.
Outputs static web bundle to <out_dir>/data/:
  - articles.json         (list metadata + cross_refs)
  - articles/<id>.json    (full article HTML/text + cross_refs)
  - stats.json            (daily counters, severity breakdown, full daily series)
  - fallback-<cat>.svg    (dark SVG fallback artwork per category)
"""
import argparse
import asyncio
import hashlib
import importlib.util
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR / "services" / "crawler"))


def load_module(name: str, file_path: Path):
    spec = importlib.util.spec_from_file_location(name, str(file_path))
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


classifier_mod = load_module("classifier_app", ROOT_DIR / "services" / "classifier" / "app.py")
crawler_mod = load_module("crawler_app", ROOT_DIR / "services" / "crawler" / "app.py")
cross_ref_mod = load_module("cross_ref", ROOT_DIR / "services" / "crawler" / "cross_ref.py")
api_mod = load_module("api_app", ROOT_DIR / "services" / "api" / "app.py")


def stable_int_id(url: str) -> int:
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
    return int(digest[:12], 16)


def load_json_database(db_path: Path) -> Dict[str, Dict[str, Any]]:
    if not db_path.exists():
        return {}
    try:
        raw = json.loads(db_path.read_text(encoding="utf-8"))
        items = raw.get("articles", raw) if isinstance(raw, dict) else raw
        if isinstance(items, list):
            return {item["url"]: item for item in items if isinstance(item, dict) and item.get("url")}
    except Exception as exc:
        print(f"[WARN] Could not load JSON DB {db_path}: {exc}", file=sys.stderr)
    return {}


def save_json_database(db_path: Path, items: List[Dict[str, Any]]):
    db_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 2,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "since": crawler_mod.BACKFILL_SINCE,
        "total_articles": len(items),
        "articles": items,
    }
    db_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    size_mb = db_path.stat().st_size / (1024 * 1024)
    print(f"JSON database saved: {len(items)} articles ({size_mb:.2f} MB) -> {db_path}")


async def build_static_bundle(
    out_dir: Path,
    db_path: Path,
    existing_base_url: str = "",
    force_backfill: bool = False,
    max_archive: Optional[int] = None,
):
    data_dir = out_dir / "data"
    articles_dir = data_dir / "articles"
    articles_dir.mkdir(parents=True, exist_ok=True)

    # Generate guaranteed category fallback SVGs
    for cat_id in api_mod.CATEGORY_META.keys():
        svg = api_mod.build_fallback_svg(cat_id, title="CyberSec Feed", source="CYBERSEC.FEED", severity="INFO")
        (data_dir / f"fallback-{cat_id}.svg").write_bytes(svg)

    by_url = {
        url: item for url, item in load_json_database(db_path).items()
        if not crawler_mod.is_sponsored_article(item)
    }
    has_october = any((it.get("published_at") or "").startswith("2026-10-") for it in by_url.values())
    do_backfill = force_backfill or len(by_url) < 250 or not has_october

    print(f"Crawling sources (backfill={do_backfill}, existing_db={len(by_url)})...")
    raw_articles = await crawler_mod.gather_all_sources(backfill=do_backfill)

    for art in raw_articles:
        if crawler_mod.is_sponsored_article(art):
            continue
        url = art["url"].strip()
        existing = by_url.get(url)
        # Re-use existing if we already have fuller content
        if existing and len(existing.get("content_text", "")) >= len(art.get("content_text", "")) and len(existing.get("content_text", "")) > 200:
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
        pub_iso = pub_dt.astimezone(timezone.utc).isoformat() if isinstance(pub_dt, datetime) else str(pub_dt)

        aid = stable_int_id(url)
        cat = cls.primary_category
        fallback_rel = f"data/fallback-{cat}.svg"
        img_url = art.get("image_url") or (existing.get("image_url") if existing else "") or fallback_rel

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

    # Optional merge from live Pages URL if local DB had gaps
    if existing_base_url and len(by_url) < 50:
        try:
            async with httpx.AsyncClient(follow_redirects=True) as client:
                r = await client.get(f"{existing_base_url.rstrip('/')}/data/articles.json", timeout=10.0)
                if r.status_code == 200:
                    for old in r.json():
                        if isinstance(old, dict) and old.get("url") and old["url"] not in by_url:
                            by_url[old["url"]] = old
        except Exception:
            pass

    sorted_items = sorted(by_url.values(), key=lambda x: x.get("published_at", ""), reverse=True)
    if max_archive and max_archive > 0:
        sorted_items = sorted_items[:max_archive]

    # Compute cross-source references and story clusters across ALL saved articles
    xref_map, cluster_map = cross_ref_mod.analyze_articles(sorted_items, key_field="id", max_refs=8)
    for item in sorted_items:
        refs = xref_map.get(item["id"], [])
        cl_info = cluster_map.get(item["id"], {})
        item["cross_refs"] = refs
        item["cross_ref_count"] = len(refs)
        item["cluster_id"] = cl_info.get("cluster_id", item["id"])
        item["is_duplicate"] = bool(cl_info.get("is_duplicate", False))

    # Persist the full JSON database
    save_json_database(db_path, sorted_items)

    # Write static frontend JSON files
    index_items = []
    for item in sorted_items:
        aid = item["id"]
        full_payload = dict(item)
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

    now_utc = datetime.now(timezone.utc)
    today_prefix = now_utc.strftime("%Y-%m-%d")
    by_category: Dict[str, int] = {}
    by_severity: Dict[str, int] = {}
    by_source_map: Dict[str, int] = {}
    daily_map: Dict[str, Dict[str, int]] = {}
    today_count = 0
    cross_referenced_count = 0

    for item in index_items:
        src = item.get("source_name", "Unknown")
        by_source_map[src] = by_source_map.get(src, 0) + 1
        if item.get("is_duplicate"):
            continue
        cat = item.get("primary_category", "software")
        sev = item.get("severity", "INFO")
        day = (item.get("published_at") or "")[:10]

        by_category[cat] = by_category.get(cat, 0) + 1
        by_severity[sev] = by_severity.get(sev, 0) + 1
        if item.get("cross_ref_count", 0) > 0:
            cross_referenced_count += 1
        if day == today_prefix:
            today_count += 1
        if day:
            bucket = daily_map.setdefault(
                day, {"day": day, "total": 0, "CRITICAL": 0, "HIGH": 0, "MEDIUM": 0, "INFO": 0}
            )
            bucket["total"] += 1
            bucket[sev] = bucket.get(sev, 0) + 1

    daily_series = [daily_map[k] for k in sorted(daily_map.keys())]
    by_source = [{"name": k, "count": v} for k, v in sorted(by_source_map.items(), key=lambda kv: kv[1], reverse=True)]

    unique_count = sum(1 for item in index_items if not item.get("is_duplicate"))
    stats_payload = {
        "date": today_prefix,
        "today_count": today_count,
        "total_count": unique_count,
        "cross_referenced_count": cross_referenced_count,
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
    print(f"Static bundle generated: {len(index_items)} articles ({cross_referenced_count} cross-referenced) -> {data_dir}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out-dir", default=str(ROOT_DIR / "services" / "frontend" / "public"))
    parser.add_argument("--db-path", default=str(ROOT_DIR / "database" / "news_db.json"))
    parser.add_argument("--existing-url", default="")
    parser.add_argument("--backfill", action="store_true")
    args = parser.parse_args()
    asyncio.run(
        build_static_bundle(
            Path(args.out_dir),
            Path(args.db_path),
            existing_base_url=args.existing_url,
            force_backfill=args.backfill,
        )
    )


if __name__ == "__main__":
    main()
