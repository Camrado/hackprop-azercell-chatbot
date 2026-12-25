import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// The UI is served by FastAPI (one deployable app): the build goes into ../app/static,
// which app/main.py serves at "/" (+ /assets). In dev, /ui is proxied to the local app.
export default defineConfig({
  plugins: [react()],
  build: { outDir: "../app/static", emptyOutDir: true },
  server: { proxy: { "/ui": "http://127.0.0.1:8080", "/health": "http://127.0.0.1:8080" } },
  test: { environment: "jsdom" },
});
