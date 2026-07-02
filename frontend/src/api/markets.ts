import { apiFetch } from "./client";

export interface Market {
  id: string;
  exchange: string;
  question: string;
  category: string | null;
  yes_price: string;
  no_price: string;
  volume_24h: string;
  is_active: boolean;
  closes_at: string | null;
  resolved_outcome: string | null;
}

export interface PriceSnapshot {
  yes_price: string;
  no_price: string;
  captured_at: string;
}

export interface MarketListResponse {
  markets: Market[];
  total: number;
  page: number;
}

export interface MarketDetail extends Market {
  price_history: PriceSnapshot[];
}

export interface GetMarketsParams {
  exchange?: string;
  category?: string;
  page?: number;
  pageSize?: number;
}

export async function getMarkets(params: GetMarketsParams = {}): Promise<MarketListResponse> {
  const q = new URLSearchParams();
  if (params.exchange) q.set("exchange", params.exchange);
  if (params.category) q.set("category", params.category);
  q.set("page", String(params.page ?? 1));
  q.set("page_size", String(params.pageSize ?? 50));
  return apiFetch<MarketListResponse>(`/markets?${q}`);
}

export async function getMarket(id: string): Promise<MarketDetail> {
  return apiFetch<MarketDetail>(`/markets/${id}`);
}

export async function getMarketsTotal(): Promise<number> {
  const data = await getMarkets({ page: 1, pageSize: 1 });
  return data.total;
}
