import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const certDir = path.resolve(here, '../certs')
const keyFile = path.join(certDir, 'dev-key.pem')
const certFile = path.join(certDir, 'dev-cert.pem')
// Serve the dev server over HTTPS when the dev certificate exists (backend/scripts/generate_dev_cert.py)
const https = fs.existsSync(keyFile) && fs.existsSync(certFile)
  ? { key: fs.readFileSync(keyFile), cert: fs.readFileSync(certFile) }
  : undefined
const backend = process.env.VITE_BACKEND_URL || 'https://localhost:8443'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    https,
    proxy: {
      // Browser -> Vite (TLS) -> FastAPI (TLS). secure:false only because the local dev cert is self-signed.
      '/api': { target: backend, changeOrigin: true, secure: false, rewrite: (p) => p.replace(/^\/api/, '') },
    },
  },
  build: { chunkSizeWarningLimit: 900 },
})
