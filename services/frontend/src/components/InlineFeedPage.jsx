import React, { useMemo, useState } from "react";
import { ArrowUpRight, AlertTriangle, BarChart3, FilterX, GitCompareArrows, CalendarRange } from "lucide-react";
import {
  CATEGORY_MAP,
  SEVERITY_META,
  SEVERITY_ORDER,
  formatRelativeOrDate,
} from "../utils/categories";
import { getFallbackImageUrl, resolveArticleImageUrl } from "../utils/api";

const MONTH_NAMES_PT = [
  "Jan", "Fev", "Mar", "Abr", "Mai", "Jun",
  "Jul", "Ago", "Set", "Out", "Nov", "Dez",
];

function formatBucketLabel(key, scale) {
  if (scale === "year") return key;
  if (scale === "month") {
    const [yr, mo] = key.split("-");
    const idx = parseInt(mo, 10) - 1;
    const mName = MONTH_NAMES_PT[idx] || mo;
    return `${mName} ${yr.slice(2)}`;
  }
  return key.slice(5); // MM-DD
}

function formatBucketFull(key, scale) {
  if (scale === "year") return `Ano ${key}`;
  if (scale === "month") {
    const [yr, mo] = key.split("-");
    const idx = parseInt(mo, 10) - 1;
    const mName = MONTH_NAMES_PT[idx] || mo;
    return `${mName} ${yr}`;
  }
  return key;
}

function aggregateSeries(dailySeries, scale) {
  if (!dailySeries || dailySeries.length === 0) return [];
  const buckets = new Map();

  for (const item of dailySeries) {
    const dayStr = item.day || "";
    if (!dayStr) continue;
    const key =
      scale === "year"
        ? dayStr.slice(0, 4)
        : scale === "month"
        ? dayStr.slice(0, 7)
        : dayStr;

    if (!buckets.has(key)) {
      buckets.set(key, {
        key,
        label: formatBucketLabel(key, scale),
        fullLabel: formatBucketFull(key, scale),
        total: 0,
        CRITICAL: 0,
        HIGH: 0,
        MEDIUM: 0,
        INFO: 0,
      });
    }
    const b = buckets.get(key);
    b.total += item.total || 0;
    b.CRITICAL += item.CRITICAL || 0;
    b.HIGH += item.HIGH || 0;
    b.MEDIUM += item.MEDIUM || 0;
    b.INFO += item.INFO || 0;
  }

  return Array.from(buckets.values());
}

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

