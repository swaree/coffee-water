import { defineConfig } from "vite";

// BASE_PATH lets the site live under a sub-path (GitHub Pages serves it at /<repo>/).
export default defineConfig({
  base: process.env.BASE_PATH ?? "/",
  build: { target: "es2022", chunkSizeWarningLimit: 1500 },
  worker: { format: "es" },
});
