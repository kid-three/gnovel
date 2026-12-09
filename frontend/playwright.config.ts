import { defineConfig, devices } from '@playwright/test';

const PORT = 5174; // Not 5173, so a running dev server is left alone.

/**
 * Browser tests: the real app in Chromium (phone) and WebKit (iPhone, Safari's engine).
 * The API is mocked per test (e2e/api.ts) and audio is faked (e2e/fakeAudio.ts), so no backend
 * is needed and nothing calls a paid service. Screenshots land in e2e/screenshots/.
 */
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: true,
  reporter: [['list']],
  use: { baseURL: `http://localhost:${PORT}`, trace: 'off' },
  projects: [
    {
      name: 'phone-chromium',
      use: {
        ...devices['Pixel 7'],
        // A fake microphone (a test tone) for the dictation test; no permission prompt.
        launchOptions: {
          args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'],
        },
      },
    },
    { name: 'iphone-webkit', use: { ...devices['iPhone 15'] } },
    // iPhone SE (1st gen, 320 px wide): the narrowest screen, catches what does not fit.
    { name: 'iphone-se-webkit', use: { ...devices['iPhone SE'] } },
  ],
  webServer: {
    command: `npm run dev -- --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: true,
    // Anything not mocked fails fast instead of reaching a real backend.
    env: { BACKEND_URL: 'http://127.0.0.1:9' },
  },
});
