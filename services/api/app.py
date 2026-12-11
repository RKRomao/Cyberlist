import asyncio
import hashlib
import html
import json
import logging
import math
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import asyncpg
import httpx
import redis.asyncio as aioredis
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

logging.basicConfig(level=logging.INFO, format="%(asctime)s [API] %(levelname)s: %(message)s")
logger = logging.getLogger("api")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://cybernews:cybernews@postgres:5432/cybernews")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
CRAWLER_URL = os.getenv("CRAWLER_URL", "http://crawler:8002")

CATEGORY_META = {
    "frontend": {"label": "Frontend", "color": "#38bdf8", "tag": "CLIENT / DOM / UI"},
    "backend": {"label": "Backend", "color": "#a855f7", "tag": "API / SERVER / DB"},
    "hardware": {"label": "Hardware", "color": "#f59e0b", "tag": "SILICON / FIRMWARE"},
    "software": {"label": "Software", "color": "#10b981", "tag": "OS / APPS / PKG"},
    "cloud": {"label": "Cloud & DevSecOps", "color": "#06b6d4", "tag": "K8S / CLOUD / CI"},
    "network": {"label": "Rede & Infra", "color": "#6366f1", "tag": "NET / VPN / DNS"},
    "malware": {"label": "Malware & Ameaças", "color": "#ef4444", "tag": "APT / RANSOMWARE"},
    "ai_crypto": {"label": "IA & Criptografia", "color": "#ec4899", "tag": "AI / PQC / CRYPTO"},
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS articles (
    id SERIAL PRIMARY KEY,
    url_hash VARCHAR(64) UNIQUE NOT NULL,
    url TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    content_html TEXT NOT NULL DEFAULT '',
    content_text TEXT NOT NULL DEFAULT '',
    image_url TEXT NOT NULL DEFAULT '',
    source_name VARCHAR(120) NOT NULL,
    source_domain VARCHAR(120) NOT NULL,
    author VARCHAR(180) NOT NULL DEFAULT '',
    primary_category VARCHAR(40) NOT NULL DEFAULT 'software',
    secondary_categories TEXT[] NOT NULL DEFAULT '{}',
    severity VARCHAR(20) NOT NULL DEFAULT 'INFO',
    cve_ids TEXT[] NOT NULL DEFAULT '{}',
    cross_refs JSONB NOT NULL DEFAULT '[]'::jsonb,
    cross_ref_count INTEGER NOT NULL DEFAULT 0,
    cluster_id BIGINT,
    is_duplicate BOOLEAN NOT NULL DEFAULT FALSE,
    published_at TIMESTAMPTZ NOT NULL,
    crawled_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
ALTER TABLE articles ADD COLUMN IF NOT EXISTS cross_refs JSONB NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE articles ADD COLUMN IF NOT EXISTS cross_ref_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE articles ADD COLUMN IF NOT EXISTS cluster_id BIGINT;
ALTER TABLE articles ADD COLUMN IF NOT EXISTS is_duplicate BOOLEAN NOT NULL DEFAULT FALSE;
CREATE TABLE IF NOT EXISTS crawl_runs (
    id SERIAL PRIMARY KEY,
    started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at TIMESTAMPTZ,
    status VARCHAR(32) NOT NULL DEFAULT 'running',
    articles_fetched INTEGER NOT NULL DEFAULT 0,
    articles_inserted INTEGER NOT NULL DEFAULT 0,
    error_message TEXT
);
"""

pool: Optional[asyncpg.Pool] = None
redis_client: Optional[aioredis.Redis] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool, redis_client
    for attempt in range(20):
        try:
            pool = await asyncpg.create_pool(DATABASE_URL, min_size=2, max_size=10)
            await pool.execute(SCHEMA_SQL)
            break
        except Exception as exc:
            logger.warning("Waiting for PostgreSQL (%d/20): %s", attempt + 1, exc)
            await asyncio.sleep(2)
    else:
        raise RuntimeError("Could not connect to PostgreSQL")

    try:
        redis_client = aioredis.from_url(REDIS_URL, decode_responses=False)
    except Exception:
        redis_client = None

    yield
    if redis_client:
        await redis_client.aclose()
    if pool:
        await pool.close()


app = FastAPI(title="CyberNews API Gateway", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def build_fallback_svg(category: str, title: str = "", source: str = "CYBERSEC FEED", severity: str = "INFO") -> bytes:
    meta = CATEGORY_META.get(category, CATEGORY_META["software"])
    accent = meta["color"]
    label = meta["label"].upper()
    tag = meta["tag"]
    safe_source = html.escape((source or "CYBERSEC FEED").upper()[:28])
    safe_title = html.escape((title or "Security Intelligence Briefing")[:72])
    sev_color = {
        "CRITICAL": "#ef4444",
        "HIGH": "#f97316",
        "MEDIUM": "#eab308",
        "INFO": accent,
    }.get(severity, accent)

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 800 450" width="800" height="450">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#050507"/>
      <stop offset="100%" stop-color="#0d0d12"/>
    </linearGradient>
    <radialGradient id="glow" cx="80%" cy="20%" r="60%">
      <stop offset="0%" stop-color="{accent}" stop-opacity="0.24"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0"/>
    </radialGradient>
    <pattern id="grid" width="36" height="36" patternUnits="userSpaceOnUse">
      <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#18181b" stroke-width="1"/>
    </pattern>
  </defs>
  <rect width="800" height="450" fill="url(#bg)"/>
  <rect width="800" height="450" fill="url(#grid)"/>
  <rect width="800" height="450" fill="url(#glow)"/>
  <circle cx="670" cy="110" r="110" fill="none" stroke="{accent}" stroke-opacity="0.22" stroke-width="1.5"/>
  <circle cx="670" cy="110" r="70" fill="none" stroke="{accent}" stroke-opacity="0.35" stroke-width="1" stroke-dasharray="6 6"/>
  <path d="M670 68 L704 84 V112 C704 134 689 152 670 158 C651 152 636 134 636 112 V84 Z" fill="none" stroke="{accent}" stroke-width="2.5"/>
  <rect x="48" y="48" width="14" height="14" rx="3" fill="{sev_color}"/>
  <text x="74" y="60" fill="#a1a1aa" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="14" letter-spacing="2">{safe_source}</text>
  <text x="48" y="210" fill="{accent}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="16" font-weight="700" letter-spacing="3">{html.escape(label)} // {html.escape(tag)}</text>
  <text x="48" y="255" fill="#f4f4f5" font-family="system-ui, -apple-system, sans-serif" font-size="24" font-weight="600">{safe_title[:42]}</text>
  <text x="48" y="290" fill="#d4d4d8" font-family="system-ui, -apple-system, sans-serif" font-size="22" font-weight="500">{safe_title[42:84]}</text>
  <line x1="48" y1="378" x2="752" y2="378" stroke="#27272a" stroke-width="1"/>
  <text x="48" y="408" fill="#71717a" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="13">ZERO-TRUST INTEL // VERIFIED FEED</text>
</svg>"""
    return svg.encode("utf-8")


def serialize_article_row(row: asyncpg.Record, include_body: bool = False) -> Dict[str, Any]:
    text_len = len(row["content_text"] or "")
    words = max(1, len((row["content_text"] or row["summary"] or "").split()))
    reading_mins = max(1, math.ceil(words / 220))
    cat = row["primary_category"]
    raw_xref = row["cross_refs"] if "cross_refs" in row else []
    if isinstance(raw_xref, str):
        try:
            cross_refs = json.loads(raw_xref)
        except Exception:
            cross_refs = []
    elif isinstance(raw_xref, list):
        cross_refs = raw_xref
    else:
        cross_refs = []

    data = {
        "id": row["id"],
        "url": row["url"],
        "title": row["title"],
        "summary": row["summary"],
        "image_url": f"/api/image?id={row['id']}&cat={cat}",
        "original_image_url": row["image_url"],
        "source_name": row["source_name"],
        "source_domain": row["source_domain"],
        "author": row["author"],
        "primary_category": cat,
        "secondary_categories": list(row["secondary_categories"] or []),
        "severity": row["severity"],
        "cve_ids": list(row["cve_ids"] or []),
        "cross_refs": cross_refs,
        "cross_ref_count": row["cross_ref_count"] if "cross_ref_count" in row else len(cross_refs),
        "cluster_id": row["cluster_id"] if "cluster_id" in row else row["id"],
        "is_duplicate": bool(row["is_duplicate"]) if "is_duplicate" in row else False,
        "published_at": row["published_at"].isoformat(),
        "crawled_at": row["crawled_at"].isoformat(),
        "reading_time_minutes": reading_mins,
        "has_full_content": text_len > 250,
    }
    if include_body:
        data["content_html"] = row["content_html"]
        data["content_text"] = row["content_text"]
    return data


@app.get("/api/health")
async def health():
    assert pool is not None
    await pool.fetchval("SELECT 1")
    return {"status": "ok", "service": "api"}


@app.get("/api/categories")
async def get_categories():
    return [
        {"id": k, "label": v["label"], "color": v["color"], "tag": v["tag"]}
        for k, v in CATEGORY_META.items()
    ]


@app.get("/api/articles")
async def list_articles(
    category: Optional[str] = Query(None),
    source: Optional[str] = Query(None),
    severity: Optional[str] = Query(None),
    q: Optional[str] = Query(None),
    today_only: bool = Query(False),
    cross_only: bool = Query(False),
    dedup: bool = Query(True),
    tz_offset_minutes: int = Query(0, ge=-720, le=840),
    limit: int = Query(18, ge=1, le=200),
    offset: int = Query(0, ge=0),
):
    assert pool is not None
    conditions = ["1=1"]
    params: List[Any] = []

    if dedup and (not source or source == "all"):
        conditions.append("NOT is_duplicate")

    if category and category != "all":
        params.append(category)
        p_idx = len(params)
        conditions.append(f"(primary_category = ${p_idx} OR ${p_idx} = ANY(secondary_categories))")

    if source and source != "all":
        params.append(source)
        conditions.append(f"source_name = ${len(params)}")

    if severity and severity.lower() != "all":
        params.append(severity.upper())
        conditions.append(f"severity = ${len(params)}")

    if cross_only:
        conditions.append("cross_ref_count > 0")

    if q and q.strip():
        params.append(f"%{q.strip()}%")
        p_idx = len(params)
        conditions.append(f"(title ILIKE ${p_idx} OR summary ILIKE ${p_idx} OR array_to_string(cve_ids, ' ') ILIKE ${p_idx})")

    if today_only:
        offset_delta = timedelta(minutes=tz_offset_minutes)
        now_local = datetime.now(timezone.utc) + offset_delta
        start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
        start_utc = start_local - offset_delta
        params.append(start_utc)
        conditions.append(f"published_at >= ${len(params)}")

    where_clause = " AND ".join(conditions)

    count_sql = f"SELECT COUNT(*) FROM articles WHERE {where_clause}"
    total = await pool.fetchval(count_sql, *params)

    query_params = list(params) + [limit, offset]
    rows = await pool.fetch(
        f"""
        SELECT id, url, title, summary, content_text, image_url, source_name, source_domain,
               author, primary_category, secondary_categories, severity, cve_ids,
               cross_refs, cross_ref_count, cluster_id, is_duplicate, published_at, crawled_at
        FROM articles
        WHERE {where_clause}
        ORDER BY published_at DESC, id DESC
        LIMIT ${len(params) + 1} OFFSET ${len(params) + 2}
        """,
        *query_params,
    )

    items = [serialize_article_row(r, include_body=False) for r in rows]
    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": (offset + len(items)) < total,
    }


@app.get("/api/articles/{article_id}")
async def get_article(article_id: int):
    assert pool is not None
    row = await pool.fetchrow(
        """
        SELECT id, url, title, summary, content_html, content_text, image_url,
               source_name, source_domain, author, primary_category, secondary_categories,
               severity, cve_ids, cross_refs, cross_ref_count, cluster_id, is_duplicate, published_at, crawled_at
        FROM articles
        WHERE id = $1
        """,
        article_id,
    )
    if not row:
        raise HTTPException(status_code=404, detail="Artigo não encontrado")
    return serialize_article_row(row, include_body=True)


@app.get("/api/stats/daily")
async def get_daily_stats(
    tz_offset_minutes: int = Query(0, ge=-720, le=840),
    dedup: bool = Query(True),
):
    assert pool is not None
    offset_delta = timedelta(minutes=tz_offset_minutes)
    now_local = datetime.now(timezone.utc) + offset_delta
    start_local = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    start_utc = start_local - offset_delta
    dedup_clause = "NOT is_duplicate" if dedup else "TRUE"

    today_count = await pool.fetchval(
        f"SELECT COUNT(*) FROM articles WHERE published_at >= $1 AND {dedup_clause}",
        start_utc,
    )
    crawled_today_count = await pool.fetchval(
        f"SELECT COUNT(*) FROM articles WHERE crawled_at >= $1 AND {dedup_clause}",
        start_utc,
    )
    total_count = await pool.fetchval(f"SELECT COUNT(*) FROM articles WHERE {dedup_clause}")
    cross_referenced_count = await pool.fetchval(
        f"SELECT COUNT(*) FROM articles WHERE cross_ref_count > 0 AND {dedup_clause}"
    )

    cat_rows = await pool.fetch(
        f"""
        SELECT primary_category, COUNT(*)::int AS cnt
        FROM articles
        WHERE {dedup_clause}
        GROUP BY primary_category
        """
    )
    today_cat_rows = await pool.fetch(
        f"""
        SELECT primary_category, COUNT(*)::int AS cnt
        FROM articles
        WHERE published_at >= $1 AND {dedup_clause}
        GROUP BY primary_category
        """,
        start_utc,
    )
    src_rows = await pool.fetch(
        """
        SELECT source_name, COUNT(*)::int AS cnt
        FROM articles
        GROUP BY source_name
        ORDER BY cnt DESC
        """
    )
    sev_rows = await pool.fetch(
        f"""
        SELECT severity, COUNT(*)::int AS cnt
        FROM articles
        WHERE {dedup_clause}
        GROUP BY severity
        """
    )
    today_sev_rows = await pool.fetch(
        f"""
        SELECT severity, COUNT(*)::int AS cnt
        FROM articles
        WHERE published_at >= $1 AND {dedup_clause}
        GROUP BY severity
        """,
        start_utc,
    )
    daily_rows = await pool.fetch(
        f"""
        SELECT
            TO_CHAR((published_at + ($1 * INTERVAL '1 minute'))::date, 'YYYY-MM-DD') AS day,
            COUNT(*)::int AS total,
            COUNT(*) FILTER (WHERE severity = 'CRITICAL')::int AS critical,
            COUNT(*) FILTER (WHERE severity = 'HIGH')::int AS high,
            COUNT(*) FILTER (WHERE severity = 'MEDIUM')::int AS medium,
            COUNT(*) FILTER (WHERE severity = 'INFO')::int AS info
        FROM articles
        WHERE {dedup_clause}
        GROUP BY day
        ORDER BY day ASC
        """,
        tz_offset_minutes,
    )
    last_crawl = await pool.fetchrow(
        """
        SELECT id, started_at, finished_at, status, articles_fetched, articles_inserted
        FROM crawl_runs
        ORDER BY id DESC
        LIMIT 1
        """
    )

    crawler_live = {}
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"{CRAWLER_URL}/status", timeout=2.5)
            if r.status_code == 200:
                crawler_live = r.json()
    except Exception:
        pass

    return {
        "date": start_local.strftime("%Y-%m-%d"),
        "today_count": today_count,
        "crawled_today_count": crawled_today_count,
        "total_count": total_count,
        "cross_referenced_count": cross_referenced_count,
        "by_category": {r["primary_category"]: r["cnt"] for r in cat_rows},
        "today_by_category": {r["primary_category"]: r["cnt"] for r in today_cat_rows},
        "by_severity": {r["severity"]: r["cnt"] for r in sev_rows},
        "today_by_severity": {r["severity"]: r["cnt"] for r in today_sev_rows},
        "daily_series": [
            {
                "day": r["day"],
                "total": r["total"],
                "CRITICAL": r["critical"],
                "HIGH": r["high"],
                "MEDIUM": r["medium"],
                "INFO": r["info"],
            }
            for r in daily_rows
        ],
        "by_source": [{"name": r["source_name"], "count": r["cnt"]} for r in src_rows],
        "last_crawl": {
            "status": last_crawl["status"] if last_crawl else "idle",
            "finished_at": last_crawl["finished_at"].isoformat() if last_crawl and last_crawl["finished_at"] else None,
            "articles_fetched": last_crawl["articles_fetched"] if last_crawl else 0,
            "is_running": crawler_live.get("is_running", False),
        },
    }


