import React, { useState } from "react";
import { ArrowUpRight, AlertTriangle, BarChart3, FilterX, GitCompareArrows } from "lucide-react";
import {
  CATEGORY_MAP,
  SEVERITY_META,
  SEVERITY_ORDER,
  formatRelativeOrDate,
} from "../utils/categories";
import { getFallbackImageUrl, resolveArticleImageUrl } from "../utils/api";

function DangerMeter({ level, color }) {
  return (
    <div className="flex items-end gap-0.5" aria-hidden="true">
      {[1, 2, 3, 4].map((step) => (
        <span
          key={step}
          className="w-1 rounded-sm transition"
          style={{
            height: `${6 + step * 3}px`,
            backgroundColor: step <= level ? color : "#27272a",
          }}
        />
      ))}
    </div>
  );
}

function RowThumb({ article }) {
  const fallback = getFallbackImageUrl(article.primary_category || "software");
  const [src, setSrc] = useState(() => resolveArticleImageUrl(article));

  return (
    <img
      src={src}
      alt=""
      loading="lazy"
      onError={() => {
        if (src !== fallback) setSrc(fallback);
      }}
      className="h-8 w-12 shrink-0 rounded-md border border-zinc-800 bg-zinc-950 object-cover"
    />
  );
}

function SeverityDonutChart({ bySeverity, selectedSeverity, onSelectSeverity }) {
  const counts = SEVERITY_ORDER.map((key) => ({
    ...SEVERITY_META[key],
    count: bySeverity?.[key] || 0,
  }));
  const total = counts.reduce((acc, item) => acc + item.count, 0) || 1;

  const radius = 54;
  const circumference = 2 * Math.PI * radius;
  let offsetAcc = 0;

  return (
    <div className="rounded-2xl border border-zinc-900 bg-[#070709] p-5">
      <div className="mb-4 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-red-400" />
          <h2 className="text-sm font-semibold text-white">
            Distribuição por Nível de Perigo
          </h2>
        </div>
        {selectedSeverity !== "all" && (
          <button
            type="button"
            onClick={() => onSelectSeverity("all")}
            className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1 text-xs text-zinc-300 hover:border-zinc-700 hover:text-white"
          >
            <FilterX className="h-3.5 w-3.5" />
            Limpar
          </button>
        )}
      </div>

      <div className="flex flex-col items-center gap-6 sm:flex-row">
        {/* Donut SVG */}
        <div className="relative flex h-36 w-36 shrink-0 items-center justify-center">
          <svg viewBox="0 0 140 140" className="h-full w-full -rotate-90">
            <circle
              cx="70"
              cy="70"
              r={radius}
              fill="none"
              stroke="#18181b"
              strokeWidth="16"
            />
            {counts.map((item) => {
              if (item.count === 0) return null;
              const segLen = (item.count / total) * circumference;
              const dashOffset = -offsetAcc;
              offsetAcc += segLen;
              const isSelected =
                selectedSeverity === "all" || selectedSeverity === item.id;

              return (
                <circle
                  key={item.id}
                  cx="70"
                  cy="70"
                  r={radius}
                  fill="none"
                  stroke={item.color}
                  strokeWidth="16"
                  strokeDasharray={`${segLen} ${circumference - segLen}`}
                  strokeDashoffset={dashOffset}
                  opacity={isSelected ? 1 : 0.25}
                  className="cursor-pointer transition-opacity duration-200"
                  onClick={() =>
                    onSelectSeverity(
                      selectedSeverity === item.id ? "all" : item.id
                    )
                  }
                />
              );
            })}
          </svg>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
            <span className="font-mono text-xl font-bold text-white">
              {counts.reduce((acc, item) => acc + item.count, 0)}
            </span>
            <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">
              Total
            </span>
          </div>
        </div>

        {/* Clickable breakdown bars */}
        <div className="w-full flex-1 space-y-2.5">
          {counts.map((item) => {
            const pct = Math.round((item.count / total) * 100);
            const active = selectedSeverity === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() =>
                  onSelectSeverity(active ? "all" : item.id)
                }
                className={`w-full rounded-xl border px-3 py-2 text-left transition ${
                  active
                    ? "border-zinc-600 bg-zinc-900"
                    : "border-zinc-900 bg-black/60 hover:border-zinc-800"
                }`}
              >
                <div className="mb-1 flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2">
                    <DangerMeter level={item.level} color={item.color} />
                    <span className="font-medium text-zinc-200">
                      {item.label}
                    </span>
                  </div>
                  <span className="font-mono text-zinc-300">
                    {item.count}{" "}
                    <span className="text-zinc-500">({pct}%)</span>
                  </span>
                </div>
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-zinc-900">
                  <div
                    className="h-full rounded-full transition-all duration-300"
                    style={{
                      width: `${pct}%`,
                      backgroundColor: item.color,
                    }}
                  />
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}

function DailyDangerBarChart({ dailySeries }) {
  const series = dailySeries || [];
  const maxDay = Math.max(1, ...series.map((d) => d.total || 0));

  return (
    <div className="rounded-2xl border border-zinc-900 bg-[#070709] p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-emerald-400" />
          <h2 className="text-sm font-semibold text-white">
            Histórico Diário ({series.length} dias) por Perigo
          </h2>
        </div>

        <div className="flex items-center gap-3 text-[11px] text-zinc-400">
          {SEVERITY_ORDER.map((k) => (
            <span key={k} className="inline-flex items-center gap-1">
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: SEVERITY_META[k].color }}
              />
              {SEVERITY_META[k].label}
            </span>
          ))}
        </div>
      </div>

      {series.length === 0 ? (
        <div className="flex h-40 items-center justify-center text-xs text-zinc-500">
          Sem dados diários suficientes para o gráfico.
        </div>
      ) : (
        <div className="overflow-x-auto pb-1">
          <div className="flex h-44 min-w-max items-end gap-1.5 pt-4">
            {series.map((dayItem, idx) => {
              const totalHeightPct = Math.max(
                6,
                Math.round((dayItem.total / maxDay) * 100)
              );
              const labelDay = dayItem.day.slice(5);
              const showLabel = series.length <= 16 || idx % 4 === 0 || idx === series.length - 1;

              return (
                <div
                  key={dayItem.day}
                  className="group flex w-6 flex-col items-center gap-1.5"
                  title={`${dayItem.day}: ${dayItem.total} notícias (Crítico: ${dayItem.CRITICAL}, Alto: ${dayItem.HIGH}, Médio: ${dayItem.MEDIUM}, Info: ${dayItem.INFO})`}
                >
                  <span className="font-mono text-[9px] text-zinc-500 transition group-hover:text-white">
                    {dayItem.total}
                  </span>

                  <div className="flex h-28 w-full items-end justify-center rounded-sm bg-zinc-950/80 p-0.5">
                    <div
                      className="flex w-full flex-col-reverse overflow-hidden rounded-sm"
                      style={{ height: `${totalHeightPct}%` }}
                    >
                      {SEVERITY_ORDER.slice()
                        .reverse()
                        .map((sevKey) => {
                          const val = dayItem[sevKey] || 0;
                          if (val === 0) return null;
                          const segPct = (val / Math.max(1, dayItem.total)) * 100;
                          return (
                            <div
                              key={sevKey}
                              style={{
                                height: `${segPct}%`,
                                backgroundColor: SEVERITY_META[sevKey].color,
                              }}
                            />
                          );
                        })}
                    </div>
                  </div>

                  <span className="font-mono text-[9px] text-zinc-500">
                    {showLabel ? labelDay : ""}
                  </span>
                </div>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}

export default function InlineFeedPage({
  articles,
  stats,
  selectedSeverity,
  onSelectSeverity,
  onOpenArticle,
}) {
  return (
    <div className="space-y-6">
      {/* Charts Strip */}
      <section className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <SeverityDonutChart
          bySeverity={stats?.by_severity}
          selectedSeverity={selectedSeverity}
          onSelectSeverity={onSelectSeverity}
        />
        <DailyDangerBarChart dailySeries={stats?.daily_series} />
      </section>

      {/* Inline Rows Table */}
      <section className="overflow-hidden rounded-2xl border border-zinc-900 bg-[#050507]">
        {/* Table Header (desktop) */}
        <div className="hidden grid-cols-[115px_52px_1fr_145px_145px_115px_100px_50px] items-center gap-3 border-b border-zinc-900 bg-zinc-950 px-4 py-3 font-mono text-[11px] uppercase tracking-wider text-zinc-500 md:grid">
          <span>Perigo</span>
          <span>Capa</span>
          <span>Notícia</span>
          <span>Categoria</span>
          <span>Fonte</span>
          <span>Cross-Info</span>
          <span>Data</span>
          <span className="text-right">Ler</span>
        </div>

        <div className="divide-y divide-zinc-900">
          {articles.map((article) => {
            const sev = SEVERITY_META[article.severity] || SEVERITY_META.INFO;
            const cat =
              CATEGORY_MAP[article.primary_category] || CATEGORY_MAP.software;
            const xrefCount = article.cross_ref_count || 0;

            return (
              <div
                key={article.id}
                onClick={() => onOpenArticle(article.id)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" || e.key === " ") {
                    e.preventDefault();
                    onOpenArticle(article.id);
                  }
                }}
                tabIndex={0}
                role="button"
                className="group grid cursor-pointer grid-cols-1 items-center gap-2.5 px-4 py-3 transition hover:bg-zinc-950/90 focus:bg-zinc-950 focus:outline-none md:grid-cols-[115px_52px_1fr_145px_145px_115px_100px_50px] md:gap-3"
              >
                {/* Danger Level */}
                <div className="flex items-center gap-2">
                  <DangerMeter level={sev.level} color={sev.color} />
                  <span
                    className={`rounded-md border px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${sev.badgeClass}`}
                  >
                    {sev.label}
                  </span>
                </div>

                {/* Thumbnail */}
                <div className="hidden md:block">
                  <RowThumb article={article} />
                </div>

                {/* Title + CVE */}
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium text-zinc-100 transition group-hover:text-emerald-400">
                      {article.title}
                    </span>
                    {article.cve_ids?.length > 0 && (
                      <span className="hidden shrink-0 rounded border border-emerald-500/30 bg-emerald-500/10 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300 sm:inline-block">
                        {article.cve_ids[0]}
                      </span>
                    )}
                  </div>
                </div>

                {/* Category */}
                <div className="flex items-center gap-1.5 text-xs text-zinc-300">
                  <span
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{ backgroundColor: cat.accent }}
                  />
                  <span className="truncate">{cat.label}</span>
                </div>

                {/* Source */}
                <div className="truncate text-xs text-zinc-400">
                  {article.source_name}
                </div>

                {/* Cross-Info */}
                <div>
                  {xrefCount > 0 ? (
                    <span className="inline-flex items-center gap-1 rounded-md border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] font-medium text-cyan-300">
                      <GitCompareArrows className="h-3 w-3" />
                      +{xrefCount} {xrefCount === 1 ? "fonte" : "fontes"}
                    </span>
                  ) : (
                    <span className="font-mono text-[11px] text-zinc-600">
                      1 fonte
                    </span>
                  )}
                </div>

                {/* Date */}
                <div className="font-mono text-xs text-zinc-500">
                  {formatRelativeOrDate(article.published_at)}
                </div>

                {/* Read action */}
                <div className="hidden justify-end md:flex">
                  <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-400 opacity-75 transition group-hover:opacity-100">
                    Ler
                    <ArrowUpRight className="h-3.5 w-3.5" />
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
