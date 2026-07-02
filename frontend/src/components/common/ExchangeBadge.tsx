interface ExchangeBadgeProps {
  exchange: string;
}

export function ExchangeBadge({ exchange }: ExchangeBadgeProps) {
  const normalized = exchange.toLowerCase();
  if (normalized === "polymarket") {
    return (
      <span className="rounded-sm bg-[#1e2d4a] px-1.5 py-0.5 text-2xs text-[#60a5fa]">
        Polymarket
      </span>
    );
  }
  return (
    <span className="rounded-sm bg-[#2a1f4a] px-1.5 py-0.5 text-2xs text-[#a78bfa]">
      Kalshi
    </span>
  );
}
