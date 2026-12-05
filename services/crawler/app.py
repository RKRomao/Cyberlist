import asyncio
import hashlib
import html
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import asyncpg
import feedparser
import httpx
import redis.asyncio as aioredis
import trafilatura
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from fastapi import BackgroundTasks, FastAPI

logging.basicConfig(level=logging.INFO, format="%(asctime)s [CRAWLER] %(levelname)s: %(message)s")
logger = logging.getLogger("crawler")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://cybernews:cybernews@postgres:5432/cybernews")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
CLASSIFIER_URL = os.getenv("CLASSIFIER_URL", "http://classifier:8001")
CRAWL_INTERVAL_SECONDS = int(os.getenv("CRAWL_INTERVAL_SECONDS", "900"))
MAX_ITEMS_PER_SOURCE = int(os.getenv("MAX_ITEMS_PER_SOURCE", "20"))

BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

SIMPLE_HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Accept": "application/json,application/xml,text/xml,text/html,*/*",
}

ALLOWED_TAGS = {
    "p", "h2", "h3", "h4", "ul", "ol", "li", "blockquote", "pre", "code",
    "strong", "b", "em", "i", "a", "img", "figure", "figcaption", "br",
}

pool: Optional[asyncpg.Pool] = None
redis_client: Optional[aioredis.Redis] = None
crawl_lock = asyncio.Lock()
crawl_state: Dict[str, Any] = {
    "is_running": False,
    "last_run_at": None,
    "last_status": "idle",
    "last_inserted": 0,
    "last_error": None,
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
    published_at TIMESTAMPTZ NOT NULL,
    crawled_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_articles_published_at ON articles (published_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_primary_category ON articles (primary_category);
CREATE INDEX IF NOT EXISTS idx_articles_source_name ON articles (source_name);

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


def url_hash(url: str) -> str:
    return hashlib.sha256(url.strip().encode("utf-8")).hexdigest()


def parse_dt(raw: Optional[str]) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    try:
        dt = date_parser.parse(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def sanitize_html(raw_html: str, base_url: str = "") -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")

    for bad in soup(["script", "style", "iframe", "noscript", "form", "button", "aside", "svg"]):
        bad.decompose()

    # Remove common promotional/related-post noise
    for div in soup.find_all(class_=re.compile(r"(related|share|social|newsletter|ad-|promo|author-box|yarpp)", re.I)):
        div.decompose()

    for tag in list(soup.find_all(True)):
        if tag.name not in ALLOWED_TAGS:
            tag.unwrap()
            continue

        attrs = dict(tag.attrs)
        tag.attrs = {}
        if tag.name == "a" and "href" in attrs:
            href = str(attrs["href"]).strip()
            if href.startswith(("http://", "https://", "/")):
                tag.attrs["href"] = urljoin(base_url, href) if base_url else href
                tag.attrs["target"] = "_blank"
                tag.attrs["rel"] = "noopener noreferrer"
        elif tag.name == "img":
            src = attrs.get("data-src") or attrs.get("data-lazy-src") or attrs.get("src") or ""
            src = str(src).strip()
            if src and not src.startswith("data:"):
                tag.attrs["src"] = urljoin(base_url, src) if base_url else src
                tag.attrs["alt"] = str(attrs.get("alt", ""))[:200]
                tag.attrs["loading"] = "lazy"
            else:
                tag.decompose()

    cleaned = str(soup)
    # Strip wrapper <html><body> added by lxml parser
    cleaned = re.sub(r"^<html><body>|</body></html>$", "", cleaned).strip()
    return cleaned


def html_to_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    text = soup.get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()


def make_summary(text: str, max_len: int = 240) -> str:
    clean = re.sub(r"\s+", " ", html.unescape(text or "")).strip()
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0]
    return f"{cut}..."


def extract_image_from_html(raw_html: str, base_url: str) -> str:
    if not raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    for prop in ["og:image", "twitter:image", "twitter:image:src"]:
        meta = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if meta and meta.get("content"):
            cand = urljoin(base_url, meta["content"].strip())
            if cand.startswith("http") and "logo" not in cand.lower() and "favicon" not in cand.lower():
                return cand

    # Look for first substantial image inside article or main
    container = soup.find("article") or soup.find("main") or soup
    for img in container.find_all("img"):
        src = img.get("data-src") or img.get("data-lazy-src") or img.get("src") or ""
        src = str(src).strip()
        if not src or src.startswith("data:"):
            continue
        low = src.lower()
        if any(skip in low for skip in ["pixel", "tracker", "1x1", "avatar", "icon", "badge", "logo-small"]):
            continue
        return urljoin(base_url, src)
    return ""


def extract_full_article(page_html: str, url: str) -> Dict[str, str]:
    soup = BeautifulSoup(page_html, "lxml")
    image_url = extract_image_from_html(page_html, url)

    # Site-specific high-precision selectors first
    selectors = [
        "div.articlebody",          # The Hacker News
        "div.td-post-content",      # Cyber Security News (tagDiv)
        "div.entry-content",        # WordPress / Krebs / SecurityWeek
        "div.article-content",
        "div.ArticleBase-Body",     # Dark Reading
        "article",
        "main",
    ]
    best_html = ""
    best_text = ""

    for sel in selectors:
        node = soup.select_one(sel)
        if node:
            candidate_html = sanitize_html(str(node), url)
            candidate_text = html_to_text(candidate_html)
            if len(candidate_text) > len(best_text):
                best_html = candidate_html
                best_text = candidate_text
            if len(best_text) > 700:
                break

    if len(best_text) < 400:
        extracted = trafilatura.extract(
            page_html,
            url=url,
            output_format="html",
            include_images=True,
            include_links=True,
        )
        if extracted:
            t_html = sanitize_html(extracted, url)
            t_text = html_to_text(t_html)
            if len(t_text) > len(best_text):
                best_html = t_html
                best_text = t_text

    return {"content_html": best_html, "content_text": best_text, "image_url": image_url}


async def classify_article(client: httpx.AsyncClient, article: Dict[str, Any]) -> Dict[str, Any]:
    payload = {
        "title": article["title"],
        "summary": article.get("summary", ""),
        "content": article.get("content_text", "")[:4000],
        "source_categories": article.get("source_categories", []),
    }
    try:
        resp = await client.post(f"{CLASSIFIER_URL}/classify", json=payload, timeout=8.0)
        if resp.status_code == 200:
            return resp.json()
    except Exception as exc:
        logger.warning("Classifier request failed (%s), using default fallback", exc)
    return {
        "primary_category": "software",
        "secondary_categories": [],
        "severity": "INFO",
        "cve_ids": [],
    }


async def fetch_cybersecuritynews_wp(client: httpx.AsyncClient) -> List[Dict[str, Any]]:
    """Primary source: https://cybersecuritynews.com via WP REST API with RSS fallback."""
    articles: List[Dict[str, Any]] = []
    wp_url = f"https://cybersecuritynews.com/wp-json/wp/v2/posts?per_page={MAX_ITEMS_PER_SOURCE}&_embed=1"
    try:
        resp = await client.get(wp_url, headers=SIMPLE_HEADERS, timeout=15.0)
        if resp.status_code == 200:
            posts = resp.json()
            for post in posts:
                link = post.get("link", "").strip()
                title = html.unescape(html_to_text(post.get("title", {}).get("rendered", "")))
                if not link or not title:
                    continue
                raw_content = post.get("content", {}).get("rendered", "")
                content_html = sanitize_html(raw_content, link)
                content_text = html_to_text(content_html)
                excerpt_text = html_to_text(post.get("excerpt", {}).get("rendered", ""))
                summary = make_summary(excerpt_text or content_text)

                image_url = ""
                embedded = post.get("_embedded", {})
                media = embedded.get("wp:featuredmedia", [])
                if media and isinstance(media, list):
                    image_url = media[0].get("source_url", "") or ""
                if not image_url:
                    image_url = extract_image_from_html(raw_content, link)

                author = ""
                authors = embedded.get("author", [])
                if authors and isinstance(authors, list):
                    author = authors[0].get("name", "")

                terms = embedded.get("wp:term", [])
                source_cats = []
                for group in terms:
                    if isinstance(group, list):
                        for t in group:
                            if isinstance(t, dict) and t.get("name"):
                                source_cats.append(t["name"])

                articles.append({
                    "url": link,
                    "title": title,
                    "summary": summary,
                    "content_html": content_html,
                    "content_text": content_text,
                    "image_url": image_url,
                    "source_name": "Cyber Security News",
                    "source_domain": "cybersecuritynews.com",
                    "author": author or "Cyber Security News",
                    "published_at": parse_dt(post.get("date_gmt") or post.get("date")),
                    "source_categories": source_cats,
                })
            if articles:
                logger.info("Fetched %d articles from cybersecuritynews.com WP-JSON", len(articles))
                return articles
    except Exception as exc:
        logger.warning("WP-JSON fetch failed for cybersecuritynews.com: %s", exc)

    # Fallback to RSS feed
    return await fetch_rss_source(
        client,
        source_name="Cyber Security News",
        source_domain="cybersecuritynews.com",
        feed_url="https://cybersecuritynews.com/feed/",
        headers=SIMPLE_HEADERS,
        scrape_full=True,
    )


async def fetch_rss_source(
    client: httpx.AsyncClient,
    source_name: str,
    source_domain: str,
    feed_url: str,
    headers: Optional[Dict[str, str]] = None,
    scrape_full: bool = True,
) -> List[Dict[str, Any]]:
    req_headers = headers or BROWSER_HEADERS
    try:
        resp = await client.get(feed_url, headers=req_headers, timeout=15.0, follow_redirects=True)
        if resp.status_code != 200:
            logger.warning("Feed %s returned HTTP %s", feed_url, resp.status_code)
            return []
        parsed = feedparser.parse(resp.text)
    except Exception as exc:
        logger.warning("Failed fetching RSS %s: %s", feed_url, exc)
        return []

    sem = asyncio.Semaphore(4)

    async def process_entry(entry: Any) -> Optional[Dict[str, Any]]:
        link = (entry.get("link") or "").strip()
        title = html.unescape(html_to_text(entry.get("title") or ""))
        if not link or not title:
            return None

        raw_content = ""
        if entry.get("content"):
            raw_content = entry["content"][0].get("value", "")
        desc = entry.get("summary") or entry.get("description") or ""

        image_url = ""
        # Check media:content / media:thumbnail / enclosures
        for mc in entry.get("media_content", []) or []:
            if mc.get("url"):
                image_url = mc["url"]
                break
        if not image_url:
            for mt in entry.get("media_thumbnail", []) or []:
                if mt.get("url"):
                    image_url = mt["url"]
                    break
        if not image_url:
            for enc in entry.get("enclosures", []) or []:
                href = enc.get("href") or enc.get("url")
                if href and "image" in (enc.get("type") or "image"):
                    image_url = href
                    break

        content_html = sanitize_html(raw_content or desc, link)
        content_text = html_to_text(content_html)
        if not image_url:
            image_url = extract_image_from_html(raw_content or desc, link)

        # If RSS only contains a short snippet, crawl the full article page
        if scrape_full and (len(content_text) < 700 or not image_url):
            async with sem:
                try:
                    art_resp = await client.get(link, headers=BROWSER_HEADERS, timeout=12.0, follow_redirects=True)
                    if art_resp.status_code == 200 and len(art_resp.text) > 1000:
                        extracted = extract_full_article(art_resp.text, link)
                        if len(extracted["content_text"]) > len(content_text):
                            content_html = extracted["content_html"]
                            content_text = extracted["content_text"]
                        if not image_url and extracted["image_url"]:
                            image_url = extracted["image_url"]
                except Exception:
                    pass

        if not content_html and content_text:
            content_html = f"<p>{html.escape(content_text)}</p>"

        summary = make_summary(html_to_text(desc) or content_text)
        author = entry.get("author") or source_name
        pub_raw = entry.get("published") or entry.get("updated") or ""
        source_cats = [t.get("term", "") for t in (entry.get("tags") or []) if t.get("term")]

        return {
            "url": link,
            "title": title,
            "summary": summary,
            "content_html": content_html,
            "content_text": content_text,
            "image_url": image_url,
            "source_name": source_name,
            "source_domain": source_domain,
            "author": author[:170],
            "published_at": parse_dt(pub_raw),
            "source_categories": source_cats,
        }

    entries = (parsed.entries or [])[:MAX_ITEMS_PER_SOURCE]
    results = await asyncio.gather(*(process_entry(e) for e in entries))
    items = [r for r in results if r is not None]
    logger.info("Fetched %d articles from %s", len(items), source_name)
    return items


RSS_SOURCES = [
    ("The Hacker News", "thehackernews.com", "https://feeds.feedburner.com/TheHackersNews", BROWSER_HEADERS, True),
    ("Krebs on Security", "krebsonsecurity.com", "https://krebsonsecurity.com/feed/", BROWSER_HEADERS, False),
    ("Dark Reading", "darkreading.com", "https://www.darkreading.com/rss.xml", BROWSER_HEADERS, True),
    ("SecurityWeek", "securityweek.com", "https://www.securityweek.com/feed/", BROWSER_HEADERS, True),
    ("Schneier on Security", "schneier.com", "https://www.schneier.com/feed/atom/", BROWSER_HEADERS, False),
    ("CISA Advisories", "cisa.gov", "https://www.cisa.gov/cybersecurity-advisories/all.xml", BROWSER_HEADERS, False),
]


async def run_crawl_cycle() -> Dict[str, Any]:
    if crawl_lock.locked():
        return {"status": "already_running"}

    async with crawl_lock:
        assert pool is not None
        crawl_state["is_running"] = True
        crawl_state["last_error"] = None
        run_id = await pool.fetchval(
            "INSERT INTO crawl_runs (status) VALUES ('running') RETURNING id"
        )
        fetched_count = 0
        upserted_count = 0

        try:
            async with httpx.AsyncClient(follow_redirects=True) as client:
                tasks = [fetch_cybersecuritynews_wp(client)]
                for name, domain, feed_url, hdrs, scrape_full in RSS_SOURCES:
                    tasks.append(fetch_rss_source(client, name, domain, feed_url, hdrs, scrape_full))

                source_batches = await asyncio.gather(*tasks, return_exceptions=True)
                all_articles: List[Dict[str, Any]] = []
                for batch in source_batches:
                    if isinstance(batch, list):
                        all_articles.extend(batch)
                    else:
                        logger.error("Source crawl error: %s", batch)

                fetched_count = len(all_articles)
                if all_articles:
                    # Classify articles concurrently
                    sem = asyncio.Semaphore(10)

                    async def classify_with_sem(art: Dict[str, Any]):
                        async with sem:
                            cls = await classify_article(client, art)
                            return art, cls

                    classified = await asyncio.gather(*(classify_with_sem(a) for a in all_articles))

                    async with pool.acquire() as conn:
                        for art, cls in classified:
                            uhash = url_hash(art["url"])
                            await conn.execute(
                                """
                                INSERT INTO articles (
                                    url_hash, url, title, summary, content_html, content_text,
                                    image_url, source_name, source_domain, author,
                                    primary_category, secondary_categories, severity, cve_ids, published_at
                                )
                                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, $14, $15)
                                ON CONFLICT (url_hash) DO UPDATE SET
                                    summary = CASE WHEN LENGTH(EXCLUDED.summary) > LENGTH(articles.summary) THEN EXCLUDED.summary ELSE articles.summary END,
                                    content_html = CASE WHEN LENGTH(EXCLUDED.content_html) > LENGTH(articles.content_html) THEN EXCLUDED.content_html ELSE articles.content_html END,
                                    content_text = CASE WHEN LENGTH(EXCLUDED.content_text) > LENGTH(articles.content_text) THEN EXCLUDED.content_text ELSE articles.content_text END,
                                    image_url = CASE WHEN articles.image_url = '' AND EXCLUDED.image_url <> '' THEN EXCLUDED.image_url ELSE articles.image_url END,
                                    primary_category = EXCLUDED.primary_category,
                                    secondary_categories = EXCLUDED.secondary_categories,
                                    severity = EXCLUDED.severity,
                                    cve_ids = EXCLUDED.cve_ids
                                """,
                                uhash,
                                art["url"],
                                art["title"],
                                art["summary"],
                                art["content_html"],
                                art["content_text"],
                                art["image_url"],
                                art["source_name"],
                                art["source_domain"],
                                art["author"],
                                cls["primary_category"],
                                cls.get("secondary_categories", []),
                                cls.get("severity", "INFO"),
                                cls.get("cve_ids", []),
                                art["published_at"],
                            )
                            upserted_count += 1

            if redis_client:
                try:
                    keys = await redis_client.keys("cybernews:*")
                    if keys:
                        await redis_client.delete(*keys)
                except Exception:
                    pass

            await pool.execute(
                """
                UPDATE crawl_runs
                SET finished_at = NOW(), status = 'completed', articles_fetched = $2, articles_inserted = $3
                WHERE id = $1
                """,
                run_id,
                fetched_count,
                upserted_count,
            )
            crawl_state.update({
                "is_running": False,
                "last_run_at": datetime.now(timezone.utc).isoformat(),
                "last_status": "completed",
                "last_inserted": upserted_count,
                "last_error": None,
            })
            logger.info("Crawl cycle completed: fetched=%d, upserted=%d", fetched_count, upserted_count)
            return {"status": "completed", "fetched": fetched_count, "upserted": upserted_count}
        except Exception as exc:
            logger.exception("Crawl cycle failed: %s", exc)
            await pool.execute(
                "UPDATE crawl_runs SET finished_at = NOW(), status = 'failed', error_message = $2 WHERE id = $1",
                run_id,
                str(exc),
            )
            crawl_state.update({
                "is_running": False,
                "last_run_at": datetime.now(timezone.utc).isoformat(),
                "last_status": "failed",
                "last_error": str(exc),
            })
            return {"status": "failed", "error": str(exc)}


async def scheduler_loop():
    await asyncio.sleep(3)
    while True:
        await run_crawl_cycle()
        await asyncio.sleep(CRAWL_INTERVAL_SECONDS)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pool, redis_client
    for attempt in range(20):
        try:
            pool = await asyncpg.create_pool(DATABASE_URL, min_size=1, max_size=5)
            await pool.execute(SCHEMA_SQL)
            break
        except Exception as exc:
            logger.warning("Waiting for PostgreSQL (%d/20): %s", attempt + 1, exc)
            await asyncio.sleep(2)
    else:
        raise RuntimeError("Could not connect to PostgreSQL")

    try:
        redis_client = aioredis.from_url(REDIS_URL, decode_responses=True)
    except Exception:
        redis_client = None

    sched_task = asyncio.create_task(scheduler_loop())
    yield
    sched_task.cancel()
    if redis_client:
        await redis_client.aclose()
    if pool:
        await pool.close()


app = FastAPI(title="CyberNews Crawler Service", version="1.0.0", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "crawler", "is_running": crawl_state["is_running"]}


@app.get("/status")
async def status():
    return crawl_state


@app.post("/crawl")
async def trigger_crawl(background_tasks: BackgroundTasks):
    if crawl_state["is_running"]:
        return {"accepted": False, "message": "Crawl already in progress", "state": crawl_state}
    background_tasks.add_task(run_crawl_cycle)
    return {"accepted": True, "message": "Crawl started"}
