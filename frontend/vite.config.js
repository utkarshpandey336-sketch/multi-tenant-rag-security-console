import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Tailwind v4 needs no tailwind.config.js or postcss.config.js: the Vite plugin below
// plus `@import "tailwindcss";` in src/index.css is the whole setup.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    host: "127.0.0.1",
    // The backend's CORS allow-list is exactly localhost:5173 / 127.0.0.1:5173.
    // strictPort makes Vite FAIL if 5173 is busy instead of silently moving to 5174
    // (which the API would then reject with a confusing CORS error).
    port: 5173,
    strictPort: true,
  },
});
