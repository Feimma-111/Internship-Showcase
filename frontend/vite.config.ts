import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` serves the site on :5174 with instant reload and forwards /api
// to the Python server on :8100 (`python main.py`). `npm run build` writes the
// finished site to dist/, which the Python server then serves itself.
export default defineConfig({
  plugins: [react()],
  // The charting library makes the bundle ~560 kB; fine for a site served
  // from your own computer.
  build: { chunkSizeWarningLimit: 800 },
  server: {
    port: 5174,
    proxy: { "/api": "http://127.0.0.1:8100" },
  },
});
