/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev: Vite serves the app on :5190 and forwards every /v1 call to FastAPI on :8040.
// Prod: `npm run build` writes into ../backend/static; FastAPI serves those files with an SPA fallback,
// so /app/documents/123 loads index.html and React Router picks the page.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  build: { outDir: "../backend/static", emptyOutDir: true },
  server: { port: 5190, strictPort: true, proxy: { "/v1": "http://localhost:8040" } },
  preview: { port: 5190, strictPort: true, proxy: { "/v1": "http://localhost:8040" } },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
