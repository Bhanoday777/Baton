import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// /api is proxied to the FastAPI service (compose: http://api:8000, local: http://localhost:8000).
const target = process.env.VITE_API_PROXY ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  worker: { format: "es" },
  server: { port: 5173, proxy: { "/api": { target, changeOrigin: true } } },
});
