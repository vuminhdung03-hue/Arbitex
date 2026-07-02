const API_BASE = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";

function authHeaders(): HeadersInit {
  const token =
    import.meta.env.VITE_ANALYSIS_AUTH_TOKEN ??
    import.meta.env.VITE_WS_AUTH_TOKEN ??
    "";
  return token ? { "X-Auth-Token": token } : {};
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  const auth = authHeaders();
  for (const [key, value] of Object.entries(auth)) {
    if (!headers.has(key)) headers.set(key, value);
  }
  const res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    throw new Error(`API ${path} failed: ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export function todayUtc(): string {
  return new Date().toISOString().slice(0, 10);
}

export function formatRelativeTime(iso: string | null): string {
  if (!iso) return "—";
  const seconds = Math.floor((Date.now() - new Date(iso).getTime()) / 1000);
  if (seconds < 60) return `${seconds}s ago`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h ago`;
  return `${Math.floor(hours / 24)}d ago`;
}

/** Human label for market close / resolution deadline. */
export function formatMarketClose(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  const ms = d.getTime() - Date.now();
  if (ms <= 0) return "Closed";
  const hours = Math.ceil(ms / 3_600_000);
  if (hours < 24) return `in ${hours}h`;
  const days = Math.ceil(ms / 86_400_000);
  if (days <= 14) return `in ${days}d`;
  return d.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: d.getFullYear() !== new Date().getFullYear() ? "numeric" : undefined,
  });
}

export function exchangeShortName(exchange: string): string {
  if (exchange === "polymarket") return "Poly";
  if (exchange === "kalshi") return "Kalshi";
  return exchange;
}

export function formatPct(value: string | number | null | undefined): string {
  if (value == null) return "—";
  const n = typeof value === "string" ? parseFloat(value) : value;
  if (Number.isNaN(n)) return "—";
  return `${(n * 100).toFixed(1)}%`;
}

/** gap_pct / implied_profit_pct are already percent points (15 = 15%), not 0–1 fractions. */
export function formatGapPct(value: string | number | null | undefined): string {
  if (value == null) return "—";
  const n = typeof value === "string" ? parseFloat(value) : value;
  if (Number.isNaN(n)) return "—";
  return `${n.toFixed(1)}%`;
}

export function formatVolume(value: string | number | null | undefined): string {
  if (value == null) return "—";
  const n = typeof value === "string" ? parseFloat(value) : value;
  if (Number.isNaN(n)) return "—";
  if (n >= 1_000_000) return `$${(n / 1_000_000).toFixed(1)}M`;
  if (n >= 1_000) return `$${(n / 1_000).toFixed(1)}K`;
  return `$${n.toFixed(0)}`;
}

export function formatChartTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export function toSentenceCase(value: string): string {
  const spaced = value.replace(/_/g, " ");
  return spaced.charAt(0).toUpperCase() + spaced.slice(1);
}

export function metricColorClass(value: number): string {
  if (value > 0.7) return "text-text-arb";
  if (value >= 0.5) return "text-text-over";
  return "text-text-danger";
}

export function metricBarColor(value: number): string {
  if (value > 0.7) return "#34d399";
  if (value >= 0.5) return "#fbbf24";
  return "#f87171";
}

export function formatDuration(started: string, completed: string | null): string {
  if (!completed) return "—";
  const secs = Math.floor(
    (new Date(completed).getTime() - new Date(started).getTime()) / 1000,
  );
  const mins = Math.floor(secs / 60);
  const rem = secs % 60;
  if (mins > 0) return `${mins}m ${rem}s`;
  return `${secs}s`;
}

export function wsSignalsUrl(): string {
  const base = import.meta.env.VITE_API_BASE ?? "http://localhost:8000";
  const wsBase = base.replace(/^http/, "ws");
  const token = import.meta.env.VITE_WS_AUTH_TOKEN ?? "";
  return `${wsBase}/ws/signals?token=${encodeURIComponent(token)}`;
}
