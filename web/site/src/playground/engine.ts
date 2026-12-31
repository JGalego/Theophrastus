import { type Remote, wrap } from "comlink";
import type { Engine } from "./engine.worker";

let worker: Worker | undefined;
let remote: Remote<Engine> | undefined;

/** Returns the engine and starts loading it when it is needed for the first time. */
export function engine(): Remote<Engine> {
  if (!remote) {
    worker = new Worker(new URL("./engine.worker.ts", import.meta.url), { type: "module" });
    remote = wrap<Engine>(worker);
  }
  return remote;
}

export function stopEngine() {
  worker?.terminate();
  remote = undefined;
}
