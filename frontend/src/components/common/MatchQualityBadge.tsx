interface MatchQualityBadgeProps {
  quality: string;
}

const LABELS: Record<string, string> = {
  exact: "Exact match",
  similar: "Similar match",
  dubious: "Dubious match",
};

export function MatchQualityBadge({ quality }: MatchQualityBadgeProps) {
  const normalized = quality.toLowerCase();
  const label = LABELS[normalized] ?? quality;

  if (normalized === "exact") {
    return (
      <span className="rounded-sm bg-[#14332a] px-1.5 py-0.5 text-2xs text-[#34d399]">
        {label}
      </span>
    );
  }
  if (normalized === "similar") {
    return (
      <span className="rounded-sm bg-[#2a2414] px-1.5 py-0.5 text-2xs text-[#fbbf24]">
        {label}
      </span>
    );
  }
  return (
    <span className="rounded-sm bg-[#331414] px-1.5 py-0.5 text-2xs text-[#f87171]">
      {label}
    </span>
  );
}
