import asyncio
import hashlib
import html
import json
import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

import asyncpg
import feedparser
import httpx
import redis.asyncio as aioredis
import trafilatura
from bs4 import BeautifulSoup
from dateutil import parser as date_parser
from fastapi import BackgroundTasks, FastAPI, Query

from cross_ref import analyze_articles

logging.basicConfig(level=logging.INFO, format="%(asctime)s [CRAWLER] %(levelname)s: %(message)s")
logger = logging.getLogger("crawler")

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql://cybernews:cybernews@postgres:5432/cybernews")
REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")
CLASSIFIER_URL = os.getenv("CLASSIFIER_URL", "http://classifier:8001")
CRAWL_INTERVAL_SECONDS = int(os.getenv("CRAWL_INTERVAL_SECONDS", "900"))
MAX_ITEMS_PER_SOURCE = int(os.getenv("MAX_ITEMS_PER_SOURCE", "25"))
BACKFILL_SINCE = os.getenv("BACKFILL_SINCE", "2026-10-01T00:00:00Z")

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

CREATE INDEX IF NOT EXISTS idx_articles_published_at ON articles (published_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_primary_category ON articles (primary_category);
CREATE INDEX IF NOT EXISTS idx_articles_source_name ON articles (source_name);
CREATE INDEX IF NOT EXISTS idx_articles_cross_ref_count ON articles (cross_ref_count DESC);
CREATE INDEX IF NOT EXISTS idx_articles_is_duplicate ON articles (is_duplicate);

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
    if not raw_html or "<" not in raw_html:
        return f"<p>{html.escape(raw_html or '')}</p>" if raw_html else ""
    soup = BeautifulSoup(raw_html, "lxml")

    for bad in soup(["script", "style", "iframe", "noscript", "form", "button", "aside", "svg"]):
        bad.decompose()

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
    cleaned = re.sub(r"^<html><body>|</body></html>$", "", cleaned).strip()
    return cleaned


def html_to_text(raw_html: str) -> str:
    if not raw_html:
        return ""
    if "<" not in raw_html:
        return re.sub(r"\s+", " ", raw_html).strip()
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
    if not raw_html or "<" not in raw_html:
        return ""
    soup = BeautifulSoup(raw_html, "lxml")
    for prop in ["og:image", "twitter:image", "twitter:image:src"]:
        meta = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        if meta and meta.get("content"):
            cand = urljoin(base_url, meta["content"].strip())
            if cand.startswith("http") and "logo" not in cand.lower() and "favicon" not in cand.lower():
                return cand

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

    selectors = [
        "div.articlebody",
        "div.td-post-content",
        "div.entry-content",
        "div.article-content",
        "div.ArticleBase-Body",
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


async def fetch_wp_json_since(
    client: httpx.AsyncClient,
    base_api_url: str,
    source_name: str,
    source_domain: str,
    since_iso: str,
    headers: Dict[str, str],
    max_pages: int = 1,
    per_page: int = 25,
) -> List[Dict[str, Any]]:
    articles: List[Dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        url = f"{base_api_url}?after={since_iso}&per_page={per_page}&page={page}&_embed=1"
        try:
            resp = await client.get(url, headers=headers, timeout=20.0)
            if resp.status_code == 400:
                break
            if resp.status_code != 200:
                logger.warning("WP-JSON %s page %d HTTP %s", source_name, page, resp.status_code)
                break
            posts = resp.json()
            if not posts or not isinstance(posts, list):
                break
            for post in posts:
                link = (post.get("link") or "").strip()
                title = html.unescape(html_to_text((post.get("title") or {}).get("rendered", "")))
                if not link or not title:
                    continue
                raw_content = (post.get("content") or {}).get("rendered", "")
                content_html = sanitize_html(raw_content, link)
                content_text = html_to_text(content_html)
                excerpt_text = html_to_text((post.get("excerpt") or {}).get("rendered", ""))
                summary = make_summary(excerpt_text or content_text)

                image_url = ""
                embedded = post.get("_embedded", {}) or {}
                media = embedded.get("wp:featuredmedia", [])
                if media and isinstance(media, list) and isinstance(media[0], dict):
                    image_url = media[0].get("source_url", "") or ""
                if not image_url:
                    image_url = extract_image_from_html(raw_content, link)

                author = source_name
                authors = embedded.get("author", [])
                if authors and isinstance(authors, list) and isinstance(authors[0], dict):
                    author = authors[0].get("name", "") or source_name

                source_cats = []
                for group in embedded.get("wp:term", []) or []:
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
                    "source_name": source_name,
                    "source_domain": source_domain,
                    "author": author[:170],
                    "published_at": parse_dt(post.get("date_gmt") or post.get("date")),
                    "source_categories": source_cats,
                })
            if len(posts) < per_page:
                break
        except Exception as exc:
            logger.warning("WP-JSON fetch error %s page %d: %s", source_name, page, exc)
            break
    logger.info("Fetched %d articles from %s (WP-JSON)", len(articles), source_name)
    return articles


async def fetch_thn_since(
    client: httpx.AsyncClient,
    since_iso: str,
    backfill: bool = False,
) -> List[Dict[str, Any]]:
    max_pages = 3 if backfill else 1
    page_size = 150 if backfill else MAX_ITEMS_PER_SOURCE
    scrape_limit = 90 if backfill else MAX_ITEMS_PER_SOURCE
    all_entries: List[Any] = []

    for p in range(max_pages):
        start_idx = 1 + p * page_size
        feed_url = (
            f"https://thehackernews.com/feeds/posts/default"
            f"?published-min={since_iso}&max-results={page_size}&start-index={start_idx}"
        )
        try:
            resp = await client.get(feed_url, headers=BROWSER_HEADERS, timeout=20.0)
            if resp.status_code != 200:
                break
            parsed = feedparser.parse(resp.text)
            entries = parsed.entries or []
            all_entries.extend(entries)
            if len(entries) < page_size:
                break
        except Exception as exc:
            logger.warning("THN atom fetch failed: %s", exc)
            break

    sem = asyncio.Semaphore(10)

    async def process(idx: int, entry: Any) -> Optional[Dict[str, Any]]:
        link = (entry.get("link") or "").strip()
        title = html.unescape(html_to_text(entry.get("title") or ""))
        if not link or not title:
            return None

        desc = entry.get("summary") or ""
        image_url = ""
        for mt in entry.get("media_thumbnail", []) or []:
            if mt.get("url"):
                # Upgrade Blogger s72-c thumbnail to full resolution s1600
                image_url = re.sub(r"/s\d+(-c)?/", "/s1600/", mt["url"])
                break

        content_html = sanitize_html(desc, link)
        content_text = html_to_text(content_html)

        if idx < scrape_limit:
            async with sem:
                try:
                    art_resp = await client.get(link, headers=BROWSER_HEADERS, timeout=10.0)
                    if art_resp.status_code == 200 and len(art_resp.text) > 1000:
                        extracted = extract_full_article(art_resp.text, link)
                        if len(extracted["content_text"]) > len(content_text):
                            content_html = extracted["content_html"]
                            content_text = extracted["content_text"]
                        if extracted["image_url"]:
                            image_url = extracted["image_url"]
                except Exception:
                    pass

        return {
            "url": link,
            "title": title,
            "summary": make_summary(html_to_text(desc) or content_text),
            "content_html": content_html,
            "content_text": content_text,
            "image_url": image_url,
            "source_name": "The Hacker News",
            "source_domain": "thehackernews.com",
            "author": (entry.get("author") or "The Hacker News")[:170],
            "published_at": parse_dt(entry.get("published") or entry.get("updated")),
            "source_categories": [t.get("term", "") for t in (entry.get("tags") or []) if t.get("term")],
        }

    results = await asyncio.gather(*(process(i, e) for i, e in enumerate(all_entries)))
    items = [r for r in results if r is not None]
    logger.info("Fetched %d articles from The Hacker News", len(items))
    return items


async def fetch_rss_source(
    client: httpx.AsyncClient,
    source_name: str,
    source_domain: str,
    feed_url: str,
    headers: Optional[Dict[str, str]] = None,
    scrape_full: bool = True,
    max_items: int = 50,
    since_dt: Optional[datetime] = None,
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

    sem = asyncio.Semaphore(6)

    async def process_entry(entry: Any) -> Optional[Dict[str, Any]]:
        link = (entry.get("link") or "").strip()
        title = html.unescape(html_to_text(entry.get("title") or ""))
        if not link or not title:
            return None

        pub_dt = parse_dt(entry.get("published") or entry.get("updated") or "")
        if since_dt and pub_dt < since_dt:
            return None

        raw_content = ""
        if entry.get("content"):
            raw_content = entry["content"][0].get("value", "")
        desc = entry.get("summary") or entry.get("description") or ""

        image_url = ""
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

        if scrape_full and (len(content_text) < 700 or not image_url):
            async with sem:
                try:
                    art_resp = await client.get(link, headers=BROWSER_HEADERS, timeout=10.0, follow_redirects=True)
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

        return {
            "url": link,
            "title": title,
            "summary": make_summary(html_to_text(desc) or content_text),
            "content_html": content_html,
            "content_text": content_text,
            "image_url": image_url,
            "source_name": source_name,
            "source_domain": source_domain,
            "author": (entry.get("author") or source_name)[:170],
            "published_at": pub_dt,
            "source_categories": [t.get("term", "") for t in (entry.get("tags") or []) if t.get("term")],
        }

    entries = (parsed.entries or [])[:max_items]
    results = await asyncio.gather(*(process_entry(e) for e in entries))
    items = [r for r in results if r is not None]
    logger.info("Fetched %d articles from %s (%s)", len(items), source_name, feed_url)
    return items


async def fetch_cisa_kev_since(client: httpx.AsyncClient, since_date_prefix: str) -> List[Dict[str, Any]]:
    url = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
    items: List[Dict[str, Any]] = []
    try:
        resp = await client.get(url, headers=BROWSER_HEADERS, timeout=20.0)
        if resp.status_code != 200:
            return []
        data = resp.json()
        for v in data.get("vulnerabilities", []):
            date_added = v.get("dateAdded", "")
            if date_added < since_date_prefix:
                continue
            cve = v.get("cveID", "")
            vendor = v.get("vendorProject", "")
            product = v.get("product", "")
            vuln_name = v.get("vulnerabilityName", "")
            short_desc = v.get("shortDescription", "")
            action = v.get("requiredAction", "")
            due = v.get("dueDate", "")
            notes = v.get("notes", "")
            art_url = f"https://nvd.nist.gov/vuln/detail/{cve}"
            title = f"CISA KEV {cve}: {vendor} {product} — {vuln_name}"
            body_html = (
                f"<p><strong>Vulnerabilidade Ativamente Explorada (Catálogo CISA KEV)</strong></p>"
                f"<p>{html.escape(short_desc)}</p>"
                f"<h3>Detalhes Técnicos</h3>"
                f"<ul>"
                f"<li><strong>CVE:</strong> {html.escape(cve)}</li>"
                f"<li><strong>Fornecedor / Produto:</strong> {html.escape(vendor)} {html.escape(product)}</li>"
                f"<li><strong>Adicionado ao KEV:</strong> {html.escape(date_added)}</li>"
                f"<li><strong>Prazo de Remediação (BOD 22-01):</strong> {html.escape(due)}</li>"
                f"</ul>"
                f"<h3>Ação Obrigatória</h3><p>{html.escape(action)}</p>"
            )
            if notes:
                body_html += f"<h3>Referências</h3><p>{html.escape(notes)}</p>"

            items.append({
                "url": art_url,
                "title": title,
                "summary": make_summary(short_desc or vuln_name),
                "content_html": body_html,
                "content_text": html_to_text(body_html),
                "image_url": "",
                "source_name": "CISA KEV",
                "source_domain": "cisa.gov",
                "author": "CISA",
                "published_at": parse_dt(f"{date_added}T12:00:00Z"),
                "source_categories": ["KEV", vendor, product],
            })
    except Exception as exc:
        logger.warning("CISA KEV fetch failed: %s", exc)
    logger.info("Fetched %d vulnerabilities from CISA KEV", len(items))
    return items


SPONSORED_URL_PATTERNS = re.compile(
    r"/(?:sponsored|advertorial|partner-content|webinar|webinars)/|[?&]utm_medium=sponsored\b",
    re.I,
)
SPONSORED_TEXT_PATTERNS = re.compile(
    r"\b(?:sponsored\s+(?:post|content|article)|advertorial|partner\s+content|paid\s+post|"
    r"brought\s+to\s+you\s+by|this\s+webinar|webinar\s+(?:reveals|explains|shows)|"
    r"(?:join|register\s+for)\s+(?:the|this|our)\s+webinar|(?:live|on-demand)\s+webinar|"
    r"download\s+(?:the|this|our)\s+(?:ebook|whitepaper)|book\s+a\s+demo|request\s+a\s+demo)\b",
    re.I,
)


def is_sponsored_article(item: Dict[str, Any]) -> bool:
    """Return True if the article is sponsored content, an advertorial, or a promotional webinar."""
    url = str(item.get("url") or "")
    if SPONSORED_URL_PATTERNS.search(url):
        return True
    cats = [str(c).lower() for c in (item.get("source_categories") or [])]
    if any(c in ("sponsored", "advertisement", "advertorial", "partner content", "webinar") for c in cats):
        return True
    text = f"{item.get('title') or ''} {item.get('summary') or ''}"
    return bool(SPONSORED_TEXT_PATTERNS.search(text))


async def gather_all_sources(backfill: bool = False) -> List[Dict[str, Any]]:
    since_dt = parse_dt(BACKFILL_SINCE)
    since_iso = since_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    since_date_prefix = since_dt.strftime("%Y-%m-%d")
    inc_since_iso = (datetime.now(timezone.utc) - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")

    async with httpx.AsyncClient(follow_redirects=True) as client:
        tasks = [
            # Primary: Cyber Security News
            fetch_wp_json_since(
                client,
                "https://cybersecuritynews.com/wp-json/wp/v2/posts",
                "Cyber Security News",
                "cybersecuritynews.com",
                since_iso if backfill else inc_since_iso,
                SIMPLE_HEADERS,
                max_pages=14 if backfill else 1,
                per_page=100 if backfill else MAX_ITEMS_PER_SOURCE,
            ),
            # SecurityWeek
            fetch_wp_json_since(
                client,
                "https://www.securityweek.com/wp-json/wp/v2/posts",
                "SecurityWeek",
                "securityweek.com",
                since_iso if backfill else inc_since_iso,
                BROWSER_HEADERS,
                max_pages=4 if backfill else 1,
                per_page=50 if backfill else MAX_ITEMS_PER_SOURCE,
            ),
            # Schneier on Security
            fetch_wp_json_since(
                client,
                "https://www.schneier.com/wp-json/wp/v2/posts",
                "Schneier on Security",
                "schneier.com",
                since_iso if backfill else inc_since_iso,
                BROWSER_HEADERS,
                max_pages=2 if backfill else 1,
                per_page=50 if backfill else 15,
            ),
            # Cibersegurança.pt (Portugal)
            fetch_wp_json_since(
                client,
                "https://www.ciberseguranca.pt/wp-json/wp/v2/posts",
                "Cibersegurança.pt",
                "ciberseguranca.pt",
                since_iso if backfill else inc_since_iso,
                SIMPLE_HEADERS,
                max_pages=5 if backfill else 1,
                per_page=50 if backfill else MAX_ITEMS_PER_SOURCE,
            ),
            # The Hacker News
            fetch_thn_since(
                client,
                since_iso if backfill else inc_since_iso,
                backfill=backfill,
            ),
            # Dark Reading (main + section feeds on backfill)
            fetch_rss_source(
                client, "Dark Reading", "darkreading.com",
                "https://www.darkreading.com/rss.xml", BROWSER_HEADERS, True, 50, since_dt,
            ),
            # CISA Advisories + KEV
            fetch_rss_source(
                client, "CISA Advisories", "cisa.gov",
                "https://www.cisa.gov/cybersecurity-advisories/all.xml", BROWSER_HEADERS, False, 40, since_dt,
            ),
            fetch_cisa_kev_since(client, since_date_prefix if backfill else (datetime.now(timezone.utc) - timedelta(days=14)).strftime("%Y-%m-%d")),
        ]

        # Krebs monthly feeds since Oct 2026
        if backfill:
            now_utc = datetime.now(timezone.utc)
            cur = datetime(since_dt.year, since_dt.month, 1, tzinfo=timezone.utc)
            while cur <= now_utc:
                ym = cur.strftime("%Y/%m")
                tasks.append(
                    fetch_rss_source(
                        client, "Krebs on Security", "krebsonsecurity.com",
                        f"https://krebsonsecurity.com/{ym}/feed/", BROWSER_HEADERS, False, 30, since_dt,
                    )
                )
                next_month = cur.month + 1
                next_year = cur.year + (1 if next_month > 12 else 0)
                next_month = 1 if next_month > 12 else next_month
                cur = datetime(next_year, next_month, 1, tzinfo=timezone.utc)

            for dr_feed in [
                "https://www.darkreading.com/vulnerabilities-threats/rss.xml",
                "https://www.darkreading.com/cyberattacks-data-breaches/rss.xml",
                "https://www.darkreading.com/cloud-security/rss.xml",
            ]:
                tasks.append(
                    fetch_rss_source(
                        client, "Dark Reading", "darkreading.com",
                        dr_feed, BROWSER_HEADERS, True, 40, since_dt,
                    )
                )
        else:
            tasks.append(
                fetch_rss_source(
                    client, "Krebs on Security", "krebsonsecurity.com",
                    "https://krebsonsecurity.com/feed/", BROWSER_HEADERS, False, 15, since_dt,
                )
            )

        batches = await asyncio.gather(*tasks, return_exceptions=True)

    dedup: Dict[str, Dict[str, Any]] = {}
    for batch in batches:
        if isinstance(batch, list):
            for item in batch:
                if is_sponsored_article(item):
                    continue
                u = item["url"].strip()
                if u not in dedup or len(item.get("content_text", "")) > len(dedup[u].get("content_text", "")):
                    dedup[u] = item
        else:
            logger.error("Source crawl error: %s", batch)
    return list(dedup.values())


# Compatibility list for external callers
RSS_SOURCES = [
    ("Dark Reading", "darkreading.com", "https://www.darkreading.com/rss.xml", BROWSER_HEADERS, True),
    ("CISA Advisories", "cisa.gov", "https://www.cisa.gov/cybersecurity-advisories/all.xml", BROWSER_HEADERS, False),
]


async def refresh_cross_references():
    assert pool is not None
    rows = await pool.fetch(
        """
        SELECT id, url, title, summary, LEFT(content_text, 900) AS content_text,
               image_url, source_name, source_domain, published_at, severity, cve_ids
        FROM articles
        ORDER BY published_at DESC
        """
    )
    items = [dict(r) for r in rows]
    xref_map, cluster_map = analyze_articles(items, key_field="id", max_refs=8)
    async with pool.acquire() as conn:
        for item in items:
            aid = item["id"]
            refs = xref_map.get(aid, [])
            cl_info = cluster_map.get(aid, {})
            await conn.execute(
                """
                UPDATE articles
                SET cross_refs = $2::jsonb,
                    cross_ref_count = $3,
                    cluster_id = $4,
                    is_duplicate = $5
                WHERE id = $1
                """,
                aid,
                json.dumps(refs),
                len(refs),
                cl_info.get("cluster_id", aid),
                bool(cl_info.get("is_duplicate", False)),
            )
    corroborated = sum(1 for refs in xref_map.values() if refs)
    collapsed = sum(1 for v in cluster_map.values() if v.get("is_duplicate"))
    logger.info(
        "Cross-references updated: %d/%d articles linked across sources (%d duplicates clustered)",
        corroborated,
        len(items),
        collapsed,
    )


async def run_crawl_cycle(force_backfill: bool = False) -> Dict[str, Any]:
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
            existing_count = await pool.fetchval("SELECT COUNT(*) FROM articles")
            oldest_dt = await pool.fetchval("SELECT MIN(published_at) FROM articles")
            target_since = parse_dt(BACKFILL_SINCE)
            do_backfill = force_backfill or existing_count < 250 or (oldest_dt and oldest_dt > target_since + timedelta(days=5))

            logger.info("Starting crawl cycle (backfill=%s, existing=%d)", do_backfill, existing_count)
            all_articles = await gather_all_sources(backfill=do_backfill)
            fetched_count = len(all_articles)

            if all_articles:
                async with httpx.AsyncClient(follow_redirects=True) as client:
                    sem = asyncio.Semaphore(20)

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

            await refresh_cross_references()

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


app = FastAPI(title="CyberNews Crawler Service", version="2.0.0", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "crawler", "is_running": crawl_state["is_running"]}


@app.get("/status")
async def status():
    return crawl_state


@app.post("/crawl")
async def trigger_crawl(background_tasks: BackgroundTasks, backfill: bool = Query(False)):
    if crawl_state["is_running"]:
        return {"accepted": False, "message": "Crawl already in progress", "state": crawl_state}
    background_tasks.add_task(run_crawl_cycle, backfill)
    return {"accepted": True, "message": "Crawl started", "backfill": backfill}