@app.post("/api/crawl")
async def trigger_crawl():
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(f"{CRAWLER_URL}/crawl", timeout=5.0)
            return resp.json()
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Crawler indisponível: {exc}")


@app.get("/api/image")
async def get_article_image(
    id: Optional[int] = Query(None),
    cat: str = Query("software"),
):
    """Guarantees every article gets an image: proxies remote image with Redis cache or renders SVG artwork."""
    assert pool is not None
    image_url = ""
    title = ""
    source = ""
    severity = "INFO"

    if id is not None:
        row = await pool.fetchrow(
            "SELECT image_url, primary_category, title, source_name, severity FROM articles WHERE id = $1",
            id,
        )
        if row:
            image_url = row["image_url"] or ""
            cat = row["primary_category"] or cat
            title = row["title"] or ""
            source = row["source_name"] or ""
            severity = row["severity"] or "INFO"

    if image_url and image_url.startswith(("http://", "https://")):
        cache_key = f"cybernews:img:{hashlib.sha256(image_url.encode()).hexdigest()}"
        if redis_client:
            try:
                cached = await redis_client.get(cache_key)
                if cached:
                    sep = cached.find(b"\n")
                    if sep != -1:
                        ctype = cached[:sep].decode("ascii", "ignore")
                        body = cached[sep + 1:]
                        return Response(
                            content=body,
                            media_type=ctype,
                            headers={"Cache-Control": "public, max-age=86400"},
                        )
            except Exception:
                pass

        try:
            async with httpx.AsyncClient(follow_redirects=True) as client:
                resp = await client.get(
                    image_url,
                    headers={
                        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36",
                        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                    },
                    timeout=8.0,
                )
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if resp.status_code == 200 and ctype.startswith("image/") and len(resp.content) > 500:
                    if redis_client and len(resp.content) < 2_000_000:
                        try:
                            payload = ctype.encode("ascii") + b"\n" + resp.content
                            await redis_client.set(cache_key, payload, ex=21600)
                        except Exception:
                            pass
                    return Response(
                        content=resp.content,
                        media_type=ctype,
                        headers={"Cache-Control": "public, max-age=86400"},
                    )
        except Exception:
            pass

    svg_bytes = build_fallback_svg(cat, title=title, source=source, severity=severity)
    return Response(
        content=svg_bytes,
        media_type="image/svg+xml",
        headers={"Cache-Control": "public, max-age=3600"},
    )
