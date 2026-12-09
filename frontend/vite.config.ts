import tailwindcss from '@tailwindcss/vite';
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';
import { configDefaults } from 'vitest/config';
import { VitePWA } from 'vite-plugin-pwa';

// Inside Docker Compose the backend is reachable as http://backend:8000.
const backendUrl = process.env.BACKEND_URL ?? 'http://localhost:8000';

export default defineConfig({
  plugins: [
    react(),
    tailwindcss(),
    VitePWA({
      registerType: 'autoUpdate',
      includeAssets: ['icon.svg'],
      manifest: {
        name: 'Graphic Novel Studio',
        short_name: 'GN Studio',
        description: 'Brainstorm, structure and storyboard a graphic novel by voice.',
        theme_color: '#18181b',
        background_color: '#18181b',
        display: 'standalone',
        start_url: '/',
        icons: [{ src: 'icon.svg', sizes: 'any', type: 'image/svg+xml', purpose: 'any' }],
      },
      // Backend URLs opened as pages or downloads (export ZIP, images) must reach the backend,
      // not get the app shell back from the service worker.
      workbox: { navigateFallbackDenylist: [/^\/(api|media|ws|health)(\/|$)/] },
      devOptions: { enabled: false },
    }),
  ],
  server: {
    host: true,
    port: 5173,
    // Reached over Tailscale by machine name or its HTTPS (tailscale serve) name.
    allowedHosts: ['.ts.net', 'kserv'],
    proxy: {
      '/health': backendUrl,
      '/api': backendUrl,
      '/media': backendUrl,
      '/ws': { target: backendUrl, ws: true },
    },
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    exclude: [...configDefaults.exclude, 'e2e/**'], // Playwright's, run with npm run e2e.
  },
});
