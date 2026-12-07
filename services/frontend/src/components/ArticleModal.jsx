import React, { useEffect, useRef, useState } from "react";
import { X, ExternalLink, Clock, User, Calendar, GitCompareArrows } from "lucide-react";
import { CATEGORY_MAP, SEVERITY_STYLES, formatFullDateTime, formatRelativeOrDate } from "../utils/categories";
import { fetchArticleDetail, getFallbackImageUrl, resolveArticleImageUrl } from "../utils/api";

export default function ArticleModal({ articleId, onClose, onSwitchArticle }) {
  const [article, setArticle] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const backdropRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  const isOpen = Boolean(articleId);

  useEffect(() => {
    if (!isOpen) return;

    const onKey = (e) => {
      if (e.key === "Escape") onCloseRef.current?.();
    };
    window.addEventListener("keydown", onKey);
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";

    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
    };
  }, [isOpen]);

  useEffect(() => {
    if (!articleId) {
      setArticle(null);
      setError(null);
      setLoading(true);
      return;
    }

    let active = true;
    setLoading(true);
    setError(null);
    if (backdropRef.current) {
      backdropRef.current.scrollTop = 0;
    }

    fetchArticleDetail(articleId)
      .then((data) => {
        if (active) {
          setArticle(data);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err.message);
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [articleId]);

  if (!articleId) return null;

  const cat = CATEGORY_MAP[article?.primary_category] || CATEGORY_MAP.software;
  const sevStyle = SEVERITY_STYLES[article?.severity] || SEVERITY_STYLES.INFO;

  return (
    <div
      ref={backdropRef}
      className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/85 p-3 backdrop-blur-md sm:p-6"
      onClick={onClose}
    >
      <div
        className="relative my-4 w-full max-w-4xl overflow-hidden rounded-2xl border border-zinc-800 bg-[#050507] shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Top bar */}
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-zinc-900 bg-[#050507]/95 px-5 py-3.5 backdrop-blur-md">
          <div className="flex items-center gap-2 text-xs text-zinc-400">
            <span className="font-mono font-semibold" style={{ color: cat.accent }}>
              {cat.label}
            </span>
            {article?.source_name && (
              <>
                <span className="text-zinc-700">•</span>
                <span>{article.source_name}</span>
              </>
            )}
          </div>

          <div className="flex items-center gap-2">
            {article?.url && (
              <a
                href={article.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1.5 rounded-lg border border-zinc-800 bg-zinc-950 px-3 py-1.5 text-xs font-medium text-zinc-300 transition hover:border-zinc-700 hover:text-white"
              >
                Fonte original
                <ExternalLink className="h-3.5 w-3.5" />
              </a>
            )}
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg border border-zinc-800 bg-zinc-950 p-1.5 text-zinc-400 transition hover:border-zinc-700 hover:text-white"
              aria-label="Fechar artigo"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>

        {loading || (!error && !article) ? (
          <div className="space-y-4 p-8">
            <div className="h-8 w-3/4 animate-pulse rounded-lg bg-zinc-900" />
            <div className="h-64 w-full animate-pulse rounded-xl bg-zinc-900" />
            <div className="h-4 w-full animate-pulse rounded bg-zinc-900" />
            <div className="h-4 w-5/6 animate-pulse rounded bg-zinc-900" />
          </div>
        ) : error ? (
          <div className="p-10 text-center text-sm text-red-400">{error}</div>
        ) : (
          <div className="p-5 sm:p-8">
            {/* Badges */}
            <div className="mb-4 flex flex-wrap items-center gap-2">
              <span
                className="rounded-md border border-zinc-800 bg-zinc-950 px-2.5 py-1 font-mono text-xs font-semibold"
                style={{ color: cat.accent }}
              >
                {cat.label}
              </span>
              {article.secondary_categories?.map((sc) => {
                const sec = CATEGORY_MAP[sc];
                if (!sec) return null;
                return (
                  <span
                    key={sc}
                    className="rounded-md border border-zinc-800 bg-zinc-950 px-2 py-1 font-mono text-[11px] text-zinc-400"
                  >
                    {sec.label}
                  </span>
                );
              })}
              {article.severity && (
                <span className={`rounded-md border px-2 py-1 font-mono text-[11px] ${sevStyle}`}>
                  {article.severity}
                </span>
              )}
              {article.cve_ids?.map((cve) => (
                <span
                  key={cve}
                  className="rounded-md border border-emerald-500/30 bg-emerald-500/10 px-2 py-1 font-mono text-[11px] text-emerald-300"
                >
                  {cve}
                </span>
              ))}
            </div>

            <h1 className="mb-4 text-2xl font-bold leading-tight tracking-tight text-white sm:text-3xl">
              {article.title}
            </h1>

            <div className="mb-6 flex flex-wrap items-center gap-4 text-xs text-zinc-400">
              <span className="inline-flex items-center gap-1.5">
                <User className="h-3.5 w-3.5 text-zinc-500" />
                {article.author || article.source_name}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Calendar className="h-3.5 w-3.5 text-zinc-500" />
                {formatFullDateTime(article.published_at)}
              </span>
              <span className="inline-flex items-center gap-1.5">
                <Clock className="h-3.5 w-3.5 text-zinc-500" />
                {article.reading_time_minutes} min de leitura
              </span>
            </div>

            {/* Hero Image */}
            <div className="mb-8 overflow-hidden rounded-xl border border-zinc-800 bg-zinc-950">
              <img
                src={resolveArticleImageUrl(article)}
                alt={article.title}
                onError={(e) => {
                  const fb = getFallbackImageUrl(article.primary_category);
                  if (e.currentTarget.src !== fb) e.currentTarget.src = fb;
                }}
                className="max-h-[420px] w-full object-cover"
              />
            </div>

            {/* Cross-Source Corroboration Panel */}
            {article.cross_refs && article.cross_refs.length > 0 && (
              <div className="mb-8 rounded-2xl border border-cyan-500/25 bg-cyan-950/15 p-4 sm:p-5">
                <div className="mb-3 flex items-center gap-2">
                  <GitCompareArrows className="h-4 w-4 text-cyan-400" />
                  <h2 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
                    Informação Cruzada de Outras Fontes ({article.cross_refs.length})
                  </h2>
                </div>
                <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                  {article.cross_refs.map((ref, idx) => {
                    const refSev = SEVERITY_STYLES[ref.severity] || SEVERITY_STYLES.INFO;
                    return (
                      <div
                        key={`${ref.source_name}-${idx}`}
                        className="flex flex-col justify-between gap-2 rounded-xl border border-zinc-800/90 bg-black/70 p-3 transition hover:border-cyan-500/40"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-[11px] font-semibold text-cyan-300">
                            {ref.source_name}
                          </span>
                          <span className={`rounded border px-1.5 py-0.5 font-mono text-[9px] ${refSev}`}>
                            {ref.severity}
                          </span>
                        </div>
                        <p className="line-clamp-2 text-xs font-medium text-zinc-200">
                          {ref.title}
                        </p>
                        <div className="flex items-center justify-between gap-2 pt-1 text-[11px]">
                          <span className="truncate font-mono text-zinc-500">
                            {ref.match_reason} • {formatRelativeOrDate(ref.published_at)}
                          </span>
                          <div className="flex shrink-0 items-center gap-2">
                            {ref.id && onSwitchArticle && (
                              <button
                                type="button"
                                onClick={() => onSwitchArticle(ref.id)}
                                className="font-medium text-emerald-400 hover:underline"
                              >
                                Ler aqui
                              </button>
                            )}
                            <a
                              href={ref.url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="inline-flex items-center gap-0.5 text-zinc-400 hover:text-white"
                            >
                              <ExternalLink className="h-3 w-3" />
                            </a>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Full Article Content */}
            {article.content_html ? (
              <div
                className="article-prose prose prose-invert max-w-none prose-headings:font-semibold prose-headings:text-white prose-p:leading-relaxed prose-p:text-zinc-300 prose-li:text-zinc-300 prose-strong:text-white"
                dangerouslySetInnerHTML={{ __html: article.content_html }}
              />
            ) : (
              <div className="space-y-4 text-base leading-relaxed text-zinc-300">
                <p>{article.content_text || article.summary}</p>
              </div>
            )}

            <div className="mt-10 flex flex-wrap items-center justify-between gap-4 border-t border-zinc-900 pt-6">
              <span className="text-xs text-zinc-500">
                Fonte: {article.source_name} ({article.source_domain})
              </span>
              <a
                href={article.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-2 rounded-xl bg-emerald-500 px-4 py-2 text-sm font-semibold text-black transition hover:bg-emerald-400"
              >
                Abrir artigo na fonte original
                <ExternalLink className="h-4 w-4" />
              </a>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
