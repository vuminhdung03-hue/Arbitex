import { apiFetch } from "./client";

export interface IngestionRun {
  id: string;
  run_type: string;
  status: string;
  markets_fetched: number | null;
  signals_found: number | null;
  articles_fetched: number | null;
  outcomes_tracked: number | null;
  completed_at: string | null;
  started_at: string;
}

export interface SystemRunTypeGroup {
  run_type: string;
  runs: IngestionRun[];
}

export interface LearnedPattern {
  id: string;
  pattern_type: string;
  category: string | null;
  cause: string | null;
  sample_size: number;
  metric_value: string;
  metadata: Record<string, unknown>;
  computed_at: string;
}

export interface PatternTypeGroup {
  pattern_type: string;
  patterns: LearnedPattern[];
}

export interface CalibrationEntry {
  cause: string;
  accuracy: number;
  sample_size: number;
}

export interface CalibrationResponse {
  scores: CalibrationEntry[];
}

export interface InsightsBriefing {
  text: string | null;
  computed_at: string | null;
}

const TABLE_PATTERN_TYPES = new Set([
  "category_durability",
  "cause_accuracy",
  "confidence_calibration",
  "hourly_gap",
]);

export async function getSystemHealth(): Promise<SystemRunTypeGroup[]> {
  return apiFetch<SystemRunTypeGroup[]>("/insights/system");
}

export async function getPatterns(): Promise<PatternTypeGroup[]> {
  return apiFetch<PatternTypeGroup[]>("/insights/patterns");
}

export async function getCalibration(): Promise<CalibrationResponse> {
  return apiFetch<CalibrationResponse>("/insights/calibration");
}

export async function getInsightsBriefing(): Promise<InsightsBriefing> {
  return apiFetch<InsightsBriefing>("/insights/briefing");
}

export function patternsForTable(patterns: LearnedPattern[]): LearnedPattern[] {
  return patterns.filter((p) => TABLE_PATTERN_TYPES.has(p.pattern_type));
}

export function lastCompletedMarketsIngestion(
  groups: SystemRunTypeGroup[],
): IngestionRun | null {
  const markets = groups.find((g) => g.run_type === "markets");
  if (!markets) return null;
  return markets.runs.find((r) => r.status === "completed" && r.completed_at) ?? null;
}

export function flattenPatterns(groups: PatternTypeGroup[]): LearnedPattern[] {
  return groups.flatMap((g) => g.patterns);
}

export function runCount(run: IngestionRun): string {
  let n: number | null = null;
  switch (run.run_type) {
    case "markets":
      n = run.markets_fetched;
      break;
    case "news":
      n = run.articles_fetched;
      break;
    case "outcomes":
      n = run.outcomes_tracked;
      break;
    default:
      n = run.signals_found;
  }
  return n != null ? String(n) : "—";
}
