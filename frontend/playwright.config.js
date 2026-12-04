import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  outputDir: './test-results',
  reporter: 'list',
  workers: 1,
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.QA_BASE_URL || 'http://127.0.0.1:5190',
    launchOptions: { executablePath: process.env.CHROME_PATH || undefined },
    trace: 'off',
  },
});
