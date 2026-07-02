import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { formatMarketClose, formatPct, formatVolume, toSentenceCase } from "../api/client";
import { getMarket, type MarketDetail } from "../api/markets";
import { PriceChart } from "../components/charts/PriceChart";
import { ExchangeBadge } from "../components/common/ExchangeBadge";

export function MarketDetail() {
  const { id } = useParams<{ id: string }>();
  const [market, setMarket] = useState<MarketDetail | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    if (!id) return;
    let cancelled = false;
    getMarket(id)
      .then((data) => {
        if (!cancelled) setMarket(data);
      })
      .catch(() => {
        if (!cancelled) setError(true);
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  if (error) {
    return (
      <div className="flex flex-col gap-4">
        <Link to="/markets" className="text-sm text-text-accent hover:underline">
          ← Back to markets
        </Link>
        <p className="text-sm text-text-secondary">Market not found</p>
      </div>
    );
  }

  if (!market) {
    return (
      <div className="flex flex-col gap-3">
        <div className="h-6 w-32 animate-pulse rounded bg-surface-raised" />
        <div className="h-40 animate-pulse rounded-lg bg-surface-raised" />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-5">
      <Link to="/markets" className="text-sm text-text-accent hover:underline">
        ← Back to markets
      </Link>

      <div className="rounded-lg border border-default bg-surface p-5">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <ExchangeBadge exchange={market.exchange} />
          {market.category ? (
            <span className="text-xs capitalize text-text-secondary">
              {toSentenceCase(market.category)}
            </span>
          ) : null}
          {market.resolved_outcome ? (
            <span className="rounded-pill bg-surface-raised px-2 py-0.5 text-2xs text-text-secondary">
              Resolved: {market.resolved_outcome}
            </span>
          ) : market.closes_at ? (
            <span className="text-xs text-text-muted">
              Closes {formatMarketClose(market.closes_at)}
            </span>
          ) : null}
        </div>
        <h1 className="mb-4 text-lg font-medium text-text-primary">{market.question}</h1>
        <div className="flex flex-wrap gap-6">
          <div>
            <p className="text-xs uppercase tracking-wider text-text-muted">YES</p>
            <p className="text-sm font-medium font-mono text-text-primary">
              {formatPct(market.yes_price)}
            </p>
          </div>
          <div>
            <p className="text-xs uppercase tracking-wider text-text-muted">NO</p>
            <p className="text-sm font-medium font-mono text-text-primary">
              {formatPct(market.no_price)}
            </p>
          </div>
          <div>
            <p className="text-xs uppercase tracking-wider text-text-muted">24h Volume</p>
            <p className="text-sm font-medium font-mono text-text-primary">
              {formatVolume(market.volume_24h)}
            </p>
          </div>
          <div>
            <p className="text-xs uppercase tracking-wider text-text-muted">Status</p>
            <p className="text-sm text-text-primary">
              {market.is_active ? "Active" : "Inactive"}
            </p>
          </div>
        </div>
      </div>

      <div className="rounded-lg border border-default bg-surface p-5">
        <h2 className="mb-4 text-base font-medium text-text-primary">Price history</h2>
        <PriceChart snapshots={market.price_history} />
      </div>
    </div>
  );
}
