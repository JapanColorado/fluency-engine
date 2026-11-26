import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// During development, proxy API/audio to the Python server (fe serve).
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://127.0.0.1:8765",
      "/audio": "http://127.0.0.1:8765",
    },
  },
  build: { outDir: "dist", sourcemap: false },
});
