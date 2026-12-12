import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, type Plugin } from "vite";

/** The page CSP forbids inline scripts; Vite's dev server needs one for React refresh. Dev only. */
const devCsp = (): Plugin => ({
  name: "chessvision-dev-csp",
  apply: "serve",
  transformIndexHtml: (html) => html.replace(/<meta http-equiv="Content-Security-Policy"[^>]*>\n?/, ""),
});

export default defineConfig({
  root: "frontend",
  base: "./",
  plugins: [react(), tailwindcss(), devCsp()],
  build: { outDir: "../dist/renderer", emptyOutDir: true, sourcemap: false, target: "chrome130" },
  server: { port: 5173, strictPort: true, host: "127.0.0.1" },
  test: {
    root: ".",
    include: ["tests/**/*.test.{ts,tsx}"],
    environment: "jsdom",
    setupFiles: ["tests/setup.ts"],
    css: false,
  },
} as never);
