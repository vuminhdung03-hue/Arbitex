import { formatGapPct, formatPct } from "../../api/client";
import type { Signal } from "../../api/signals";
import { ExchangeBadge } from "../common/ExchangeBadge";

interface SignalPriceGapProps {
  signal: Signal;
  /** Show gap + est. profit line (default true). */
  showSummary?: boolean;
}

function yesPrice(value: string): number {
  return parseFloat(value);
}

export function SignalPriceGap({ signal, showSummary = true }: SignalPriceGapProps) {
  if (!signal.market_b || signal.type === "overround") {
    return (
      <div className="flex flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <ExchangeBadge exchange={signal.market_a.exchange} />
          <span className="font-mono text-text-primary">
            YES {formatPct(signal.market_a.yes_price)} · NO {formatPct(signal.market_a.no_price)}
          </span>
        </div>
        {showSummary ? (
          <p className="text-sm font-medium font-mono text-text-over">
            {formatGapPct(signal.gap_pct)} overround
          </p>
        ) : null}
      </div>
    );
  }

  const aYes = yesPrice(signal.market_a.yes_price);
  const bYes = yesPrice(signal.market_b.yes_price);
  const aHigher = aYes >= bYes;

  return (
    <div className="flex flex-col gap-2">
      <div className="grid gap-1.5 sm:grid-cols-2">
        <div
          className={`rounded-md border px-2.5 py-2 ${
            aHigher ? "border-text-arb/40 bg-arb-bg/30" : "border-default bg-surface-raised/50"
          }`}
        >
          <div className="mb-1 flex items-center gap-1.5">
            <ExchangeBadge exchange={signal.market_a.exchange} />
            {aHigher ? (
              <span className="text-2xs uppercase tracking-wide text-text-arb">higher</span>
            ) : null}
          </div>
          <p className="line-clamp-2 text-2xs leading-snug text-text-secondary">
            {signal.market_a.question}
          </p>
          <p className="mt-1 font-mono text-sm text-text-primary">
            YES {formatPct(signal.market_a.yes_price)}
          </p>
        </div>
        <div
          className={`rounded-md border px-2.5 py-2 ${
            !aHigher ? "border-text-arb/40 bg-arb-bg/30" : "border-default bg-surface-raised/50"
          }`}
        >
          <div className="mb-1 flex items-center gap-1.5">
            <ExchangeBadge exchange={signal.market_b.exchange} />
            {!aHigher ? (
              <span className="text-2xs uppercase tracking-wide text-text-arb">higher</span>
            ) : null}
          </div>
          <p className="line-clamp-2 text-2xs leading-snug text-text-secondary">
            {signal.market_b.question}
          </p>
          <p className="mt-1 font-mono text-sm text-text-primary">
            YES {formatPct(signal.market_b.yes_price)}
          </p>
        </div>
      </div>
      {showSummary ? (
        <p className="text-sm font-medium font-mono text-text-arb">
          {formatGapPct(signal.gap_pct)} gap
          {signal.implied_profit_pct != null ? (
            <span className="text-text-secondary">
              {" "}
              · est. {formatGapPct(signal.implied_profit_pct)} profit
            </span>
          ) : null}
        </p>
      ) : null}
    </div>
  );
}
