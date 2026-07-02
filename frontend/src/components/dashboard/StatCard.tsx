interface StatCardProps {
  label: string;
  value: string;
  sub?: string;
}

export function StatCard({ label, value, sub }: StatCardProps) {
  return (
    <div className="rounded-md bg-surface p-3">
      <p className="text-xs uppercase tracking-wider text-text-muted">{label}</p>
      <p className="text-stat font-medium text-text-primary">{value}</p>
      {sub ? <p className="mt-1 text-xs text-text-muted">{sub}</p> : null}
    </div>
  );
}
