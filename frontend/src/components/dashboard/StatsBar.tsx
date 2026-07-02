import { useState } from "react";
import { formatGapPct, formatRelativeTime } from "../../api/client";
import { getMarketsTotal } from "../../api/markets";
import { getAvgArbGapToday, getSignalsTodayCount } from "../../api/signals";
import { getSystemHealth, lastCompletedMarketsIngestion } from "../../api/insights";
import { usePolling } from "../../hooks/usePolling";
import { StatCard } from "./StatCard";

const POLL_MS = 30_000;

interface Stats {
  markets: number;
  signals: number;
  avgGap: number | null;
  lastIngestion: string | null;
}

async function fetchStats(): Promise<Stats> {
  const [markets, signals, avgGap, system] = await Promise.all([
    getMarketsTotal(),
    getSignalsTodayCount("arb"),
    getAvgArbGapToday(),
    getSystemHealth(),
  ]);
  const run = lastCompletedMarketsIngestion(system);
  return {
    markets,
    signals,
    avgGap,
    lastIngestion: run?.completed_at ?? null,
  };
}

export function StatsBar() {
  const [stats, setStats] = useState<Stats | null>(null);

  usePolling(async (isStale) => {
    try {
      const data = await fetchStats();
      if (!isStale()) setStats(data);
    } catch {
      // ponytail: stats bar stays on last good values; no error UI in F18
    }
  }, POLL_MS);

  const avgGapDisplay =
    stats?.avgGap != null ? formatGapPct(stats.avgGap) : "—";

  return (
    <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
      <StatCard label="Markets Tracked" value={stats ? String(stats.markets) : "—"} />
      <StatCard label="Active Signals" value={stats ? String(stats.signals) : "—"} sub="today" />
      <StatCard label="Avg Arb Gap" value={avgGapDisplay} sub="today" />
      <StatCard
        label="Last Ingestion"
        value={stats ? formatRelativeTime(stats.lastIngestion) : "—"}
      />
    </div>
  );
}
