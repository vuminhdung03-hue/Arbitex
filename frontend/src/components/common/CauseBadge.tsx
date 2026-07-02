import { toSentenceCase } from "../../api/client";

interface CauseBadgeProps {
  cause: string;
}

export function CauseBadge({ cause }: CauseBadgeProps) {
  return (
    <span className="rounded-full border border-strong bg-surface-raised px-2 py-0.5 text-2xs text-text-secondary">
      {toSentenceCase(cause)}
    </span>
  );
}
