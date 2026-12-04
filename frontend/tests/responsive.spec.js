import { test, expect } from '@playwright/test';

const viewports = [
  [320, 568], [360, 800], [375, 667], [390, 844], [412, 915], [430, 932],
  [768, 1024], [1024, 768], [1280, 720], [1440, 900], [1920, 1080],
];

const publicRoutes = [
  ['home', '/'],
  ['login', '/login'],
  ['register', '/register'],
  ['forgot-password', '/forgot-password'],
  ['reset-password', '/reset-password'],
];

for (const [width, height] of viewports) {
  test.describe(`${width}x${height}`, () => {
    test.use({ viewport: { width, height } });

    for (const [name, route] of publicRoutes) {
      test(`${name} fits viewport`, async ({ page }) => {
        await page.goto(route);
        await expect(page.locator('main')).toBeVisible();
        await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);

        const clippedControls = await page.evaluate(() => [...document.querySelectorAll('main input, main select, main textarea, main button')]
          .filter((element) => element.getClientRects().length)
          .filter((element) => {
            const box = element.getBoundingClientRect();
            return box.left < -1 || box.right > window.innerWidth + 1;
          })
          .map((element) => element.outerHTML.slice(0, 100)));
        expect(clippedControls).toEqual([]);

        if ([320, 390, 768, 1440].includes(width) && ['home', 'login', 'register'].includes(name)) {
          await page.screenshot({ path: `test-results/screenshots/${name}-${width}x${height}.png`, fullPage: true, animations: 'disabled' });
        }
      });
    }
  });
}

test('public entry links navigate', async ({ page }) => {
  await page.goto('/');
  await page.getByRole('link', { name: /sign in to helpdesk/i }).click();
  await expect(page).toHaveURL(/\/login$/);
  await page.getByRole('link', { name: /register here/i }).click();
  await expect(page).toHaveURL(/\/register$/);
});

test('registration reports missing required information', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/register');
  await page.getByRole('button', { name: /request account approval/i }).click();
  await expect(page.locator('[aria-invalid="true"]').first()).toBeVisible();
});
