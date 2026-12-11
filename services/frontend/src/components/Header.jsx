import React from "react";
import { RefreshCw, Search, Shield, Calendar, LayoutGrid, List, GitCompareArrows, Layers } from "lucide-react";

export default function Header({
  activePage,
  onNavigate,
  stats,
  searchQuery,
  onSearchChange,
  todayOnly,
  onToggleTodayOnly,
  crossOnly,
  onToggleCrossOnly,
  dedupOnly,
  onToggleDedupOnly,
  selectedSource,
  onSourceChange,
  isCrawling,
  onTriggerCrawl,
}) {
  const todayCount = stats?.today_count ?? 0;
  const totalCount = stats?.total_count ?? 0;
  const crossCount = stats?.cross_referenced_count ?? 0;
  const sources = stats?.by_source ?? [];

  return (
    <header className="sticky top-0 z-30 border-b border-zinc-900 bg-black/90 backdrop-blur-md">
      <div className="mx-auto max-w-7xl px-4 py-4 sm:px-6 lg:px-8">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
          {/* Brand + Page Switcher + Daily Counter */}
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-zinc-800 bg-zinc-950 text-emerald-400">
                <Shield className="h-5 w-5" />
              </div>
              <div>
                <h1 className="text-lg font-semibold tracking-tight text-white">
                  CyberSec<span className="text-emerald-400">.feed</span>
                </h1>
                <p className="text-xs text-zinc-500">
                  cybersecuritynews.com + fontes globais e PT em tempo real
                </p>
              </div>
            </div>

            {/* Page Navigation Tabs */}
            <nav
              className="flex items-center rounded-xl border border-zinc-800 bg-zinc-950 p-1"
              aria-label="Alternar vista"
            >
              <button
                type="button"
                onClick={() => onNavigate("feed")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  activePage === "feed"
                    ? "bg-zinc-100 text-black"
                    : "text-zinc-400 hover:text-zinc-100"
                }`}
              >
                <LayoutGrid className="h-3.5 w-3.5" />
                Feed
              </button>
              <button
                type="button"
                onClick={() => onNavigate("linha")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
                  activePage === "linha"
                    ? "bg-zinc-100 text-black"
                    : "text-zinc-400 hover:text-zinc-100"
                }`}
              >
                <List className="h-3.5 w-3.5" />
                Em Linha &amp; Gráfico
              </button>
            </nav>

            {/* Contador de Notícias Diário */}
            <div className="flex items-center gap-2">
              <div className="flex items-center gap-2.5 rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3.5 py-2">
                <span className="relative flex h-2 w-2">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-emerald-400 opacity-75" />
                  <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-400" />
                </span>
                <div className="leading-none">
                  <span className="block font-mono text-[10px] uppercase tracking-wider text-emerald-300/80">
                    Notícias Hoje
                  </span>
                  <span className="font-mono text-base font-bold text-white">
                    {todayCount}
                  </span>
                </div>
              </div>

              <div className="hidden rounded-xl border border-zinc-800 bg-zinc-950 px-3.5 py-2 sm:block">
                <span className="block font-mono text-[10px] uppercase tracking-wider text-zinc-500">
                  Arquivo Total
                </span>
                <span className="font-mono text-base font-semibold text-zinc-200">
                  {totalCount}
                </span>
              </div>
            </div>
          </div>

          {/* Search, Source Filter, Today Filter, Manual Crawl */}
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="relative flex-1 sm:w-56 sm:flex-none">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-500" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => onSearchChange(e.target.value)}
                placeholder="Pesquisar título, CVE..."
                className="w-full rounded-xl border border-zinc-800 bg-zinc-950 py-2 pl-9 pr-3 text-sm text-zinc-100 placeholder-zinc-600 outline-none transition focus:border-emerald-500/50"
              />
            </div>

            <select
              value={selectedSource}
              onChange={(e) => onSourceChange(e.target.value)}
              className="rounded-xl border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm text-zinc-200 outline-none transition focus:border-emerald-500/50"
              aria-label="Filtrar por fonte"
            >
              <option value="all">Todas as fontes</option>
              {sources.map((s) => (
                <option key={s.name} value={s.name}>
                  {s.name} ({s.count})
                </option>
              ))}
            </select>

            <button
              type="button"
              onClick={onToggleTodayOnly}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-medium transition ${
                todayOnly
                  ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                  : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:border-zinc-700 hover:text-zinc-200"
              }`}
            >
              <Calendar className="h-4 w-4" />
              Só Hoje
            </button>

            <button
              type="button"
              onClick={onToggleCrossOnly}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-medium transition ${
                crossOnly
                  ? "border-cyan-500/50 bg-cyan-500/15 text-cyan-300"
                  : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:border-zinc-700 hover:text-zinc-200"
              }`}
              title="Mostrar apenas notícias confirmadas por múltiplas fontes"
            >
              <GitCompareArrows className="h-4 w-4" />
              <span>Cross-Info</span>
              <span className="font-mono text-xs opacity-75">{crossCount}</span>
            </button>

            <button
              type="button"
              onClick={onToggleDedupOnly}
              disabled={selectedSource !== "all"}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-45 ${
                dedupOnly && selectedSource === "all"
                  ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
                  : "border-zinc-800 bg-zinc-950 text-zinc-400 hover:border-zinc-700 hover:text-zinc-200"
              }`}
              title={
                selectedSource !== "all"
                  ? "Agrupamento desativado ao filtrar por uma fonte específica"
                  : "Agrupar notícias repetidas de fontes diferentes num único card"
              }
            >
              <Layers className="h-4 w-4" />
              <span>Agrupar</span>
            </button>

            <button
              type="button"
              onClick={onTriggerCrawl}
              disabled={isCrawling}
              className="inline-flex items-center gap-1.5 rounded-xl border border-zinc-800 bg-zinc-950 px-3 py-2 text-sm font-medium text-zinc-200 transition hover:border-zinc-700 hover:bg-zinc-900 disabled:opacity-50"
              title="Executar crawler agora"
            >
              <RefreshCw className={`h-4 w-4 ${isCrawling ? "animate-spin text-emerald-400" : ""}`} />
              <span className="hidden sm:inline">{isCrawling ? "A atualizar..." : "Atualizar"}</span>
            </button>
          </div>
        </div>
      </div>
    </header>
  );
}
