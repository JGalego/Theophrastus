import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  root: import.meta.dirname,
  publicDir: false,
  plugins: [react()],
  server: { proxy: { "/api": "http://127.0.0.1:8080" } },
  build: {
    outDir: "../../src/theophrastus/static",
    emptyOutDir: true,
    target: "es2024",
    license: { fileName: "licences.txt" },
  },
});
