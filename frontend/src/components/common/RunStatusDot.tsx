interface RunStatusDotProps {
  status: string;
}

export function RunStatusDot({ status }: RunStatusDotProps) {
  if (status === "completed") {
    return <span className="h-1.5 w-1.5 rounded-full bg-text-success" />;
  }
  if (status === "failed") {
    return <span className="h-1.5 w-1.5 rounded-full bg-text-danger" />;
  }
  return <span className="dot-running h-1.5 w-1.5 rounded-full bg-text-over" />;
}
