import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5192,
    allowedHosts: true,
    proxy: {
      "/ws": {
        target: "ws://localhost:8018",
        ws: true,
      },
      "/api": {
        target: "http://localhost:8018",
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4174,
  },
});
