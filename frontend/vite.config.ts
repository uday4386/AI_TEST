import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Dev-server proxy keeps the browser on relative /api/v1 URLs (no CORS, no
// localhost calls from browser code); the backend runs on :8000 on the same
// machine. `allowedHosts: true` lets the dev server run behind the Arena
// preview proxy ({port}-{sandbox}.e2b.app) and any LAN hostname - fine for a
// local development tool.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    allowedHosts: true,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    allowedHosts: true,
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['src/test/setup.ts'],
    css: false,
  },
})
