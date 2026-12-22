import { defineConfig } from '@playwright/test'

/** Builds in `e2e` mode into dist-e2e. Only that mode accepts the synthetic fixtures. */
export default defineConfig({
  testDir: 'tests/e2e',
  testIgnore: '**/._*',
  timeout: 30_000,
  workers: 3,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5179',
    locale: 'zh-TW',
    timezoneId: 'America/Vancouver',
    launchOptions: { args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'] },
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'phone', use: { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 2 } },
    { name: 'desktop', use: { viewport: { width: 1440, height: 900 } } },
  ],
  webServer: {
    command: 'npx vite build --mode e2e --outDir dist-e2e && npx vite preview --outDir dist-e2e --port 5179',
    url: 'http://localhost:5179',
    timeout: 120_000,
    reuseExistingServer: false,
  },
})
