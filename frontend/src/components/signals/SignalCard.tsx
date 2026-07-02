import { useCallback, useEffect, useState } from "react";
import {
  exchangeShortName,
  formatMarketClose,
  formatRelativeTime,
} from "../../api/client";
import { signalQuestion, type Signal } from "../../api/signals";
import { Chevron } from "../common/Chevron";
import { ExchangeBadge } from "../common/ExchangeBadge";
import { MatchQualityBadge } from "../common/MatchQualityBadge";
import { SignalTypeBadge } from "../common/SignalTypeBadge";
import { SignalAnalysis } from "./SignalAnalysis";
import { SignalPriceGap } from "./SignalPriceGap";

interface SignalCardProps {
  signal: Signal;
}

function marketClosePart(
  exchange: string,
  closesAt: string | null,
  resolvedOutcome: string | null,
): string | null {
  if (resolvedOutcome) {
    return `${exchangeShortName(exchange)}: resolved ${resolvedOutcome}`;
  }
  if (!closesAt) return null;
  return `${exchangeShortName(exchange)}: ${formatMarketClose(closesAt)}`;
}

function SignalCloseDates({ signal }: { signal: Signal }) {
  const parts = [
    marketClosePart(
      signal.market_a.exchange,
      signal.market_a.closes_at,
      signal.market_a.resolved_outcome,
    ),
    signal.market_b
      ? marketClosePart(
          signal.market_b.exchange,
          signal.market_b.closes_at,
          signal.market_b.resolved_outcome,
        )
      : null,
  ].filter(Boolean);

  if (parts.length === 0) return null;

  return <p className="text-xs text-text-muted">{parts.join(" · ")}</p>;
}

export function SignalCard({ signal }: SignalCardProps) {
  const [expanded, setExpanded] = useState(false);
  const [liveSignal, setLiveSignal] = useState(signal);

  useEffect(() => {
    setLiveSignal(signal);
  }, [signal]);

  const handleSignalUpdate = useCallback((updated: Signal) => {
    setLiveSignal(updated);
  }, []);

  return (
    <div
      className="cursor-pointer rounded-md border border-default p-3 hover:bg-surface-hover"
      onClick={() => setExpanded((v) => !v)}
      role="button"
      tabIndex={0}
      onKeyDown={(e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          setExpanded((v) => !v);
        }
      }}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 flex-1 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <SignalTypeBadge type={liveSignal.type} />
            <ExchangeBadge exchange={liveSignal.market_a.exchange} />
            {liveSignal.market_b ? (
              <ExchangeBadge exchange={liveSignal.market_b.exchange} />
            ) : null}
            {liveSignal.match_quality ? (
              <MatchQualityBadge quality={liveSignal.match_quality} />
            ) : null}
          </div>
          <p className="line-clamp-2 text-sm leading-snug text-text-primary">
            {signalQuestion(liveSignal)}
          </p>
          <div className="flex items-end justify-between gap-3">
            <div className="min-w-0 flex-1">
              <SignalPriceGap signal={liveSignal} />
              <SignalCloseDates signal={liveSignal} />
            </div>
            <p className="shrink-0 text-xs text-text-muted">
              {formatRelativeTime(liveSignal.detected_at)}
            </p>
          </div>
        </div>
        <Chevron open={expanded} />
      </div>
      {expanded ? (
        <SignalAnalysis
          signal={liveSignal}
          onSignalUpdate={handleSignalUpdate}
        />
      ) : null}
    </div>
  );
}
