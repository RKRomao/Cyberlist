import React, { useCallback, useEffect, useRef, useState } from "react";
import Header from "./components/Header";
import CategoryBar from "./components/CategoryBar";
import NewsCard from "./components/NewsCard";
import InlineFeedPage from "./components/InlineFeedPage";
import ArticleModal from "./components/ArticleModal";
import EndOfFeed from "./components/EndOfFeed";
import {
  IS_STATIC_MODE,
  fetchArticlesList,
  fetchStatsData,
  triggerManualCrawl,
} from "./utils/api";
import { Loader2, ShieldAlert } from "lucide-react";

function getInitialPage() {
  if (window.location.hash === "#/linha" || window.location.pathname.endsWith("/linha")) {
    return "linha";
  }
  return "feed";
}

export default function App() {
  const [activePage, setActivePage] = useState(getInitialPage);
  const [articles, setArticles] = useState([]);
  const [total, setTotal] = useState(0);
  const [hasMore, setHasMore] = useState(true);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);

  const [stats, setStats] = useState(null);
  const [selectedCategory, setSelectedCategory] = useState("all");
  const [selectedSource, setSelectedSource] = useState("all");
  const [selectedSeverity, setSelectedSeverity] = useState("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [todayOnly, setTodayOnly] = useState(false);
  const [crossOnly, setCrossOnly] = useState(false);
  const [dedupOnly, setDedupOnly] = useState(true);

  const [activeArticleId, setActiveArticleId] = useState(null);
  const [isCrawling, setIsCrawling] = useState(false);

  const sentinelRef = useRef(null);
  const tzOffset = -new Date().getTimezoneOffset();
  const pageSize = activePage === "linha" ? 50 : 18;

  const handleNavigate = useCallback((page) => {
    setActivePage(page);
    if (IS_STATIC_MODE) {
      window.location.hash = page === "linha" ? "#/linha" : "#/";
    } else {
      const targetPath = page === "linha" ? "/linha" : "/";
      if (window.location.pathname !== targetPath) {
        window.history.pushState({}, "", targetPath);
      }
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  useEffect(() => {
    const onRouteChange = () => setActivePage(getInitialPage());
    window.addEventListener("popstate", onRouteChange);
    window.addEventListener("hashchange", onRouteChange);
    return () => {
      window.removeEventListener("popstate", onRouteChange);
      window.removeEventListener("hashchange", onRouteChange);
    };
  }, []);

  useEffect(() => {
    const t = setTimeout(() => setDebouncedQuery(searchQuery), 300);
    return () => clearTimeout(t);
  }, [searchQuery]);

  const fetchStats = useCallback(
    async (forceRefresh = false) => {
      try {
        const data = await fetchStatsData({ tzOffset, forceRefresh, dedup: dedupOnly });
        setStats(data);
        setIsCrawling(Boolean(data?.last_crawl?.is_running));
      } catch {
        // ignore transient network errors
      }
    },
    [tzOffset, dedupOnly]
  );

  const fetchArticles = useCallback(
    async (offset = 0, append = false) => {
      if (append) setLoadingMore(true);
      else setLoading(true);

      try {
        const data = await fetchArticlesList({
          limit: pageSize,
          offset,
          tzOffset,
          todayOnly,
          crossOnly,
          dedup: dedupOnly,
          category: selectedCategory,
          source: selectedSource,
          severity: selectedSeverity,
          query: debouncedQuery,
        });
        setArticles((prev) => (append ? [...prev, ...data.items] : data.items));
        setTotal(data.total);
        setHasMore(data.has_more);
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [pageSize, selectedCategory, selectedSource, selectedSeverity, debouncedQuery, todayOnly, crossOnly, dedupOnly, tzOffset]
  );

  useEffect(() => {
    fetchStats(false);
    const interval = setInterval(() => fetchStats(false), 20000);
    return () => clearInterval(interval);
  }, [fetchStats]);

  useEffect(() => {
    fetchArticles(0, false);
  }, [fetchArticles]);

  useEffect(() => {
    if (!hasMore || loading || loadingMore) return;
    const el = sentinelRef.current;
    if (!el) return;

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0].isIntersecting && hasMore && !loadingMore) {
          fetchArticles(articles.length, true);
        }
      },
      { rootMargin: "240px" }
    );

    observer.observe(el);
    return () => observer.disconnect();
  }, [hasMore, loading, loadingMore, articles.length, fetchArticles]);

  const handleCloseArticle = useCallback(() => setActiveArticleId(null), []);
  const handleSwitchArticle = useCallback((id) => setActiveArticleId(id), []);

  const handleTriggerCrawl = async () => {
    setIsCrawling(true);
    try {
      const res = await triggerManualCrawl();
      if (res?.staticRefreshed) {
        await fetchStats(true);
        await fetchArticles(0, false);
        setIsCrawling(false);
      } else {
        setTimeout(() => {
          fetchStats(false);
          fetchArticles(0, false);
        }, 4000);
      }
    } catch {
      setIsCrawling(false);
    }
  };

  return (
    <div className="min-h-screen bg-black text-zinc-100">
      <Header
        activePage={activePage}
        onNavigate={handleNavigate}
        stats={stats}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        todayOnly={todayOnly}
        onToggleTodayOnly={() => setTodayOnly((v) => !v)}
        crossOnly={crossOnly}
        onToggleCrossOnly={() => setCrossOnly((v) => !v)}
        dedupOnly={dedupOnly}
        onToggleDedupOnly={() => setDedupOnly((v) => !v)}
        selectedSource={selectedSource}
        onSourceChange={setSelectedSource}
        isCrawling={isCrawling}
        onTriggerCrawl={handleTriggerCrawl}
      />

      <CategoryBar
        selectedCategory={selectedCategory}
        onSelectCategory={setSelectedCategory}
        stats={stats}
      />

      <main className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:px-8">
        {loading ? (
          <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => (
              <div
                key={i}
                className="h-96 animate-pulse rounded-2xl border border-zinc-900 bg-zinc-950"
              />
            ))}
          </div>
        ) : articles.length === 0 ? (
          <div className="flex flex-col items-center justify-center rounded-2xl border border-zinc-900 bg-zinc-950/60 px-6 py-20 text-center">
            <ShieldAlert className="mb-3 h-10 w-10 text-zinc-600" />
            <h2 className="text-base font-semibold text-zinc-200">
              Nenhuma notícia encontrada
            </h2>
            <p className="mt-1 max-w-md text-sm text-zinc-500">
              {stats?.total_count === 0
                ? "O crawler está a recolher as primeiras notícias de cibersegurança. Aguarda alguns segundos ou clica em Atualizar."
                : "Tenta limpar os filtros de pesquisa, categoria ou nível de perigo."}
            </p>
            {selectedSeverity !== "all" && (
              <button
                type="button"
                onClick={() => setSelectedSeverity("all")}
                className="mt-4 rounded-xl border border-zinc-800 bg-zinc-950 px-4 py-2 text-xs text-zinc-200 hover:border-zinc-700"
              >
                Mostrar todos os níveis de perigo
              </button>
            )}
          </div>
        ) : (
          <>
            {activePage === "linha" ? (
              <InlineFeedPage
                articles={articles}
                stats={stats}
                selectedSeverity={selectedSeverity}
                onSelectSeverity={setSelectedSeverity}
                onOpenArticle={(id) => setActiveArticleId(id)}
              />
            ) : (
              <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3">
                {articles.map((article) => (
                  <NewsCard
                    key={article.id}
                    article={article}
                    onOpen={(id) => setActiveArticleId(id)}
                  />
                ))}
              </div>
            )}

            {/* Sentinel for infinite scroll */}
            <div ref={sentinelRef} className="h-4" />

            {loadingMore && (
              <div className="my-8 flex items-center justify-center gap-2 text-sm text-zinc-400">
                <Loader2 className="h-4 w-4 animate-spin text-emerald-400" />
                A carregar mais notícias...
              </div>
            )}

            {hasMore && !loadingMore && (
              <div className="my-8 flex justify-center">
                <button
                  type="button"
                  onClick={() => fetchArticles(articles.length, true)}
                  className="rounded-xl border border-zinc-800 bg-zinc-950 px-5 py-2.5 text-sm font-medium text-zinc-200 transition hover:border-zinc-700 hover:bg-zinc-900"
                >
                  Carregar mais notícias ({articles.length} / {total})
                </button>
              </div>
            )}

            {/* Marca a dizer que o feed acabou */}
            {!hasMore && <EndOfFeed totalCount={total} />}
          </>
        )}
      </main>

      <ArticleModal
        articleId={activeArticleId}
        onClose={handleCloseArticle}
        onSwitchArticle={handleSwitchArticle}
      />
    </div>
  );
}
