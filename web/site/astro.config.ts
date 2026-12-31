import react from "@astrojs/react";
import { defineConfig } from "astro/config";

export default defineConfig({
  site: "https://jgalego.github.io",
  base: "/Theophrastus",
  outDir: "../dist/site",
  integrations: [react()],
  markdown: { shikiConfig: { theme: "css-variables" } },
  devToolbar: { enabled: false },
  vite: {
    worker: { format: "es" },
    build: { target: "es2024", chunkSizeWarningLimit: 1000, license: { fileName: "licences.md" } },
    // These find their WebAssembly next to their own code, which bundling in development breaks.
    optimizeDeps: { exclude: ["@yowasp/yosys", "pyodide", "@wllama/wllama"] },
  },
});
