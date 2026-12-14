import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// In development, /api calls go to the backend on port 8000.
const proxy = { '/api': { target: process.env.API_URL || 'http://localhost:8000', changeOrigin: true } };

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy },
  preview: { port: 4173, proxy },
});
