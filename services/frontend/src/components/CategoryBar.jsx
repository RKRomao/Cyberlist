import React from "react";
import { CATEGORIES } from "../utils/categories";

export default function CategoryBar({ selectedCategory, onSelectCategory, stats }) {
  const counts = stats?.by_category || {};
  const totalCount = stats?.total_count ?? 0;

  return (
    <div className="border-b border-zinc-900 bg-black">
      <div className="mx-auto max-w-7xl px-4 py-3 sm:px-6 lg:px-8">
        <div className="flex items-center gap-2 overflow-x-auto pb-1">
          {CATEGORIES.map((cat) => {
            const isActive = selectedCategory === cat.id;
            const count = cat.id === "all" ? totalCount : counts[cat.id] || 0;
            return (
              <button
                key={cat.id}
                type="button"
                onClick={() => onSelectCategory(cat.id)}
                className={`inline-flex shrink-0 items-center gap-2 rounded-full border px-3.5 py-1.5 text-xs font-medium transition ${
                  isActive
                    ? "border-zinc-200 bg-zinc-100 text-black"
                    : "border-zinc-800/90 bg-zinc-950 text-zinc-400 hover:border-zinc-700 hover:text-zinc-100"
                }`}
              >
                <span
                  className="h-1.5 w-1.5 rounded-full"
                  style={{ backgroundColor: isActive ? "#000000" : cat.accent }}
                />
                <span>{cat.label}</span>
                <span
                  className={`font-mono text-[11px] ${
                    isActive ? "text-zinc-700" : "text-zinc-600"
                  }`}
                >
                  {count}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
