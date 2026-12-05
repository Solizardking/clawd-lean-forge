import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The page talks only to the local forge API (`clawd-forge serve`, 127.0.0.1:8787).
const backend = process.env.FORGE_API ?? "http://127.0.0.1:8787";

export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, proxy: { "/api": { target: backend, changeOrigin: false } } },
});
