import type { RunStatus, Verdict } from "../../shared/types";
import { LABELS } from "../../shared/VerdictLabel";

const STATUS: Record<RunStatus, string> = {
  queued: "Waiting",
  running: "Running",
  completed: "Complete",
  failed: "Failed",
  cancelled: "Stopped",
};

export function StatusLabel({ status }: { status: RunStatus }) {
  return <span className={`status ${status}`}>{STATUS[status]}</span>;
}

/** Shows how often each verdict occurs, for example 🟢 3 🔴 1. */
export function Tally({ verdicts }: { verdicts: Partial<Record<Verdict, number>> }) {
  const found = (Object.keys(LABELS) as Verdict[]).filter((verdict) => verdicts[verdict]);
  if (found.length === 0) return <span className="muted">Nothing verified</span>;
  return (
    <span className="tally">
      {found.map((verdict) => {
        const [emoji, ...words] = LABELS[verdict].split(" ");
        const name = words.join(" ");
        return (
          <span key={verdict} role="img" aria-label={`${verdicts[verdict]} ${name}`} title={name}>
            {emoji} {verdicts[verdict]}
          </span>
        );
      })}
    </span>
  );
}
