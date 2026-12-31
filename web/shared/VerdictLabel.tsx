import type { Verdict } from "./types";

export const LABELS: Record<Verdict, string> = {
  proven: "🟢 PROVEN",
  bounded_pass: "🔵 BOUNDED PASS",
  counterexample: "🔴 COUNTEREXAMPLE",
  inconclusive: "🟡 INCONCLUSIVE",
  unsupported: "⚪ UNSUPPORTED",
  error: "🟣 ERROR",
};

export function VerdictLabel({ verdict }: { verdict: Verdict }) {
  return <strong className="verdict">{LABELS[verdict]}</strong>;
}
