import React from "react";
import { CheckCircle2, ArrowUp } from "lucide-react";

export default function EndOfFeed({ totalCount }) {
  const scrollToTop = () => {
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  return (
    <div className="my-12 flex flex-col items-center justify-center px-4 text-center">
      <div className="flex w-full max-w-2xl items-center gap-4">
        <div className="h-px flex-1 bg-gradient-to-r from-transparent via-zinc-800 to-zinc-700" />
        <div className="inline-flex items-center gap-2 rounded-full border border-zinc-800 bg-zinc-950 px-4 py-1.5 font-mono text-xs font-semibold uppercase tracking-widest text-emerald-400">
          <CheckCircle2 className="h-4 w-4" />
          Fim do Feed
        </div>
        <div className="h-px flex-1 bg-gradient-to-l from-transparent via-zinc-800 to-zinc-700" />
      </div>

      <p className="mt-4 text-sm text-zinc-400">
        Todas as{" "}
        <span className="font-mono font-semibold text-zinc-200">{totalCount}</span>{" "}
        notícias deste filtro foram carregadas. Não existem mais artigos abaixo.
      </p>

      <button
        type="button"
        onClick={scrollToTop}
        className="mt-4 inline-flex items-center gap-1.5 rounded-xl border border-zinc-800 bg-zinc-950 px-4 py-2 text-xs font-medium text-zinc-300 transition hover:border-zinc-700 hover:text-white"
      >
        <ArrowUp className="h-3.5 w-3.5" />
        Voltar ao topo
      </button>
    </div>
  );
}
