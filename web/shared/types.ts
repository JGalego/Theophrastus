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

export type RunStatus = "queued" | "running" | "completed" | "failed" | "cancelled";

export interface Run {
  id: string;
  project_id: string;
  objective: string;
  model: string;
  status: RunStatus;
  understanding: string;
  questions: { question: string; assumption: string; answer: string }[];
  exclusions: { subject: string; reason: string }[];
  properties: Property[];
  error: string;
}
