interface OutcomeTagProps {
  outcome: string;
}

const STYLES: Record<string, string> = {
  closed: "bg-arb-bg text-text-arb",
  narrowed: "bg-[#1a3a2a] text-[#6ee7b7]",
  persisted: "bg-over-bg text-text-over",
  widened: "bg-[#450a0a] text-text-danger",
};

const LABELS: Record<string, string> = {
  closed: "Closed",
  narrowed: "Narrowed",
  persisted: "Persisted",
  widened: "Widened",
};

export function OutcomeTag({ outcome }: OutcomeTagProps) {
  const style = STYLES[outcome];
  if (!style) return null;
  return (
    <span className={`rounded-pill px-2 py-0.5 text-2xs font-medium ${style}`}>
      {LABELS[outcome] ?? outcome}
    </span>
  );
}
