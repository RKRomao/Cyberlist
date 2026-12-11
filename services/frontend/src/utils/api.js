export const IS_STATIC_MODE = import.meta.env.VITE_STATIC_MODE === "true";
const BASE = import.meta.env.BASE_URL || "/";

let staticArticlesCache = null;
let staticMetaCache = null;

export function getFallbackImageUrl(category = "software") {
  const safeCat = encodeURIComponent(category || "software");
  if (IS_STATIC_MODE) {
    return `${BASE}data/fallback-${safeCat}.svg`;
  }
  return `/api/image?cat=${safeCat}`;
}

export function resolveArticleImageUrl(article) {
  const raw = article?.image_url || "";
  if (!raw) return getFallbackImageUrl(article?.primary_category);
  if (raw.startsWith("data/")) return `${BASE}${raw}`;
  return raw;
}

function getLocalDayKey(isoDate) {
  if (!isoDate) return "";
  const dt = new Date(isoDate);
  if (Number.isNaN(dt.getTime())) return "";
  const y = dt.getFullYear();
  const m = String(dt.getMonth() + 1).padStart(2, "0");
  const d = String(dt.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

async function ensureStaticData(forceRefresh = false) {
  if (!forceRefresh && staticArticlesCache) {
    return { items: staticArticlesCache, meta: staticMetaCache };
  }
  const bust = forceRefresh ? `?t=${Date.now()}` : "";
  const [artsRes, statsRes] = await Promise.all([
    fetch(`${BASE}data/articles.json${bust}`),
    fetch(`${BASE}data/stats.json${bust}`).catch(() => null),
  ]);
  if (!artsRes.ok) {
    throw new Error("Não foi possível carregar data/articles.json");
  }
  staticArticlesCache = await artsRes.json();
  staticMetaCache = statsRes && statsRes.ok ? await statsRes.json() : null;
  return { items: staticArticlesCache, meta: staticMetaCache };
}

export async function fetchStatsData({ tzOffset, forceRefresh = false, dedup = true }) {
  if (!IS_STATIC_MODE) {
    const res = await fetch(`/api/stats/daily?tz_offset_minutes=${tzOffset}&dedup=${Boolean(dedup)}`);
    if (!res.ok) throw new Error("Falha ao carregar estatísticas");
    return res.json();
  }

  const { items, meta } = await ensureStaticData(forceRefresh);
  const todayKey = getLocalDayKey(new Date().toISOString());

  const byCategory = {};
  const bySeverity = {};
  const bySourceMap = {};
  const dailyMap = {};
  let todayCount = 0;
  let crossReferencedCount = 0;
  let visibleTotal = 0;

  for (const item of items) {
    const src = item.source_name || "Fonte";
    bySourceMap[src] = (bySourceMap[src] || 0) + 1;
    if (dedup && item.is_duplicate) continue;

    visibleTotal += 1;
    const cat = item.primary_category || "software";
    const sev = item.severity || "INFO";
    const dayKey = getLocalDayKey(item.published_at);

    byCategory[cat] = (byCategory[cat] || 0) + 1;
    bySeverity[sev] = (bySeverity[sev] || 0) + 1;
    if ((item.cross_ref_count || 0) > 0) crossReferencedCount += 1;
    if (dayKey === todayKey) todayCount += 1;
    if (dayKey) {
      if (!dailyMap[dayKey]) {
        dailyMap[dayKey] = {
          day: dayKey,
          total: 0,
          CRITICAL: 0,
          HIGH: 0,
          MEDIUM: 0,
          INFO: 0,
        };
      }
      dailyMap[dayKey].total += 1;
      dailyMap[dayKey][sev] = (dailyMap[dayKey][sev] || 0) + 1;
    }
  }

  const dailySeries = Object.keys(dailyMap)
    .sort()
    .map((k) => dailyMap[k]);

  const bySource = Object.entries(bySourceMap)
    .sort((a, b) => b[1] - a[1])
    .map(([name, count]) => ({ name, count }));

  return {
    date: todayKey,
    today_count: todayCount,
    total_count: visibleTotal,
    cross_referenced_count: crossReferencedCount,
    by_category: byCategory,
    by_severity: bySeverity,
    daily_series: dailySeries,
    by_source: bySource,
    last_crawl: meta?.last_crawl || {
      status: "completed",
      finished_at: new Date().toISOString(),
      articles_fetched: items.length,
      is_running: false,
    },
  };
}

export async function fetchArticlesList({
  limit,
  offset,
  tzOffset,
  todayOnly,
  crossOnly,
  dedup = true,
  category,
  source,
  severity,
  query,
}) {
  if (!IS_STATIC_MODE) {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
      tz_offset_minutes: String(tzOffset),
      today_only: String(todayOnly),
      cross_only: String(Boolean(crossOnly)),
      dedup: String(Boolean(dedup)),
    });
    if (category && category !== "all") params.set("category", category);
    if (source && source !== "all") params.set("source", source);
    if (severity && severity !== "all") params.set("severity", severity);
    if (query && query.trim()) params.set("q", query.trim());

    const res = await fetch(`/api/articles?${params.toString()}`);
    if (!res.ok) throw new Error("Falha ao carregar artigos");
    return res.json();
  }

  const { items } = await ensureStaticData(false);
  const todayKey = getLocalDayKey(new Date().toISOString());
  const qLower = (query || "").trim().toLowerCase();

  const filtered = items.filter((item) => {
    if (dedup && (!source || source === "all") && item.is_duplicate) {
      return false;
    }
    if (category && category !== "all") {
      const secs = item.secondary_categories || [];
      if (item.primary_category !== category && !secs.includes(category)) {
        return false;
      }
    }
    if (source && source !== "all" && item.source_name !== source) {
      return false;
    }
    if (severity && severity !== "all" && item.severity !== severity) {
      return false;
    }
    if (crossOnly && (item.cross_ref_count || 0) === 0) {
      return false;
    }
    if (todayOnly && getLocalDayKey(item.published_at) !== todayKey) {
      return false;
    }
    if (qLower) {
      const hay = `${item.title || ""} ${item.summary || ""} ${(item.cve_ids || []).join(" ")}`.toLowerCase();
      if (!hay.includes(qLower)) return false;
    }
    return true;
  });

  const pageItems = filtered.slice(offset, offset + limit);
  return {
    items: pageItems,
    total: filtered.length,
    limit,
    offset,
    has_more: offset + pageItems.length < filtered.length,
  };
}

export async function fetchArticleDetail(articleId) {
  if (!IS_STATIC_MODE) {
    const res = await fetch(`/api/articles/${articleId}`);
    if (!res.ok) throw new Error("Não foi possível carregar a notícia.");
    return res.json();
  }

  const res = await fetch(`${BASE}data/articles/${articleId}.json`);
  if (res.ok) {
    return res.json();
  }
  // Fallback to summary from cached list if individual file missing
  const { items } = await ensureStaticData(false);
  const found = items.find((i) => String(i.id) === String(articleId));
  if (!found) throw new Error("Não foi possível carregar a notícia.");
  return found;
}

export async function triggerManualCrawl() {
  if (IS_STATIC_MODE) {
    await ensureStaticData(true);
    return { staticRefreshed: true };
  }
  const res = await fetch("/api/crawl", { method: "POST" });
  return res.json();
}
