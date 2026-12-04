import { chromium } from '@playwright/test';

const baseURL = process.env.QA_BASE_URL || 'http://127.0.0.1:5191';
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROME_PATH || undefined });
const results = [];
const widths = process.env.WIDTHS?.split(',').map(Number) || [1440, 390];

for (const width of widths) {
  const viewport = { width, height: width >= 1024 ? 900 : 844 };
  const context = await browser.newContext({ viewport, serviceWorkers: 'block' });
  const page = await context.newPage();
  if (process.env.THROTTLE === '1') {
    const cdp = await context.newCDPSession(page);
    await cdp.send('Network.enable');
    await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 150, downloadThroughput: 200_000, uploadThroughput: 93_750 });
    await cdp.send('Emulation.setCPUThrottlingRate', { rate: 4 });
  }
  await page.addInitScript(() => {
    window.__perf = { lcp: null, cls: 0 };
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) window.__perf.lcp = entry.startTime;
    }).observe({ type: 'largest-contentful-paint', buffered: true });
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) if (!entry.hadRecentInput) window.__perf.cls += entry.value;
    }).observe({ type: 'layout-shift', buffered: true });
  });
  const responses = [];
  page.on('response', async (response) => {
    if (new URL(response.url()).origin !== baseURL) return;
    const headers = await response.allHeaders().catch(() => ({}));
    responses.push({ url: new URL(response.url()).pathname, status: response.status(), bytes: Number(headers['content-length']) || 0, encoding: headers['content-encoding'] || 'identity' });
  });
  for (const cache of ['cold', 'warm']) {
    if (cache === 'cold') await context.clearCookies();
    await page.goto(`${baseURL}/login`, { waitUntil: 'networkidle' });
    await page.waitForTimeout(250);
    const timing = await page.evaluate(() => {
      const nav = performance.getEntriesByType('navigation')[0];
      return { domContentLoadedMs: nav.domContentLoadedEventEnd, loadMs: nav.loadEventEnd, transferBytes: performance.getEntriesByType('resource').reduce((sum, item) => sum + item.transferSize, nav.transferSize), ...window.__perf };
    });
    results.push({ viewport: viewport.width, cache, requests: responses.splice(0), ...timing });
  }
  await context.close();
}
await browser.close();
console.log(JSON.stringify(results, null, 2));
