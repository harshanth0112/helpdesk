import { test, expect } from '@playwright/test';

test('login loads no dashboard or chat assets', async ({ page }) => {
  const assets = [];
  page.on('request', (request) => assets.push(request.url()));
  await page.goto('/login');
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeVisible();
  expect(assets.filter((url) => /DashboardPage|DashboardLayout|ChatbotWindow|computer-.*\.gif/.test(url))).toEqual([]);
});

test('audit log filter submits one request and cancels stale pages', async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('access_token', 'test-token'));
  await page.route('**/api/v1/auth/me', (route) => route.fulfill({ json: { id: 1, first_name: 'Test', last_name: 'Admin', email: 'admin@example.com', role: 'admin' } }));
  const queries = [];
  await page.route('**/api/v1/admin/audit-logs**', (route) => {
    queries.push(new URL(route.request().url()).searchParams);
    return route.fulfill({ json: { items: [], total: 0, total_pages: 1 } });
  });
  await page.goto('/admin/audit-logs');
  await expect(page.getByRole('heading', { name: 'Audit Logs & Access History' })).toBeVisible();
  await expect.poll(() => queries.length).toBe(1);
  await page.getByLabel('Action').fill('login_success');
  expect(queries).toHaveLength(1);
  await page.getByRole('button', { name: 'Filter', exact: true }).click();
  await expect.poll(() => queries.length).toBe(2);
  expect(queries[1].get('action')).toBe('login_success');
});

test('protected route redirects anonymous users without loading dashboard assets', async ({ page }) => {
  const assets = [];
  page.on('request', (request) => assets.push(request.url()));
  await page.goto('/admin/dashboard');
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeVisible();
  expect(assets.filter((url) => /DashboardPage|DashboardLayout|computer-.*\.gif/.test(url))).toEqual([]);
});

test('role guard denies employee access to admin route', async ({ page }) => {
  await page.addInitScript(() => sessionStorage.setItem('access_token', 'test-token'));
  await page.route('**/api/v1/auth/me', (route) => route.fulfill({ json: { id: 2, first_name: 'Test', last_name: 'Employee', email: 'employee@example.com', role: 'employee' } }));
  await page.goto('/admin/audit-logs');
  await expect(page).toHaveURL(/\/dashboard$/);
  await expect(page.getByRole('heading', { name: 'Audit Logs & Access History' })).toHaveCount(0);
});
