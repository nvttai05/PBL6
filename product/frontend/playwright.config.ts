import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './e2e', workers: 1, retries: 0,
  timeout: 90000,
  outputDir: process.env.ROBONOSE_E2E_OUTPUT || '../../runtime/product/e2e/artifacts',
  reporter: [['list'], ['json', { outputFile: process.env.ROBONOSE_E2E_REPORT || '../../runtime/product/stage07_browser_results.json' }]],
  use: { baseURL: process.env.ROBONOSE_E2E_URL || 'http://127.0.0.1:8001',
    channel: 'msedge', headless: true, screenshot: 'only-on-failure', trace: 'retain-on-failure' },
})
