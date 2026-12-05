import React, { useState } from "react";
import { Clock, ArrowUpRight, GitCompareArrows } from "lucide-react";
import { CATEGORY_MAP, SEVERITY_STYLES, formatRelativeOrDate } from "../utils/categories";
import { getFallbackImageUrl, resolveArticleImageUrl } from "../utils/api";

export default function NewsCard({ article, onOpen }) {
  const fallbackImg = getFallbackImageUrl(article.primary_category || "software");
  const [imgSrc, setImgSrc] = useState(() => resolveArticleImageUrl(article));
  const cat = CATEGORY_MAP[article.primary_category] || CATEGORY_MAP.software;
  const sevStyle = SEVERITY_STYLES[article.severity] || SEVERITY_STYLES.INFO;

  return (
    <article
      onClick={() => onOpen(article.id)}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onOpen(article.id);
        }
      }}
      tabIndex={0}
      role="button"
      className="group flex cursor-pointer flex-col overflow-hidden rounded-2xl border border-zinc-900 bg-[#070709] transition duration-200 hover:-translate-y-0.5 hover:border-zinc-700 focus:outline-none focus:ring-2 focus:ring-emerald-500/50"
    >
      {/* Image guaranteed for every card */}
      <div className="relative aspect-[16/9] w-full overflow-hidden bg-zinc-950">
        <img
          src={imgSrc}
          alt={article.title}
          loading="lazy"
          onError={() => {
            if (imgSrc !== fallbackImg) setImgSrc(fallbackImg);
          }}
          className="h-full w-full object-cover transition duration-500 group-hover:scale-[1.03]"
        />
        <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-[#070709] via-transparent to-black/20" />

        <div className="absolute left-3 top-3 flex flex-wrap items-center gap-1.5">
          <span
            className="rounded-md border border-black/40 bg-black/80 px-2.5 py-1 font-mono text-[11px] font-semibold backdrop-blur-sm"
            style={{ color: cat.accent }}
          >
            {cat.label}
          </span>
          {article.severity && article.severity !== "INFO" && (
            <span
              className={`rounded-md border px-2 py-1 font-mono text-[10px] font-semibold backdrop-blur-sm ${sevStyle}`}
            >
              {article.severity}
            </span>
          )}
          {(article.cross_ref_count || 0) > 0 && (
            <span className="inline-flex items-center gap-1 rounded-md border border-cyan-500/40 bg-black/80 px-2 py-1 font-mono text-[10px] font-semibold text-cyan-300 backdrop-blur-sm">
              <GitCompareArrows className="h-3 w-3" />
              +{article.cross_ref_count} {article.cross_ref_count === 1 ? "fonte" : "fontes"}
            </span>
          )}
        </div>
      </div>

      {/* Card Body */}
      <div className="flex flex-1 flex-col justify-between p-5">
        <div>
          <div className="mb-2 flex items-center justify-between gap-2 text-xs text-zinc-500">
            <span className="truncate font-medium text-zinc-400">
              {article.source_name}
            </span>
            <span className="shrink-0 font-mono">
              {formatRelativeOrDate(article.published_at)}
            </span>
          </div>

          <h2 className="mb-2.5 line-clamp-2 text-base font-semibold leading-snug text-zinc-100 transition group-hover:text-emerald-400">
            {article.title}
          </h2>

          <p className="line-clamp-3 text-sm leading-relaxed text-zinc-400">
            {article.summary}
          </p>
        </div>

        <div className="mt-4 flex items-center justify-between border-t border-zinc-900 pt-3.5">
          <div className="flex items-center gap-2 text-xs text-zinc-500">
            <Clock className="h-3.5 w-3.5" />
            <span>{article.reading_time_minutes || 2} min de leitura</span>
            {article.cve_ids?.length > 0 && (
              <span className="rounded border border-zinc-800 bg-zinc-950 px-1.5 py-0.5 font-mono text-[10px] text-zinc-300">
                {article.cve_ids[0]}
              </span>
            )}
          </div>

          <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-400 opacity-85 transition group-hover:opacity-100">
            Ler tudo
            <ArrowUpRight className="h-3.5 w-3.5" />
          </span>
        </div>
      </div>
    </article>
  );
}
