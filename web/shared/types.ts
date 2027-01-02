/** The parts of `theophrastus.domain` that the interface shows. */

export type Verdict =
  "proven" | "bounded_pass" | "counterexample" | "inconclusive" | "unsupported" | "error";

export interface Location {
  path: string;
  line: number;
}

export interface Assumption {
  kind: "precondition" | "bound" | "stub" | "model";
  condition: string;
  reason: string;
}

export interface Check {
  description: string;
  status: string;
  location: Location | null;
}

export interface Step {
  label: string;
  values: Record<string, string>;
}

export interface Counterexample {
  violated: string;
  location: Location | null;
  steps: Step[];
  replayed: boolean;
}

export interface Evidence {
  verdict: Verdict;
  reason: string;
  checks?: Check[];
  coverage?: { reached: number; total: number; unreached_lines: number[] } | null;
  assumptions: Assumption[];
  limitations: string[];
  counterexample: Counterexample | null;
  tools: Record<string, string>;
  command: string;
  inputs: Record<string, string>;
  artifacts: Record<string, string>;
  log: string;
  seconds: number;
}

export interface Attempt {
  engine: string;
  specification: string;
  evidence: Evidence;
  diagnosis: string;
}

export interface Property {
  id: string;
  title: string;
  statement: string;
  target: { path: string; symbol: string };
  origin: "requested" | "added" | "existing" | "narrowed";
  basis: { quote: string; source: string };
  status: "pending" | "running" | "done";
  verdict: Verdict | null;
  attempts: Attempt[];
  added_restrictions: Assumption[];
  /** Why an earlier specification was violated before a later one passed, or empty. */
  earlier_violation: string;
  fix: { explanation: string; patch: string; evidence: Evidence } | null;
}

/** One property, reduced to what a person wants to know about it. */
export interface Finding {
  id: string;
  title: string;
  statement: string;
  verdict: Verdict | null;
  asked: boolean;
  inferred: boolean;
  /** An earlier specification was violated before this one passed. */
  overruled: boolean;
  reason: string;
  /** The values that break it. One step without a label unless a value changes on the way. */
  example: Step[];
  replayed: boolean;
  explanation: string;
  patch: string;
  patch_explanation: string;
  patched: Verdict | null;
  /** The finding whose correction is the same as this one's and passes here too. */
  covered_by: string;
  conditions: string[];
  limitations: string[];
}

/** The answer of a run, ahead of everything that led to it. */
export interface Digest {
  verdict: Verdict | null;
  headline: string;
  findings: Finding[];
}

/** What was sent to the model and everything that came back. */
export interface Exchange {
  sequence: number;
  at: string;
  prompt: string;
  thinking: string;
  reply: string;
  seconds: number;
  tokens: number;
  /** The most tokens the model may write. */
  limit: number;
  /** Unset while the model is still writing. */
  done: boolean;
  /** The name of the model that was asked. */
  model: string;
  /** Set if this answers a follow-up question of the user. */
  question: string;
}

export type RunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface Run {
  id: string;
  project_id: string;
  /** The run this one continues. */
  previous_id?: string | null;
  objective: string;
  model: string;
  status: RunStatus;
  understanding: string;
  questions: { question: string; assumption: string; answer: string }[];
  exclusions: { subject: string; reason: string }[];
  properties: Property[];
  error: string;
}
