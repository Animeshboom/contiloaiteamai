import fs from "fs"
import path from "path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig, type Plugin } from "vite"

// `vite build --mode localpreview` (npm run build:local, and Docker Compose) builds an app that signs in
// against the local API. That mode never reads .env.production; these overrides also beat .env.local and
// variables set in the shell. Normal builds are not affected.
const LOCAL_ONLY = {
  "import.meta.env.VITE_SUPABASE_URL": '""',
  "import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY": '""',
  "import.meta.env.VITE_API_BASE_URL": '""',
}

// public/_headers is the Cloudflare Pages header file and names the production Supabase project. A local build
// has no use for it.
let outDir = "dist"
const dropHostingHeaders: Plugin = {
  name: "local-preview-without-hosting-headers",
  configResolved(config) {
    outDir = path.resolve(config.root, config.build.outDir)
  },
  closeBundle() {
    fs.rmSync(path.join(outDir, "_headers"), { force: true })
  },
}

export default defineConfig(({ mode }) => ({
  define: mode === "localpreview" ? LOCAL_ONLY : {},
  plugins: [react(), tailwindcss(), mode === "localpreview" && dropHostingHeaders],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "./src") } },
  build: {
    rolldownOptions: {
      output: {
        // Stable vendor chunks: cached across deploys, and charts load only on pages that use them.
        codeSplitting: {
          groups: [
            { name: "react", test: /[\\/]node_modules[\\/](react|react-dom|react-router|react-router-dom|scheduler)[\\/]/ },
            { name: "query", test: /[\\/]node_modules[\\/]@tanstack[\\/]/ },
            { name: "charts", test: /[\\/]node_modules[\\/](recharts|d3-[^\\/]+|victory-vendor)[\\/]/ },
            { name: "radix", test: /[\\/]node_modules[\\/]@radix-ui[\\/]/ },
          ],
        },
      },
    },
  },
  server: {
    port: 5173,
    proxy: { "/api": { target: process.env.VITE_API_PROXY ?? "http://localhost:8000", changeOrigin: true } },
  },
}))
