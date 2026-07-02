import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getMarkets, type Market } from "../api/markets";
import { EmptyState } from "../components/common/EmptyState";
import { MarketRow } from "../components/markets/MarketRow";

const PAGE_SIZE = 50;

const EXCHANGE_OPTIONS = [
  { value: "", label: "All exchanges" },
  { value: "polymarket", label: "Polymarket" },
  { value: "kalshi", label: "Kalshi" },
] as const;

const CATEGORY_OPTIONS = [
  { value: "", label: "All categories" },
  { value: "politics", label: "Politics" },
  { value: "economics", label: "Economics" },
  { value: "crypto", label: "Crypto" },
  { value: "sports", label: "Sports" },
  { value: "other", label: "Other" },
] as const;

const selectClass =
  "rounded-md border border-default bg-surface-input px-3 py-1.5 text-sm text-text-primary focus:border-border-strong focus:outline-none";

export function Markets() {
  const navigate = useNavigate();
  const [markets, setMarkets] = useState<Market[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [exchange, setExchange] = useState("");
  const [category, setCategory] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await getMarkets({
        exchange: exchange || undefined,
        category: category || undefined,
        page,
        pageSize: PAGE_SIZE,
      });
      setMarkets(data.markets);
      setTotal(data.total);
    } catch {
      setMarkets([]);
      setTotal(0);
    } finally {
      setLoading(false);
    }
  }, [exchange, category, page]);

  useEffect(() => {
    load();
  }, [load]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return markets;
    return markets.filter((m) => m.question.toLowerCase().includes(q));
  }, [markets, search]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-lg font-medium text-text-primary">Markets</h1>

      <div className="flex flex-wrap items-center gap-3">
        <input
          type="search"
          placeholder="Search question..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          className={`min-w-[200px] flex-1 ${selectClass}`}
        />
        <select
          value={exchange}
          onChange={(e) => {
            setExchange(e.target.value);
            setPage(1);
          }}
          className={selectClass}
        >
          {EXCHANGE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
        <select
          value={category}
          onChange={(e) => {
            setCategory(e.target.value);
            setPage(1);
          }}
          className={selectClass}
        >
          {CATEGORY_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </div>

      <div className="rounded-lg border border-default bg-surface p-4">
        <div className="flex items-center gap-4 border-b border-default pb-2">
          <p className="w-24 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Exchange
          </p>
          <p className="flex-1 text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Question
          </p>
          <p className="w-24 shrink-0 text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Category
          </p>
          <p className="w-16 shrink-0 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
            YES
          </p>
          <p className="w-16 shrink-0 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
            NO
          </p>
          <p className="w-20 shrink-0 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Vol 24h
          </p>
          <p className="w-28 shrink-0 text-right text-2xs font-medium uppercase tracking-widest text-text-secondary">
            Status
          </p>
        </div>

        {loading ? (
          <div className="flex flex-col gap-2 py-4">
            <div className="h-8 animate-pulse rounded bg-surface-raised" />
            <div className="h-8 animate-pulse rounded bg-surface-raised" />
          </div>
        ) : filtered.length === 0 ? (
          <EmptyState headline="No markets found" sub="Try adjusting your filters" />
        ) : (
          filtered.map((market) => (
            <MarketRow
              key={market.id}
              market={market}
              onClick={() => navigate(`/markets/${market.id}`)}
            />
          ))
        )}
      </div>

      <div className="flex items-center justify-between">
        <p className="text-xs text-text-muted">
          Page {page} of {totalPages} · {total} markets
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
