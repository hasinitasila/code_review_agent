import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const PROXY_TARGET = process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/review': {
        target: PROXY_TARGET,
        changeOrigin: true,
      },
      '/samples': {
        target: PROXY_TARGET,
        changeOrigin: true,
      },
      '/config': {
        target: PROXY_TARGET,
        changeOrigin: true,
      },
      '/health': {
        target: PROXY_TARGET,
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: './src/testSetup.js',
  },
})
