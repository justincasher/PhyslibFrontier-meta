import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The Arena's backend (Arena/backend/server.py) answers the API and signing in; while
// developing, the pages come from Vite and those requests go on to it. Set ARENA to use
// another server, e.g. ARENA=https://arena.physlib.io to read the live one.
const target = process.env.ARENA || "http://127.0.0.1:8876";
const proxy = { "/api": { target, changeOrigin: true }, "/auth": { target, changeOrigin: true } };

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
  // Every asset is a file of its own: the server's security policy allows scripts only from
  // the Arena itself, never inline.
  build: { assetsDir: "assets", assetsInlineLimit: 0, chunkSizeWarningLimit: 700 },
});
