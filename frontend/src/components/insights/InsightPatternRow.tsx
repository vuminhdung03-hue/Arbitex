import { formatRelativeTime, metricColorClass, toSentenceCase } from "../../api/client";
import type { LearnedPattern } from "../../api/insights";

interface InsightPatternRowProps {
  pattern: LearnedPattern;
}

function categoryLabel(pattern: LearnedPattern): string {
  const cat = pattern.category ? toSentenceCase(pattern.category) : null;
  const cause = pattern.cause ? toSentenceCase(pattern.cause) : null;
  if (cat && cause) return `${cat} (${cause})`;
  return cat ?? cause ?? "—";
}

export function InsightPatternRow({ pattern }: InsightPatternRowProps) {
  const metric = parseFloat(pattern.metric_value);
  const color = metricColorClass(metric);

  return (
    <div className="flex items-center gap-4 border-b border-default py-2">
      <p className="w-40 shrink-0 text-sm text-text-primary">{categoryLabel(pattern)}</p>
      <p className="w-36 shrink-0 text-xs text-text-secondary">
        {toSentenceCase(pattern.pattern_type)}
      </p>
      <p className={`w-20 shrink-0 text-sm font-medium font-mono ${color}`}>
        {(metric * 100).toFixed(1)}%
      </p>
      <p className="w-16 shrink-0 text-xs font-mono text-text-muted">
        {pattern.sample_size}
      </p>
      <p className="flex-1 text-right text-xs text-text-muted">
        {formatRelativeTime(pattern.computed_at)}
      </p>
    </div>
  );
}
