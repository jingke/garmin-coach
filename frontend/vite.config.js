import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      // 开发环境把 /api 代理到 FastAPI，避免 CORS
      '/api': 'http://localhost:8000',
    },
  },
})
