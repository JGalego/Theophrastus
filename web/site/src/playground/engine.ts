import { type Remote, wrap } from "comlink";
import type { Engine } from "./engine.worker";
import { failure } from "./program";

interface Started {
  worker: Worker;
  engine: Remote<Engine>;
  failed: Promise<never>;
}

let started: Started | undefined;

/**
 * Asks the engine, which starts loading when it is needed for the first time. After a failure the
 * next question gets a new engine, because a broken one does not recover.
 */
export async function ask<T>(question: (engine: Remote<Engine>) => Promise<T>): Promise<T> {
  if (!started) {
    const worker = new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module" });
    started = { worker, engine: wrap<Engine>(worker), failed: failure(worker) };
  }
  const asked = started;
  try {
    return await Promise.race([question(asked.engine), asked.failed]);
  } catch (error) {
    if (started === asked) stopEngine();
    throw error;
  }
}

export function stopEngine() {
  started?.worker.terminate();
  started = undefined;
}
