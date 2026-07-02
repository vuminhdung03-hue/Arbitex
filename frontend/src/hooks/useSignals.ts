import { useCallback, useEffect, useState } from "react";
import { wsSignalsUrl } from "../api/client";
import { getSignals, type Signal } from "../api/signals";
import { useWebSocket } from "./useWebSocket";

const MAX_SIGNALS = 200;
const POLL_MS = 30_000;
const PAGE_SIZE = 200;
/** Dashboard feed: cross-exchange arb only (no correlation / overround flood). */
const DASHBOARD_SIGNAL_TYPE = "arb";

function sortAndCap(signals: Signal[]): Signal[] {
  return [...signals]
    .sort(
      (a, b) =>
        new Date(b.detected_at).getTime() - new Date(a.detected_at).getTime(),
    )
    .slice(0, MAX_SIGNALS);
}

function mergeById(existing: Signal[], incoming: Signal[]): Signal[] {
  const map = new Map(existing.map((s) => [s.id, s]));
  for (const signal of incoming) {
    map.set(signal.id, signal);
  }
  return sortAndCap(Array.from(map.values()));
}

async function fetchSignalPage(): Promise<Signal[]> {
  const data = await getSignals(1, PAGE_SIZE, DASHBOARD_SIGNAL_TYPE);
  return data.signals;
}

export function useSignals() {
  const [signals, setSignals] = useState<Signal[]>([]);

  const handleMessage = useCallback((msg: { type: string; data: unknown }) => {
    const data = msg.data as Signal;
    if (msg.type === "signal_new") {
      if (data.type !== DASHBOARD_SIGNAL_TYPE) return;
      setSignals((prev) => mergeById(prev, [data]));
    } else if (msg.type === "signal_analyzed") {
      setSignals((prev) =>
        prev.map((s) => (s.id === data.id ? { ...s, ...data } : s)),
      );
    }
  }, []);

  const { connected } = useWebSocket(wsSignalsUrl(), handleMessage);

  useEffect(() => {
    let cancelled = false;
    fetchSignalPage()
      .then((page) => {
        if (!cancelled) setSignals((prev) => mergeById(prev, page));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  // Catch up after connect/reconnect — WS only pushes deltas, not the full feed.
  useEffect(() => {
    if (!connected) return;

    let cancelled = false;
    fetchSignalPage()
      .then((page) => {
        if (!cancelled) setSignals((prev) => mergeById(prev, page));
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [connected]);

  // Refresh market metadata (e.g. closes_at) when tab becomes visible again.
  useEffect(() => {
    function onVisible() {
      if (document.visibilityState !== "visible") return;
      fetchSignalPage()
        .then((page) => setSignals((prev) => mergeById(prev, page)))
        .catch(() => {});
    }
    document.addEventListener("visibilitychange", onVisible);
    return () => document.removeEventListener("visibilitychange", onVisible);
  }, []);

  useEffect(() => {
    if (connected) return;

    let cancelled = false;

    async function poll() {
      try {
        const page = await fetchSignalPage();
        if (!cancelled) setSignals((prev) => mergeById(prev, page));
      } catch {
        // ponytail: keep last good state on poll failure
      }
    }

    poll();
    const id = setInterval(poll, POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [connected]);

  return { signals, connected };
}
