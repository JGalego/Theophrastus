import { url } from "../links";

const TRIED = "isolation";

/** Lets the model use several processor cores, for which the page has to load twice at first. */
export async function isolate(): Promise<void> {
  const possible = "serviceWorker" in navigator && !sessionStorage.getItem(TRIED);
  if (crossOriginIsolated || !possible) return;
  sessionStorage.setItem(TRIED, "true");
  await navigator.serviceWorker.register(url("isolation.js"));
  await navigator.serviceWorker.ready;
  location.reload();
  await new Promise(() => {});
}
