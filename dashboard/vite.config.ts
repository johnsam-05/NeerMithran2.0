import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// During development the dashboard runs on Vite (port 5173) and forwards API
// and WebSocket traffic to the gateway on port 8000.
export default defineConfig({
  plugins: [react()],
  // Served locally by the gateway, so one bundle is fine.
  build: { chunkSizeWarningLimit: 1000 },
  server: {
    proxy: {
      "/api": "http://localhost:8000",
      "/ws": { target: "ws://localhost:8000", ws: true },
    },
  },
});
