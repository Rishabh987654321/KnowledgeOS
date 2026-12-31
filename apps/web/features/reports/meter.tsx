export function Meter({
  label,
  used,
  limit,
  note,
}: {
  label: string;
  used: number;
  limit: number;
  note: string;
}) {
  const full = used >= limit;
  return (
    <div className="space-y-2 rounded-xl border bg-surface p-4">
      <p className="text-text-muted">{label}</p>
      <p className="text-xl font-medium tabular-nums">
        {used} <span className="text-sm font-normal text-text-muted">of {limit}</span>
      </p>
      <meter aria-label={label} min={0} max={limit} value={used} className="sr-only" />
      <div aria-hidden className="h-1.5 rounded-full bg-surface-active">
        <div
          className={full ? "grow-x h-full rounded-full bg-danger" : "grow-x h-full rounded-full bg-text"}
          style={{ width: `${Math.min((used / limit) * 100, 100)}%` }}
        />
      </div>
      <p className={full ? "text-xs text-danger" : "text-xs text-text-muted"}>
        {full ? "The limit is reached. " : ""}
        {note}
      </p>
    </div>
  );
}
