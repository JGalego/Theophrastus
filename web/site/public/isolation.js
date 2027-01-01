// Adds the headers that let the playground use several processor cores, which GitHub Pages cannot
// send. Only the page itself and its workers need them.
const PLAYGROUND = new URL("playground/", location.href).pathname;

addEventListener("install", () => skipWaiting());
addEventListener("activate", (event) => event.waitUntil(clients.claim()));
addEventListener("fetch", (event) => {
  const { url, mode, destination } = event.request;
  const { origin, pathname } = new URL(url);
  const wanted = mode === "navigate" ? pathname.startsWith(PLAYGROUND) : destination === "worker";
  if (origin === location.origin && wanted) event.respondWith(isolated(event.request));
});

async function isolated(request) {
  const response = await fetch(request);
  // A redirect of a page has no status and has to reach the browser as it is.
  if (response.status === 0) return response;
  const headers = new Headers(response.headers);
  headers.set("Cross-Origin-Embedder-Policy", "require-corp");
  headers.set("Cross-Origin-Opener-Policy", "same-origin");
  const { status, statusText } = response;
  return new Response(response.body, { status, statusText, headers });
}
