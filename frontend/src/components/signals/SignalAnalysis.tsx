import { useEffect, useRef, useState } from "react";
import { formatRelativeTime } from "../../api/client";
import { getSignal, requestAnalysis, type Signal } from "../../api/signals";
import { CauseBadge } from "../common/CauseBadge";
import { DurabilityBadge } from "../common/DurabilityBadge";
import { MatchQualityBadge } from "../common/MatchQualityBadge";
import { SignalPriceGap } from "./SignalPriceGap";

interface SignalAnalysisProps {
  signal: Signal;
  onSignalUpdate?: (signal: Signal) => void;
}

function MatchQualityRow({ signal }: { signal: Signal }) {
  if (!signal.match_quality) return null;
  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <MatchQualityBadge quality={signal.match_quality} />
      </div>
      {signal.equivalence_reason ? (
        <p className="text-xs text-text-secondary">{signal.equivalence_reason}</p>
      ) : null}
    </div>
  );
}

export function SignalAnalysis({ signal, onSignalUpdate }: SignalAnalysisProps) {
  const [liveSignal, setLiveSignal] = useState(signal);
  const [status, setStatus] = useState(signal.analysis_status);
  const [requestError, setRequestError] = useState<string | null>(null);
  const onSignalUpdateRef = useRef(onSignalUpdate);
  onSignalUpdateRef.current = onSignalUpdate;

  useEffect(() => {
    setLiveSignal(signal);
    setStatus(signal.analysis_status);
  }, [signal]);

  useEffect(() => {
    if (status !== "unrequested") return;

    let cancelled = false;
    setRequestError(null);
    requestAnalysis(signal.id)
      .then((updated) => {
        if (cancelled) return;
        setLiveSignal(updated);
        setStatus(updated.analysis_status);
        onSignalUpdateRef.current?.(updated);
      })
      .catch(() => {
        if (!cancelled) {
          setRequestError("Analysis failed — try expanding again");
          setStatus("failed");
        }
      });

    return () => {
      cancelled = true;
    };
  }, [signal.id, status]);

  // Fallback when analysis was queued elsewhere (auto mode / stale Celery tasks)
  useEffect(() => {
    if (status !== "pending" && status !== "processing") return;

    let cancelled = false;
    const poll = () => {
      getSignal(signal.id)
        .then((updated) => {
          if (cancelled) return;
          if (
            updated.analysis_status === "complete" ||
            updated.analysis_status === "failed"
          ) {
            setLiveSignal(updated);
            setStatus(updated.analysis_status);
            onSignalUpdateRef.current?.(updated);
          }
        })
        .catch(() => {});
    };

    poll();
    const id = setInterval(poll, 2000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [status, signal.id]);

  if (liveSignal.analysis_status === "skipped") {
    return (
      <div className="mt-3 flex flex-col gap-3 border-t border-default pt-3">
        <p className="text-xs text-text-muted">
          AI analysis runs on cross-exchange arb signals only
        </p>
        <SignalPriceGap signal={liveSignal} showSummary={false} />
      </div>
    );
  }

  if (
    status === "unrequested" ||
    status === "pending" ||
    status === "processing"
  ) {
    return (
      <div className="mt-3 flex flex-col gap-3 border-t border-default pt-3">
        <MatchQualityRow signal={liveSignal} />
        <p className="text-xs text-text-secondary">
          {status === "unrequested" ? "Analyzing…" : "Analysis in progress…"}
        </p>
        {requestError ? (
          <p className="text-xs text-[#f87171]">{requestError}</p>
        ) : null}
        <SignalPriceGap signal={liveSignal} showSummary={false} />
        <div className="flex flex-col gap-2">
          <div className="h-3 w-3/4 animate-pulse rounded bg-surface-raised" />
          <div className="h-3 w-1/2 animate-pulse rounded bg-surface-raised" />
        </div>
      </div>
    );
  }

  if (status === "failed" || !liveSignal.analysis) {
    return (
      <div className="mt-3 flex flex-col gap-3 border-t border-default pt-3">
        <MatchQualityRow signal={liveSignal} />
        <p className="text-xs text-text-muted">
          {status === "failed"
            ? "Analysis failed — market details below"
            : "No analysis on file — market details below"}
        </p>
        <SignalPriceGap signal={liveSignal} showSummary={false} />
      </div>
    );
  }

  const { analysis } = liveSignal;
  const newsItems = analysis.news_context.slice(0, 5);

  return (
    <div className="mt-3 flex flex-col gap-3 border-t border-default pt-3">
      <MatchQualityRow signal={liveSignal} />
      <SignalPriceGap signal={liveSignal} showSummary={false} />
      <div className="flex flex-wrap items-center gap-2">
        <DurabilityBadge durability={analysis.durability} />
        <CauseBadge cause={analysis.cause} />
      </div>

      <p className="text-sm leading-relaxed text-text-primary">{analysis.summary}</p>

      {newsItems.length > 0 ? (
        <div>
          <p className="mb-1 text-xs uppercase tracking-wider text-text-muted">
            News context
          </p>
          <div className="flex flex-col">
            {newsItems.map((item, i) => (
              <div
                key={`${item.headline}-${i}`}
                className={`py-2 ${i < newsItems.length - 1 ? "border-b border-default" : ""}`}
              >
                <div className="flex items-baseline justify-between gap-2">
                  <p className="text-xs font-medium text-text-primary">{item.headline}</p>
                  <p className="shrink-0 text-xs text-text-muted">
                    {item.source} · {formatRelativeTime(item.published_at)}
                  </p>
                </div>
                <p className="mt-0.5 line-clamp-1 text-xs leading-snug text-text-secondary">
                  {item.relevance}
                </p>
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {analysis.historical_precedent ? (
        <div>
          <p className="mb-1 text-xs uppercase tracking-wider text-text-muted">
            Historical precedent
          </p>
          <p className="text-xs leading-snug text-text-secondary">
            {analysis.historical_precedent}
          </p>
        </div>
      ) : null}

      <p className="text-right text-xs font-mono text-text-muted">
        Confidence: {analysis.confidence}/10
      </p>
    </div>
  );
}
