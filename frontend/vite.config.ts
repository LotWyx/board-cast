import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

// Адрес бэкенда для dev-сервера: запросы /api/* уходят туда без префикса /api
const backend = process.env.BACKEND_URL ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': { target: backend, changeOrigin: true, ws: true, rewrite: (path) => path.replace(/^\/api/, '') },
    },
  },
});
