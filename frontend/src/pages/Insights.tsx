import { useEffect, useState } from "react";
import { formatDuration, formatRelativeTime, toSentenceCase } from "../api/client";
import {
  flattenPatterns,
  getCalibration,
  getInsightsBriefing,
  getPatterns,
  getSystemHealth,
  patternsForTable,
  runCount,
  type CalibrationResponse,
  type InsightsBriefing,
  type LearnedPattern,
  type SystemRunTypeGroup,
} from "../api/insights";
import { CalibrationChart } from "../components/charts/CalibrationChart";
import { EmptyState } from "../components/common/EmptyState";
import { RunStatusDot } from "../components/common/RunStatusDot";
import { InsightPatternRow } from "../components/insights/InsightPatternRow";

function PatternSkeleton() {
  return (
    <div className="flex flex-col gap-2 py-2">
      <div className="h-8 animate-pulse rounded bg-surface-raised" />
      <div className="h-8 animate-pulse rounded bg-surface-raised" />
    </div>
  );
}

function PipelineSkeleton() {
  return (
    <div className="flex flex-col gap-2 py-2">
      {[1, 2, 3, 4, 5].map((i) => (
        <div key={i} className="h-8 animate-pulse rounded bg-surface-raised" />
      ))}
    </div>
  );
}

export function Insights() {
  const [patterns, setPatterns] = useState<LearnedPattern[] | null>(null);
  const [briefing, setBriefing] = useState<InsightsBriefing | null>(null);
  const [calibration, setCalibration] = useState<CalibrationResponse | null>(null);
  const [system, setSystem] = useState<SystemRunTypeGroup[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getPatterns(), getCalibration(), getSystemHealth(), getInsightsBriefing()])
      .then(([p, c, s, b]) => {
        if (!cancelled) {
          setPatterns(flattenPatterns(p));
          setCalibration(c);
          setSystem(s);
          setBriefing(b);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setPatterns([]);
          setBriefing({ text: null, computed_at: null });
          setCalibration({ scores: [] });
          setSystem([]);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const tablePatterns = patterns ? patternsForTable(patterns) : null;

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-lg font-medium text-text-primary">Insights</h1>

      <section className="rounded-lg border border-default bg-surface p-4">
        <div className="mb-4 flex items-baseline justify-between gap-3">
          <h2 className="text-base font-medium text-text-primary">AI briefing</h2>
          {briefing?.computed_at ? (
            <p className="text-xs text-text-muted">
              Updated {formatRelativeTime(briefing.computed_at)}
            </p>
          ) : null}
        </div>
        {briefing === null ? (
          <div className="h-24 animate-pulse rounded bg-surface-raised" />
        ) : briefing.text ? (
          <div className="flex flex-col gap-3">
            {briefing.text.split(/\n\n+/).map((paragraph, i) => (
              <p key={i} className="text-sm leading-relaxed text-text-primary">
                {paragraph.trim()}
              </p>
            ))}
          </div>
        ) : (
          <EmptyState headline="Briefing appears after the weekly pattern job runs with 50+ resolved signals." />
        )}
      </section>

      <section className="rounded-lg border border-default bg-surface p-4">
        <h2 className="mb-4 text-base font-medium text-text-primary">Pattern library</h2>
        {patterns === null ? (
          <PatternSkeleton />
        ) : tablePatterns.length === 0 ? (
          <EmptyState headline="Patterns appear after 50+ signals resolve. Check back in a few days." />
        ) : (
          <>
            <div className="flex items-center gap-4 border-b border-default pb-2">
              <p className="w-40 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Category
              </p>
              <p className="w-36 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Pattern type
              </p>
              <p className="w-20 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Metric
              </p>
              <p className="w-16 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Sample
              </p>
              <p className="flex-1 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Computed
              </p>
            </div>
            {tablePatterns.map((p) => (
              <InsightPatternRow key={p.id} pattern={p} />
            ))}
          </>
        )}
      </section>

      <section className="rounded-lg border border-default bg-surface p-4">
        <h2 className="mb-4 text-base font-medium text-text-primary">
          Cause classifier accuracy
        </h2>
        {calibration === null ? (
          <div className="h-32 animate-pulse rounded bg-surface-raised" />
        ) : (
          <>
            <CalibrationChart scores={calibration.scores} />
            <p className="mt-3 text-xs text-text-muted">
              Accuracy = how often the classified cause matched the actual observed
              resolution outcome
            </p>
          </>
        )}
      </section>

      <section className="rounded-lg border border-default bg-surface p-4">
        <h2 className="mb-4 text-base font-medium text-text-primary">Pipeline health</h2>
        {system === null ? (
          <PipelineSkeleton />
        ) : system.length === 0 ? (
          <EmptyState headline="No ingestion runs recorded yet" />
        ) : (
          <>
            <div className="flex items-center gap-4 border-b border-default pb-2">
              <p className="w-28 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Run type
              </p>
              <p className="w-16 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Status
              </p>
              <p className="w-24 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Last run
              </p>
              <p className="w-16 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Count
              </p>
              <p className="flex-1 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
                Duration
              </p>
            </div>
            {system.map((group) => {
              const run = group.runs[0];
              if (!run) {
                return (
                  <div
                    key={group.run_type}
                    className="flex items-center gap-4 border-b border-default py-2 text-sm text-text-secondary"
                  >
                    <p className="w-28 shrink-0 capitalize">{group.run_type}</p>
                    <p className="text-xs text-text-muted">No runs yet</p>
                  </div>
                );
              }
              const failed = run.status === "failed";
              const rowClass = failed ? "text-text-danger" : "text-text-primary";

              return (
                <div
                  key={group.run_type}
                  className={`flex items-center gap-4 border-b border-default py-2 text-sm ${rowClass}`}
                >
                  <p className="w-28 shrink-0 capitalize">{toSentenceCase(group.run_type)}</p>
                  <div className="flex w-16 shrink-0 items-center gap-2">
                    <RunStatusDot status={run.status} />
                    <span className="text-xs capitalize">{run.status}</span>
                  </div>
                  <p className="w-24 shrink-0 text-xs">
                    {formatRelativeTime(run.completed_at ?? run.started_at)}
                  </p>
                  <p className="w-16 shrink-0 font-mono text-xs">{runCount(run)}</p>
                  <p className="flex-1 text-right font-mono text-xs">
                    {formatDuration(run.started_at, run.completed_at)}
                  </p>
                </div>
              );
            })}
          </>
        )}
      </section>
    </div>
  );
}
