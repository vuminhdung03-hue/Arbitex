import { useCallback, useEffect, useState } from "react";
import { formatGapPct, formatRelativeTime } from "../api/client";
import { getSignalHistory, signalQuestion, type Signal } from "../api/signals";
import { Chevron } from "../components/common/Chevron";
import { EmptyState } from "../components/common/EmptyState";
import { OutcomeTag } from "../components/common/OutcomeTag";
import { SignalTypeBadge } from "../components/common/SignalTypeBadge";
import { SignalAnalysis } from "../components/signals/SignalAnalysis";

const PAGE_SIZE = 50;

const TYPE_OPTIONS = [
  { value: "", label: "All types" },
  { value: "arb", label: "Arb" },
  { value: "overround", label: "Overround" },
  { value: "correlation", label: "Correlation" },
] as const;

const OUTCOME_OPTIONS = [
  { value: "", label: "All outcomes" },
  { value: "closed", label: "Closed" },
  { value: "narrowed", label: "Narrowed" },
  { value: "persisted", label: "Persisted" },
  { value: "widened", label: "Widened" },
  { value: "unresolved", label: "Unresolved" },
] as const;

const inputClass =
  "rounded-md border border-default bg-surface-input px-3 py-1.5 text-sm text-text-primary focus:border-border-strong focus:outline-none";

function gapColorClass(type: string): string {
  if (type === "overround") return "text-text-over";
  return "text-text-arb";
}

function HistoryRow({ signal }: { signal: Signal }) {
  const [expanded, setExpanded] = useState(false);
  const gapClass = gapColorClass(signal.type);

  return (
    <div className="border-b border-default">
      <div
        className="flex cursor-pointer items-center gap-4 py-2 hover:bg-surface-hover"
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
        <div className="w-24 shrink-0">
          <SignalTypeBadge type={signal.type} />
        </div>
        <p className="min-w-0 flex-1 truncate text-sm text-text-primary">
          {signalQuestion(signal)}
        </p>
        <p className={`w-16 shrink-0 text-right text-sm font-medium font-mono ${gapClass}`}>
          {formatGapPct(signal.gap_pct)}
        </p>
        <div className="w-24 shrink-0 text-right">
          {signal.outcome_status ? <OutcomeTag outcome={signal.outcome_status} /> : null}
        </div>
        <p className="w-20 shrink-0 text-right text-xs text-text-muted">
          {formatRelativeTime(signal.detected_at)}
        </p>
        <Chevron open={expanded} className="shrink-0" />
      </div>
      {expanded ? (
        <div className="px-3 pb-3">
          <SignalAnalysis signal={signal} />
        </div>
      ) : null}
    </div>
  );
}

export function History() {
  const [signals, setSignals] = useState<Signal[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [type, setType] = useState("");
  const [outcome, setOutcome] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getSignalHistory({
        type: type || undefined,
        outcomeStatus: outcome || undefined,
        fromDate: fromDate || undefined,
        toDate: toDate || undefined,
        page,
        pageSize: PAGE_SIZE,
      });
      setSignals(data.signals);
      setTotal(data.total);
    } catch {
      setSignals([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [type, outcome, fromDate, toDate, page]);

  useEffect(() => {
    load();
  }, [load]);

  function clearFilters() {
    setType("");
    setOutcome("");
    setFromDate("");
    setToDate("");
    setPage(1);
  }

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const hasFilters = type || outcome || fromDate || toDate;

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-lg font-medium text-text-primary">History</h1>

      <div className="flex flex-wrap items-center gap-3">
        <select
          value={type}
          onChange={(e) => {
            setType(e.target.value);
            setPage(1);
          }}
          className={inputClass}
        >
          {TYPE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <select
          value={outcome}
          onChange={(e) => {
            setOutcome(e.target.value);
            setPage(1);
          }}
          className={inputClass}
        >
          {OUTCOME_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <input
          type="date"
          value={fromDate}
          onChange={(e) => {
            setFromDate(e.target.value);
            setPage(1);
          }}
          className={inputClass}
          aria-label="From date"
        />
        <input
          type="date"
          value={toDate}
          onChange={(e) => {
            setToDate(e.target.value);
            setPage(1);
          }}
          className={inputClass}
          aria-label="To date"
        />
        {hasFilters ? (
          <button
            type="button"
            onClick={clearFilters}
            className="rounded-md border border-default px-3 py-1.5 text-sm text-text-secondary hover:bg-surface-hover"
          >
            Clear filters
          </button>
        ) : null}
      </div>

      <div className="rounded-lg border border-default bg-surface p-4">
        <div className="flex items-center gap-4 border-b border-default pb-2">
          <p className="w-24 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Type
          </p>
          <p className="flex-1 text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Market
          </p>
          <p className="w-16 shrink-0 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Gap
          </p>
          <p className="w-24 shrink-0 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Outcome
          </p>
          <p className="w-20 shrink-0 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Detected
          </p>
          <span className="w-4 shrink-0" />
        </div>

        {loading ? (
          <div className="flex flex-col gap-2 py-4">
            <div className="h-8 animate-pulse rounded bg-surface-raised" />
            <div className="h-8 animate-pulse rounded bg-surface-raised" />
          </div>
        ) : signals.length === 0 ? (
          <EmptyState headline="No signals match these filters" />
        ) : (
          signals.map((signal) => <HistoryRow key={signal.id} signal={signal} />)
        )}
      </div>

      <div className="flex items-center justify-between">
        <p className="text-xs text-text-muted">
          Page {page} of {totalPages} · {total} signals
        </p>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
            className="rounded-md border border-default px-3 py-1.5 text-sm text-text-secondary hover:bg-surface-hover disabled:opacity-40"
          >
            Previous
          </button>
          <button
            type="button"
            disabled={page >= totalPages}
            onClick={() => setPage((p) => p + 1)}
            className="rounded-md border border-default px-3 py-1.5 text-sm text-text-secondary hover:bg-surface-hover disabled:opacity-40"
          >
            Next
          </button>
        </div>
      </div>
    </div>
  );
}