function SeverityDonutChart({
  bySeverity,
  periodLabel,
  hasCustomPeriod,
  onResetPeriod,
  selectedSeverity,
  onSelectSeverity,
}) {
  const counts = SEVERITY_ORDER.map((key) => ({
    ...SEVERITY_META[key],
    count: bySeverity?.[key] || 0,
  }));
  const rawTotal = counts.reduce((acc, item) => acc + item.count, 0);
  const total = rawTotal || 1;

  const radius = 54;
  const circumference = 2 * Math.PI * radius;
  let offsetAcc = 0;

  return (
    <div className="rounded-2xl border border-zinc-900 bg-[#070709] p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <AlertTriangle className="h-4 w-4 text-red-400" />
          <div>
            <h2 className="text-sm font-semibold text-white">
              Distribuição por Nível de Perigo
            </h2>
            <p className="font-mono text-[11px] text-zinc-500">{periodLabel}</p>
          </div>
        </div>
        <div className="flex items-center gap-1.5">
          {hasCustomPeriod && (
            <button
              type="button"
              onClick={onResetPeriod}
              className="inline-flex items-center gap-1 rounded-lg border border-zinc-800 bg-zinc-950 px-2.5 py-1 text-xs text-zinc-300 hover:border-zinc-700 hover:text-white"
            >
              Ver Tudo
            </button>
          )}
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
              {rawTotal}
            </span>
            <span className="font-mono text-[10px] uppercase tracking-wider text-zinc-500">
              Total
            </span>
          </div>
        </div>

        {/* Clickable breakdown bars */}
        <div className="w-full flex-1 space-y-2.5">
          {counts.map((item) => {
            const pct = rawTotal > 0 ? Math.round((item.count / total) * 100) : 0;
            const active = selectedSeverity === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectSeverity(active ? "all" : item.id)}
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

function TimelineDangerBarChart({
  series,
  scale,
  selectedBucketKey,
  onSelectBucket,
}) {
  const maxVal = Math.max(1, ...series.map((d) => d.total || 0));
  const scaleTitle =
    scale === "year" ? "por Ano" : scale === "month" ? "por Mês" : "por Dia";

  return (
    <div className="rounded-2xl border border-zinc-900 bg-[#070709] p-5">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BarChart3 className="h-4 w-4 text-emerald-400" />
          <div>
            <h2 className="text-sm font-semibold text-white">
              Evolução {scaleTitle} ({series.length}) por Nível de Perigo
            </h2>
            <p className="font-mono text-[11px] text-zinc-500">
              Clica numa barra para inspecionar o período no gráfico ao lado
            </p>
          </div>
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
          Sem dados suficientes para o gráfico.
        </div>
      ) : (
        <div className="overflow-x-auto pb-1">
          <div
            className={`flex h-44 items-end pt-4 ${
              scale === "day" ? "min-w-max gap-1.5" : "w-full justify-around gap-3"
            }`}
          >
            {series.map((bucket, idx) => {
              const totalHeightPct = Math.max(
                6,
                Math.round((bucket.total / maxVal) * 100)
              );
              const showLabel =
                scale !== "day" ||
                series.length <= 16 ||
                idx % 4 === 0 ||
                idx === series.length - 1;
              const isSelected = selectedBucketKey === bucket.key;

              return (
                <button
                  key={bucket.key}
                  type="button"
                  onClick={() =>
                    onSelectBucket(isSelected ? null : bucket.key)
                  }
                  className={`group flex flex-col items-center gap-1.5 rounded-lg p-1 transition focus:outline-none ${
                    scale === "day"
                      ? "w-7"
                      : scale === "month"
                      ? "min-w-[56px] max-w-[90px] flex-1"
                      : "min-w-[72px] max-w-[120px] flex-1"
                  } ${
                    isSelected
                      ? "bg-zinc-900 ring-1 ring-emerald-500/60"
                      : "hover:bg-zinc-950"
                  }`}
                  title={`${bucket.fullLabel}: ${bucket.total} notícias (Crítico: ${bucket.CRITICAL}, Alto: ${bucket.HIGH}, Médio: ${bucket.MEDIUM}, Info: ${bucket.INFO})`}
                >
                  <span className="font-mono text-[10px] text-zinc-400 transition group-hover:text-white">
                    {bucket.total}
                  </span>

                  <div className="flex h-28 w-full items-end justify-center rounded-sm bg-zinc-950/90 p-0.5">
                    <div
                      className="flex w-full flex-col-reverse overflow-hidden rounded-sm transition-all duration-300"
                      style={{ height: `${totalHeightPct}%` }}
                    >
                      {SEVERITY_ORDER.slice()
                        .reverse()
                        .map((sevKey) => {
                          const val = bucket[sevKey] || 0;
                          if (val === 0) return null;
                          const segPct =
                            (val / Math.max(1, bucket.total)) * 100;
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

                  <span className="whitespace-nowrap font-mono text-[10px] text-zinc-500">
                    {showLabel ? bucket.label : ""}
                  </span>
                </button>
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
  const [chartScale, setChartScale] = useState("day"); // "day" | "month" | "year"
  const [selectedBucketKey, setSelectedBucketKey] = useState(null);

  const aggregatedSeries = useMemo(
    () => aggregateSeries(stats?.daily_series || [], chartScale),
    [stats?.daily_series, chartScale]
  );

  const activeBucket = useMemo(
    () =>
      selectedBucketKey
        ? aggregatedSeries.find((b) => b.key === selectedBucketKey) || null
        : null,
    [aggregatedSeries, selectedBucketKey]
  );

  const donutCounts = activeBucket
    ? {
        CRITICAL: activeBucket.CRITICAL,
        HIGH: activeBucket.HIGH,
        MEDIUM: activeBucket.MEDIUM,
        INFO: activeBucket.INFO,
      }
    : stats?.by_severity;

  const periodLabel = activeBucket
    ? `Período selecionado: ${activeBucket.fullLabel}`
    : chartScale === "year"
    ? "Todo o arquivo (escala anual)"
    : chartScale === "month"
    ? "Todo o arquivo (escala mensal)"
    : "Todo o arquivo (escala diária)";

  const handleScaleChange = (newScale) => {
    setChartScale(newScale);
    setSelectedBucketKey(null);
  };

  return (
    <div className="space-y-6">
      {/* Chart Scale Switcher */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-zinc-900 bg-[#070709] px-4 py-3">
        <div className="flex items-center gap-2 text-xs text-zinc-400">
          <CalendarRange className="h-4 w-4 text-emerald-400" />
          <span className="font-medium text-zinc-200">
            Escala dos Gráficos:
          </span>
          <span className="hidden text-zinc-500 sm:inline">
            Alterna entre visualização diária, mensal ou anual
          </span>
        </div>

        <div
          className="inline-flex items-center rounded-xl border border-zinc-800 bg-black p-1"
          role="group"
          aria-label="Escala dos gráficos"
        >
          {[
            { id: "day", label: "Dia" },
            { id: "month", label: "Mês" },
            { id: "year", label: "Ano" },
          ].map((opt) => (
            <button
              key={opt.id}
              type="button"
              onClick={() => handleScaleChange(opt.id)}
              className={`rounded-lg px-3.5 py-1.5 font-mono text-xs font-medium transition ${
                chartScale === opt.id
                  ? "bg-emerald-500 text-black"
                  : "text-zinc-400 hover:text-white"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Charts Strip */}
      <section className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <SeverityDonutChart
          bySeverity={donutCounts}
          periodLabel={periodLabel}
          hasCustomPeriod={Boolean(activeBucket)}
          onResetPeriod={() => setSelectedBucketKey(null)}
          selectedSeverity={selectedSeverity}
          onSelectSeverity={onSelectSeverity}
        />
        <TimelineDangerBarChart
          series={aggregatedSeries}
          scale={chartScale}
          selectedBucketKey={selectedBucketKey}
          onSelectBucket={setSelectedBucketKey}
        />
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
