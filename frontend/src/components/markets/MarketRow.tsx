import { formatMarketClose, formatPct, formatVolume, toSentenceCase } from "../../api/client";
import type { Market } from "../../api/markets";
import { ExchangeBadge } from "../common/ExchangeBadge";

interface MarketRowProps {
  market: Market;
  onClick: () => void;
}

export function MarketRow({ market, onClick }: MarketRowProps) {
  return (
    <div
      className="flex cursor-pointer items-center gap-4 border-b border-default py-2 hover:bg-surface-hover"
      onClick={onClick}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          onClick();
        }
      }}
    >
      <div className="w-24 shrink-0">
        <ExchangeBadge exchange={market.exchange} />
      </div>
      <p className="min-w-0 flex-1 truncate text-sm text-text-primary">{market.question}</p>
      <p className="w-24 shrink-0 text-xs capitalize text-text-secondary">
        {market.category ? toSentenceCase(market.category) : "—"}
      </p>
      <p className="w-16 shrink-0 text-right text-sm font-medium font-mono text-text-primary">
        {formatPct(market.yes_price)}
      </p>
      <p className="w-16 shrink-0 text-right text-sm font-medium font-mono text-text-primary">
        {formatPct(market.no_price)}
      </p>
      <p className="w-20 shrink-0 text-right text-sm font-medium font-mono text-text-primary">
        {formatVolume(market.volume_24h)}
      </p>
      <div className="w-28 shrink-0 text-right">
        {market.resolved_outcome ? (
          <span className="rounded-pill bg-surface-raised px-2 py-0.5 text-2xs text-text-secondary">
            Resolved: {market.resolved_outcome}
          </span>
        ) : market.closes_at ? (
          <span className="text-2xs text-text-muted">{formatMarketClose(market.closes_at)}</span>
        ) : null}
      </div>
    </div>
  );
}
