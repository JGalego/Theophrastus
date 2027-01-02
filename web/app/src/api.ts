/** The REST API of the server that also served this page. */

import { useCallback, useEffect, useRef, useState } from "react";
import type { RunStatus, Verdict } from "../../shared/types";

export interface RunSummary {
  id: string;
  objective: string;
  status: RunStatus;
  created_at: string;
  verdicts: Partial<Record<Verdict, number>>;
}

export interface Project {
  id: string;
  name: string;
  origin: string;
  runs: RunSummary[];
}

export interface ModelStatus {
  /** What the server calls this choice. */
  id: string;
  name: string;
  provider: string;
  /** Why it cannot be used, or empty. */
  problem: string;
}

export interface Health {
  /** Those to choose from, the default one first. */
  models: ModelStatus[];
  /** Where more models can be listed. */
  models_file: string;
  version: string;
  model: string;
  /** Why the model cannot be used, or empty. */
  model_problem: string;
  /** Why no engine can run, or empty. */
  engine_problem: string;
  engines: {
    name: string;
    title: string;
    languages: string[];
    strengths: string;
    homepage: string;
    ready: boolean;
  }[];
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const reply = await fetch(`/api${path}`, init);
  if (!reply.ok) {
    const { detail } = await reply.json().catch(() => ({ detail: reply.statusText }));
    throw new Error(typeof detail === "string" ? detail : "The request is not valid.");
  }
  return reply.status === 204 ? (undefined as T) : reply.json();
}

export function send<T>(method: string, path: string, body: unknown): Promise<T> {
  const headers = { "Content-Type": "application/json" };
  return request<T>(path, { method, headers, body: JSON.stringify(body) });
}

/** Loads something once and again whenever `reload` is called. */
export function useResource<T>(path: string) {
  const [data, setData] = useState<T>();
  const [problem, setProblem] = useState("");
  const loading = useRef(false);
  const outdated = useRef(false);
  // One request runs at a time, so that an older answer never replaces a newer one.
  const reload = useCallback(async () => {
    outdated.current = true;
    if (loading.current) return;
    loading.current = true;
    while (outdated.current) {
      outdated.current = false;
      try {
        setData(await request<T>(path));
        setProblem("");
      } catch (error) {
        setProblem(explain(error));
      }
    }
    loading.current = false;
  }, [path]);
  useEffect(() => {
    reload();
  }, [reload]);
  return { data, problem, reload };
}

/** Does what the user asked for and keeps what went wrong with it. */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  async function act(action: () => Promise<unknown>) {
    setBusy(true);
    setProblem("");
    try {
      await action();
    } catch (error) {
      setProblem(explain(error));
    }
    setBusy(false);
  }
  return { busy, problem, act };
}

export function explain(error: unknown): string {
  if (error instanceof TypeError) return "The server is unreachable.";
  return error instanceof Error ? error.message : String(error);
}
