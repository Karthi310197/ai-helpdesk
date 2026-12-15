import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    // A leading dot allows the domain and all its subdomains,
    // so a new quick-tunnel address works without editing this file
    allowedHosts: [".trycloudflare.com"],
    proxy: {
      // The browser calls /api/..., and Vite forwards it to the backend without the /api part
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ""),
      },
    },
  },
});