export const CATEGORIES = [
  { id: "all", label: "Todas", accent: "#e4e4e7" },
  { id: "frontend", label: "Frontend", accent: "#38bdf8" },
  { id: "backend", label: "Backend", accent: "#a855f7" },
  { id: "hardware", label: "Hardware", accent: "#f59e0b" },
  { id: "software", label: "Software", accent: "#10b981" },
  { id: "cloud", label: "Cloud & DevSecOps", accent: "#06b6d4" },
  { id: "network", label: "Rede & Infra", accent: "#6366f1" },
  { id: "malware", label: "Malware & Ameaças", accent: "#ef4444" },
  { id: "ai_crypto", label: "IA & Criptografia", accent: "#ec4899" },
];

export const CATEGORY_MAP = Object.fromEntries(
  CATEGORIES.map((c) => [c.id, c])
);

export const SEVERITY_ORDER = ["CRITICAL", "HIGH", "MEDIUM", "INFO"];

export const SEVERITY_META = {
  CRITICAL: {
    id: "CRITICAL",
    label: "Crítico",
    color: "#ef4444",
    level: 4,
    badgeClass: "border-red-500/40 bg-red-500/15 text-red-400",
  },
  HIGH: {
    id: "HIGH",
    label: "Alto",
    color: "#f97316",
    level: 3,
    badgeClass: "border-orange-500/40 bg-orange-500/15 text-orange-400",
  },
  MEDIUM: {
    id: "MEDIUM",
    label: "Médio",
    color: "#eab308",
    level: 2,
    badgeClass: "border-amber-500/40 bg-amber-500/15 text-amber-300",
  },
  INFO: {
    id: "INFO",
    label: "Info",
    color: "#71717a",
    level: 1,
    badgeClass: "border-zinc-700 bg-zinc-900 text-zinc-400",
  },
};

export const SEVERITY_STYLES = {
  CRITICAL: SEVERITY_META.CRITICAL.badgeClass,
  HIGH: SEVERITY_META.HIGH.badgeClass,
  MEDIUM: SEVERITY_META.MEDIUM.badgeClass,
  INFO: SEVERITY_META.INFO.badgeClass,
};

export function formatRelativeOrDate(iso) {
  if (!iso) return "";
  const dt = new Date(iso);
  const diffMin = Math.floor((Date.now() - dt.getTime()) / 60000);
  if (diffMin >= 0 && diffMin < 60) return `há ${Math.max(1, diffMin)} min`;
  const diffH = Math.floor(diffMin / 60);
  if (diffH >= 1 && diffH < 24) return `há ${diffH}h`;
  return dt.toLocaleDateString("pt-PT", {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });
}

export function formatFullDateTime(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("pt-PT", {
    day: "2-digit",
    month: "long",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}
