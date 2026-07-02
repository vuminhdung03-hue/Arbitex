import { apiFetch, todayUtc } from "./client";
import type { Market } from "./markets";

export interface NewsContextItem {
  headline: string;
  source: string;
  relevance: string;
  published_at: string;
}

export interface SignalAnalysis {
  summary: string;
  durability: string;
  durability_reason: string;
  cause: string;
  cause_confidence: number;
  news_context: NewsContextItem[];
  historical_precedent: string;
  confidence: number;
}

export interface Signal {
  id: string;
  type: string;
  market_a: Market;
  market_b: Market | null;
  gap_pct: string;
  implied_profit_pct: string | null;
  overpriced_side: string | null;
  match_quality: string | null;
  equivalence_reason: string | null;
  analysis: SignalAnalysis | null;
  analysis_status: string;
  outcome_status: string | null;
  detected_at: string;
}

export interface SignalListResponse {
  signals: Signal[];
  total: number;
}

interface HistoryParams {
  type?: string;
  outcome_status?: string;
  from_date?: string;
  to_date?: string;
  page?: number;
  page_size?: number;
}

function historyQuery(params: HistoryParams): string {
  const q = new URLSearchParams();
  if (params.type) q.set("type", params.type);
  if (params.outcome_status) q.set("outcome_status", params.outcome_status);
  if (params.from_date) q.set("from_date", params.from_date);
  if (params.to_date) q.set("to_date", params.to_date);
  q.set("page", String(params.page ?? 1));
  q.set("page_size", String(params.page_size ?? 50));
  return `/signals/history?${q}`;
}

export function signalQuestion(signal: Signal): string {
  if (signal.market_b && signal.type !== "overround") {
    return `${signal.market_a.question} vs ${signal.market_b.question}`;
  }
  return signal.market_a.question;
}

export interface GetSignalHistoryParams {
  type?: string;
  outcomeStatus?: string;
  fromDate?: string;
  toDate?: string;
  page?: number;
  pageSize?: number;
}

export async function getSignalHistory(
  params: GetSignalHistoryParams = {},
): Promise<SignalListResponse> {
  return apiFetch<SignalListResponse>(
    historyQuery({
      type: params.type,
      outcome_status: params.outcomeStatus,
      from_date: params.fromDate,
      to_date: params.toDate,
      page: params.page,
      page_size: params.pageSize,
    }),
  );
}

export async function getSignals(
  page = 1,
  pageSize = 100,
  type?: string,
): Promise<SignalListResponse> {
  const q = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  if (type) q.set("type", type);
  return apiFetch<SignalListResponse>(`/signals?${q}`);
}

export async function getSignal(signalId: string): Promise<Signal> {
  return apiFetch<Signal>(`/signals/${signalId}`);
}

export async function getSignalsTodayCount(type?: string): Promise<number> {
  const today = todayUtc();
  const data = await apiFetch<SignalListResponse>(
    historyQuery({ from_date: today, to_date: today, page_size: 1, type }),
  );
  return data.total;
}

export async function getAvgArbGapToday(): Promise<number | null> {
  const today = todayUtc();
  const pageSize = 200;
  let page = 1;
  const gaps: number[] = [];

  while (true) {
    const data = await apiFetch<SignalListResponse>(
      historyQuery({ type: "arb", from_date: today, to_date: today, page, page_size: pageSize }),
    );
    if (data.signals.length === 0) break;
    for (const s of data.signals) {
      gaps.push(parseFloat(s.gap_pct));
    }
    if (gaps.length >= data.total || data.signals.length < pageSize) break;
    page += 1;
  }

  if (gaps.length === 0) return null;
  return gaps.reduce((a, b) => a + b, 0) / gaps.length;
}

export async function requestAnalysis(signalId: string): Promise<Signal> {
  return apiFetch<Signal>(`/signals/${signalId}/analyze`, { method: "POST" });
}
