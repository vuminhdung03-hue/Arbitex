interface DurabilityBadgeProps {
  durability: string;
}

export function DurabilityBadge({ durability }: DurabilityBadgeProps) {
  if (durability === "durable") {
    return (
      <span className="rounded-full bg-arb-bg px-2 py-0.5 text-2xs font-medium text-text-arb">
        Durable
      </span>
    );
  }
  if (durability === "noise") {
    return (
      <span className="rounded-full bg-over-bg px-2 py-0.5 text-2xs font-medium text-text-over">
        Noise
      </span>
    );
  }
  return (
    <span className="rounded-full bg-surface-raised px-2 py-0.5 text-2xs font-medium text-text-secondary">
      Uncertain
    </span>
  );
}
