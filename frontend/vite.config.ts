import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const host = '0.0.0.0';
const port = 5173;
const proxy = {
  '/api': {
    target: process.env.VITE_API_PROXY || 'http://127.0.0.1:8000',
    changeOrigin: false,
  },
};

export default defineConfig({
  plugins: [react()],
  server: { host, port, strictPort: true, proxy },
  preview: { host, port, strictPort: true, proxy },
  build: { cssCodeSplit: true, manifest: true },
});
