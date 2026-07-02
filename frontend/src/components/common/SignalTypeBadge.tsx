interface SignalTypeBadgeProps {
  type: string;
}

export function SignalTypeBadge({ type }: SignalTypeBadgeProps) {
  if (type === "arb") {
    return (
      <span className="rounded-full bg-arb-bg px-2 py-0.5 text-2xs font-medium text-text-arb">
        ARB
      </span>
    );
  }
  if (type === "overround") {
    return (
      <span className="rounded-full bg-over-bg px-2 py-0.5 text-2xs font-medium text-text-over">
        OVERROUND
      </span>
    );
  }
  return (
    <span className="rounded-full bg-arb-bg px-2 py-0.5 text-2xs font-medium text-text-arb">
      CORR
    </span>
  );
}
