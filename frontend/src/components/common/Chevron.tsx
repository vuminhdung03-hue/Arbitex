interface ChevronProps {
  open: boolean;
  className?: string;
}

export function Chevron({ open, className = "" }: ChevronProps) {
  return (
    <svg
      className={`h-4 w-4 text-text-muted transition-transform ${open ? "rotate-180" : ""} ${className}`}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      aria-hidden
    >
      <path d="M6 9l6 6 6-6" />
    </svg>
  );
}
