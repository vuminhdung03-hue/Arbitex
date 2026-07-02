import { useEffect } from "react";

/** Runs `fn` immediately and every `intervalMs`, skipping stale results after unmount. */
export function usePolling(fn: (isStale: () => boolean) => void | Promise<void>, intervalMs: number) {
  useEffect(() => {
    let cancelled = false;
    const isStale = () => cancelled;

    fn(isStale);
    const id = setInterval(() => fn(isStale), intervalMs);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intervalMs]);
}
