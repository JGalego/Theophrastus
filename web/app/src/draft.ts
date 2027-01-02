/** Carries an example to a form that starts a run: its code, specification and question. */

import type { Files } from "./files";

export interface Draft {
  objective: string;
  sources: Files;
  documents: Files;
}

interface Loaded {
  file: string;
  objective: string;
  source: string;
  specification: string;
}

/** The specification travels as a document, which is where a new run takes notes from. */
export function draftOf({ file, objective, source, specification }: Loaded): Draft {
  const note = file.replace(/\.(\w+)$/, ".spec.$1");
  return {
    objective,
    sources: new Map([[file, new File([source], file)]]),
    documents: new Map([[note, new File([specification], note)]]),
  };
}

let draft: Draft | undefined;

export function prepare(next: Draft) {
  draft = next;
}

/** Returns what was prepared, if anything. */
export const prepared = () => draft;

/** Forgets it, so that a later visit starts empty. */
export function discard() {
  draft = undefined;
}
