import { url } from "../links";

/** What the visitor wrote, which has to survive that the page loads again. */
export interface Draft {
  example: string;
  source: string;
  specification: string;
}

const KEY = "draft";

/** Lets a model use several processor cores, for which the page has to load once more. */
export async function isolate(draft: Draft): Promise<void> {
  if (crossOriginIsolated) return;
  try {
    if (sessionStorage.getItem(KEY)) return; // It did not help before.
    await navigator.serviceWorker.register(url("isolation.js"));
    await navigator.serviceWorker.ready;
    sessionStorage.setItem(KEY, JSON.stringify(draft));
  } catch {
    return; // The model uses one core.
  }
  location.reload();
}

/** Returns what the visitor wrote for an example if `isolate` loaded the page again. */
export function resume(example: string): Draft | undefined {
  try {
    const draft: Draft = JSON.parse(sessionStorage.getItem(KEY) ?? "{}");
    if (draft.example !== example) return;
    sessionStorage.setItem(KEY, "{}");
    return draft;
  } catch {
    return; // The browser does not let the page store anything.
  }
}
