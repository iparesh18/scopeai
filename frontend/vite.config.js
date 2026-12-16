import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Vite config — the dev server runs on http://localhost:5173 (allowed by the backend's CORS settings).
export default defineConfig({
  plugins: [react()],
  server: { port: 5173 },
});
