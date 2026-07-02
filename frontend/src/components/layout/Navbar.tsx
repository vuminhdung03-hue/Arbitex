import { useEffect, useState } from "react";
import { NavLink } from "react-router-dom";
import { getSystemHealth, lastCompletedMarketsIngestion } from "../../api/insights";
import { useSignalsContext } from "../../context/SignalsContext";
import { usePolling } from "../../hooks/usePolling";

const NAV_LINKS = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/markets", label: "Markets", end: false },
  { to: "/history", label: "History", end: false },
  { to: "/insights", label: "Insights", end: false },
] as const;

const POLL_MS = 30_000;

function linkClass({ isActive }: { isActive: boolean }) {
  return isActive
    ? "text-sm font-medium text-text-accent"
    : "text-sm font-medium text-text-secondary hover:text-text-primary";
}

export function Navbar() {
  const { connected } = useSignalsContext();
  const [lastIngestionAt, setLastIngestionAt] = useState<Date | null>(null);
  const [secondsAgo, setSecondsAgo] = useState(0);

  usePolling(async (isStale) => {
    try {
      const groups = await getSystemHealth();
      const run = lastCompletedMarketsIngestion(groups);
      if (!isStale()) {
        setLastIngestionAt(run?.completed_at ? new Date(run.completed_at) : null);
      }
    } catch {
      // ponytail: indicator falls back to reconnecting state
    }
  }, POLL_MS);

  useEffect(() => {
    const tick = setInterval(() => {
      if (lastIngestionAt) {
        setSecondsAgo(Math.floor((Date.now() - lastIngestionAt.getTime()) / 1000));
      }
    }, 1000);
    return () => clearInterval(tick);
  }, [lastIngestionAt]);

  return (
    <header className="h-12 border-b border-default bg-surface-raised px-5">
      <div className="mx-auto flex h-full max-w-[1440px] items-center justify-between">
        <div className="flex items-center gap-8">
          <div className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-text-success" />
            <span className="text-base font-medium text-text-primary">Arbitex</span>
          </div>
          <nav className="flex items-center gap-5">
            {NAV_LINKS.map(({ to, label, end }) => (
              <NavLink key={to} to={to} end={end} className={linkClass}>
                {label}
              </NavLink>
            ))}
          </nav>
        </div>
        {!connected ? (
          <span className="animate-blink text-xs text-text-muted">
            <span className="mr-1">○</span>
            Reconnecting...
          </span>
        ) : lastIngestionAt ? (
          <span className="text-xs text-text-success">
            <span className="mr-1">●</span>
            Live — {secondsAgo}s ago
          </span>
        ) : (
          <span className="text-xs text-text-success">
            <span className="mr-1">●</span>
            Live
          </span>
        )}
      </div>
    </header>
  );
}
