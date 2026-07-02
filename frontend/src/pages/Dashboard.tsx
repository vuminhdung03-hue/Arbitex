import { StatsBar } from "../components/dashboard/StatsBar";
import { EmptyState } from "../components/common/EmptyState";
import { SignalCard } from "../components/signals/SignalCard";
import { useSignalsContext } from "../context/SignalsContext";

export function Dashboard() {
  const { signals } = useSignalsContext();

  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-lg font-medium text-text-primary">Dashboard</h1>
      <StatsBar />
      <section className="flex flex-col gap-4">
        <h2 className="text-base font-medium text-text-primary">Arbitrage signals</h2>
        {signals.length === 0 ? (
          <EmptyState
            headline="No signals detected"
            sub="Signals appear after the next ingestion cycle"
          />
        ) : (
          <div className="flex flex-col gap-3">
            {signals.map((signal) => (
              <SignalCard key={signal.id} signal={signal} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
