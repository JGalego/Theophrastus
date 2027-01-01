/** A verification program in a worker of its own, so that it can be stopped. */
export interface Program {
  /** Resolves when the program is ready to run. */
  version(): Promise<string>;
  /** Returns the text files the program wrote. */
  run(script: string, files: Files): Promise<Files>;
}

export type Files = Record<string, string>;

/** Rejects when a worker fails, for example because the site has changed since the page loaded. */
export function failure(worker: Worker): Promise<never> {
  return new Promise((_, reject) => {
    worker.onerror = () => reject(new Error("The engine failed. Load the page again."));
  });
}
