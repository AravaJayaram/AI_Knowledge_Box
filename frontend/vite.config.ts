import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// The backend serves /items, /ingest and /query with no /api prefix.
// The frontend always calls /api/... so the browser stays same-origin in
// development; the proxy strips /api before forwarding to FastAPI.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
})
