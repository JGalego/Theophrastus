import { createHash } from "node:crypto";
import { existsSync, readFileSync } from "node:fs";
import react from "@astrojs/react";
import { defineConfig } from "astro/config";

// Names the engines by their content in their addresses, so that no cache pairs the scripts of
// one build with the engines of another. The same engines always get the same name.
const ENGINES = ["cbmc/cbmc.mjs", "cbmc/cbmc.wasm", "python/packages.zip"];
const build = createHash("sha256");
for (const file of ENGINES) {
  const path = new URL(`public/${file}`, import.meta.url);
  if (existsSync(path)) build.update(readFileSync(path));
}

export default defineConfig({
  site: "https://jgalego.github.io",
  base: "/Theophrastus",
  outDir: "../dist/site",
  integrations: [react()],
  markdown: { shikiConfig: { theme: "css-variables" } },
  devToolbar: { enabled: false },
  vite: {
    define: { "import.meta.env.BUILD": JSON.stringify(build.digest("hex").slice(0, 12)) },
    worker: { format: "es" },
    build: { target: "es2024", chunkSizeWarningLimit: 1000, license: { fileName: "licences.md" } },
    // These find their WebAssembly next to their own code, which bundling in development breaks.
    optimizeDeps: { exclude: ["@yowasp/yosys", "pyodide", "@wllama/wllama"] },
  },
});
