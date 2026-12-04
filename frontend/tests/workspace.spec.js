import { test, expect } from '@playwright/test';
import AxeBuilder from '@axe-core/playwright';
import { mkdir, writeFile } from 'node:fs/promises';

test.skip(!process.env.QA_FIXTURE_PASSWORD, 'Run tests/isolated_run.py for disposable accounts and API');
const evidence = 'test-results/evidence';

async function login(page, role, origin = process.env.QA_BASE_URL) {
  await page.goto(origin + '/login');
  await page.getByLabel('Corporate Email Address').fill(role + '@example.com');
  await page.getByLabel('Password', { exact: true }).fill(process.env.QA_FIXTURE_PASSWORD);
  await page.getByRole('button', { name: 'Sign In', exact: true }).click();
  await expect(page).toHaveURL(origin + '/' + role + '/dashboard');
  await expect(page.getByRole('heading', { name: /welcome/i })).toBeVisible();
}

async function fits(page) {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
}

// The browser supplies the token obtained through normal login. Only status and
// requested application data leave the page, never the token or the password.
async function api(page, method, path, data) {
  return page.evaluate(async ({ method, url, data }) => {
    const res = await fetch(url, {
      method,
      headers: { Authorization: 'Bearer ' + sessionStorage.getItem('access_token'), 'Content-Type': 'application/json' },
      body: data === undefined ? undefined : JSON.stringify(data),
    });
    return { status: res.status, body: await res.json() };
  }, { method, url: process.env.QA_API + '/api/v1' + path, data });
}

async function logout(page) {
  const menu = page.getByRole('button', { name: 'Open navigation menu' });
  // A protected-route redirect may finish before its lazy dashboard shell mounts.
  await expect(page.locator('#workspace-navigation')).toBeAttached();
  if (await menu.isVisible()) await menu.click();
  await page.getByRole('button', { name: 'Logout' }).click();
  await expect(page).toHaveURL(/\/login$/);
}

test('expired access token refreshes and invalid session returns to login', async ({ page }) => {
  await login(page, 'employee');
  await page.evaluate(() => sessionStorage.setItem('access_token', 'invalid-access-token'));
  await page.reload();
  await expect(page.getByRole('heading', { name: /welcome/i })).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem('access_token'))).not.toBe('invalid-access-token');

  await page.evaluate(() => {
    sessionStorage.setItem('access_token', 'invalid-access-token');
    sessionStorage.setItem('refresh_token', 'invalid-refresh-token');
  });
  await page.reload();
  await expect(page).toHaveURL(/\/login$/);
  await expect(page.getByRole('button', { name: 'Sign In', exact: true })).toBeVisible();
  expect(await page.evaluate(() => sessionStorage.getItem('access_token'))).toBeNull();
  expect(await page.evaluate(() => sessionStorage.getItem('refresh_token'))).toBeNull();
});

test('employee, admin and technician complete a ticket lifecycle', async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, 'employee');
  const menu = page.getByRole('button', { name: 'Open navigation menu' });
  await menu.click();
  await expect(page.getByRole('button', { name: 'Close navigation', exact: true })).toBeFocused();
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).toBe('hidden');
  await page.keyboard.press('Shift+Tab');
  await expect(page.getByRole('button', { name: 'Logout' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(menu).toBeFocused();
  await expect.poll(() => page.evaluate(() => document.body.style.overflow)).not.toBe('hidden');
  await menu.click();
  await page.getByRole('link', { name: 'All Tickets' }).click();
  await expect(page.locator('#workspace-content')).toBeFocused();
  const cards = page.locator('main article');
  await expect(cards).toHaveCount(10);
  await expect(page.getByRole('table')).toHaveCount(0);
  await page.getByRole('button', { name: 'Next page' }).click();
  await expect(cards).toHaveCount(4);
  await page.getByLabel('Sort tickets').selectOption('updated_at');
  await expect(cards).toHaveCount(10);
  const sortResponse = page.waitForResponse(r => r.url().includes('sort_by=updated_at') && r.url().includes('sort_order=desc'));
  await page.getByRole('button', { name: 'Sort descending' }).click();
  expect((await sortResponse).ok()).toBe(true);
  await page.getByLabel('Ticket priority').selectOption('high');
  await expect(cards).toHaveCount(7);
  await page.getByRole('searchbox').fill('no-matching-issue');
  await page.getByRole('button', { name: 'Search', exact: true }).click();
  await expect(page.getByText('No Tickets Found')).toBeVisible();
  await page.getByRole('button', { name: 'Clear Filters' }).click();
  await expect(cards).toHaveCount(10);
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(page.getByRole('table')).toBeVisible();
  await expect(cards.first()).toBeHidden();
  await page.setViewportSize({ width: 320, height: 568 });
  await fits(page);
  // A controlled transport failure exercises the UI's loading and retry states.
  const ticketRequest = /\/api\/v1\/tickets\?/;
  let release;
  const held = new Promise(resolve => { release = resolve; });
  await page.route(ticketRequest, async route => { await held; await route.abort(); });
  await page.getByLabel('Ticket priority').selectOption('low');
  await expect(page.getByText('Loading records', { exact: false })).toBeAttached();
  release();
  await expect(page.getByRole('button', { name: /Retry Request/ })).toBeVisible();
  await page.unroute(ticketRequest);
  await page.getByRole('button', { name: /Retry Request/ }).click();
  await expect(page.getByText('No Tickets Found')).toBeVisible();
  await page.getByRole('button', { name: 'Clear Filters' }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(page.locator('main article').first()).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 720 });
  await expect(page.getByRole('table')).toBeVisible();
  await page.setViewportSize({ width: 320, height: 568 });
  await fits(page);
  await page.locator('#workspace-content').getByRole('link', { name: 'Create Ticket', exact: true }).click();
  await page.locator('#ticket-title').fill('QA laptop cannot connect to VPN');
  await page.locator('#ticket-desc').fill('The QA laptop cannot reach the VPN after waking from sleep.');
  await page.getByRole('button', { name: 'Dispatch Ticket' }).click();
  await expect(page).toHaveURL(/\/tickets\/\d+$/);
  const detail = new URL(page.url()).pathname;
  await expect(page.getByRole('heading', { name: 'QA laptop cannot connect to VPN' })).toBeVisible();
  const toast = page.getByRole('button', { name: 'Dismiss notification' }).last();
  await expect(toast).toBeInViewport();
  await toast.click();
  await page.getByLabel('Write a comment').fill('Retried on the test network.');
  await page.getByRole('button', { name: 'Post Comment' }).click();
  await expect(page.getByText('Retried on the test network.', { exact: true })).toBeVisible();
  expect((await api(page, 'PUT', detail, { title: 'QA laptop VPN follow-up', description: 'VPN connection still fails on the test laptop.' })).status).toBe(200);
  await page.goto('/admin/users');
  await expect(page).toHaveURL(/\/employee\/dashboard$/);
  expect((await api(page, 'GET', '/admin/users')).status).toBe(403);
  await logout(page);
  await login(page, 'admin');
  await page.goto(detail);
  await page.getByLabel('Assign Technician').selectOption({ label: 'QA Technician (technician@example.com)' });
  await page.getByRole('button', { name: 'Save Assignment' }).click();
  await expect(page.locator('main select').first()).toHaveValue('assigned');
  expect((await api(page, 'PATCH', detail + '/priority', { priority: 'critical' })).status).toBe(200);
  await page.goto('/admin/users');
  await page.getByRole('button', { name: /All Users|All Accounts|All Directory/i }).click();
  await expect(page.getByText('employee@example.com', { exact: true })).toBeVisible();
  await page.goto('/admin/categories');
  await page.getByRole('button', { name: 'Add Category' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toBeVisible();
  await dialog.getByLabel(/Category Name/).fill('QA peripherals');
  await dialog.getByRole('button', { name: 'Create Category' }).click();
  await expect(page.getByText('QA peripherals', { exact: true })).toBeVisible();
  await logout(page);
  await login(page, 'technician');
  await page.goto(detail);
  await expect(page.getByText('Critical', { exact: true }).first()).toBeVisible();
  await page.locator('main select').first().selectOption('in_progress');
  await page.getByRole('button', { name: 'Apply Status Transition' }).click();
  await page.getByRole('button', { name: 'Confirm Transition' }).click();
  await expect(page.getByRole('button', { name: 'Apply Status Transition' })).toBeDisabled();
  const notifications = await api(page, 'GET', '/tickets/user/notifications');
  expect(notifications.status).toBe(200);
  const assigned = notifications.body.find(n => n.ticket_id === Number(detail.split('/').pop()));
  expect(assigned).toBeTruthy();
  expect((await api(page, 'PATCH', '/tickets/user/notifications/' + assigned.id + '/read')).body.is_read).toBe(true);
  await page.getByRole('button', { name: 'Open IT Helpdesk Chat' }).click();
  await expect(page.getByRole('button', { name: 'Send message' })).toBeInViewport();
  await page.getByRole('button', { name: 'Toggle chat history' }).click();
  await expect(page.getByText('Conversations', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'New Chat', exact: true }).click();
  await page.getByRole('button', { name: 'Toggle chat history' }).click();
  await expect(page.getByRole('button', { name: /^Delete / }).first()).toBeVisible();
  await fits(page);
  await page.getByRole('button', { name: 'Close chatbot window' }).click();
  await logout(page);
});

test('mobile workspace layout, desktop reference and accessibility', async ({ page, browser }) => {
  test.setTimeout(240_000);
  await mkdir(evidence, { recursive: true });
  const baseline = await browser.newPage();
  const reports = { overflow: [], clippedControls: [], duplicateIds: [], smallTargets: [], accessibility: [], differences: [], matches: [], drawer: null };
  await page.emulateMedia({ reducedMotion: 'reduce' });
  await baseline.emulateMedia({ reducedMotion: 'reduce' });
  await login(page, 'admin');
  // Reuse the disposable admin session across the two test origins. A sixth
  // login in one fixture would trip the real API's 5/minute per-IP limit.
  const tokens = await page.evaluate(() => ({
    access: sessionStorage.getItem('access_token'),
    refresh: sessionStorage.getItem('refresh_token'),
  }));
  await baseline.addInitScript(({ access, refresh }) => {
    sessionStorage.setItem('access_token', access);
    sessionStorage.setItem('refresh_token', refresh);
  }, tokens);
  await baseline.goto(process.env.QA_REFERENCE_URL + '/admin/dashboard');
  await expect(baseline.getByRole('heading', { name: 'Welcome, QA' })).toBeVisible();
  const pages = [
    ['/admin/dashboard', 'Welcome, QA'], ['/admin/tickets', 'Tickets'], ['/employee/create-ticket', 'Submit Helpdesk Ticket'],
    ['/tickets/1', 'VPN access request 00'], ['/admin/users', 'User & Access Governance'],
    ['/admin/categories', null], ['/admin/audit-logs', null], ['/admin/recycle-bin', null], ['/profile', 'Profile & Security'],
  ];
  async function ready(tab, origin, route, heading) {
    await tab.goto(origin + route);
    await expect(heading ? tab.getByRole('heading', { name: heading, exact: true }) : tab.locator('main h1')).toBeVisible();
    await tab.waitForLoadState('networkidle');
  }
  for (const [route, heading] of pages) {
    const name = route.slice(1).replaceAll('/', '-');
    await page.setViewportSize({ width: 320, height: 568 });
    await ready(page, process.env.QA_BASE_URL, route, heading);
    for (const [width, height] of [[320,568],[360,800],[375,667],[390,844],[412,915],[430,932],[568,320],[844,390],[639,600],[640,600],[767,650],[768,1024],[1023,768],[1024,768],[1280,720],[1440,900],[1920,1080]]) {
      await page.setViewportSize({ width, height });
      await page.evaluate(() => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))));
      let actual = await page.evaluate(() => document.documentElement.scrollWidth);
      if (actual > width) {
        await page.waitForTimeout(200);
        actual = await page.evaluate(() => document.documentElement.scrollWidth);
      }
      if (actual > width) {
        const offenders = await page.evaluate(() => [...document.querySelectorAll('body *')]
          .filter((element) => {
            let p = element.parentElement;
            while (p && p !== document.body) {
              const ox = getComputedStyle(p).overflowX;
              if ((ox === 'auto' || ox === 'scroll') && p.scrollWidth > p.clientWidth) return false;
              p = p.parentElement;
            }
            return element.getBoundingClientRect().right > innerWidth + 1;
          })
          .sort((a, b) => b.getBoundingClientRect().right - a.getBoundingClientRect().right)
          .slice(0, 5)
          .map((element) => ({ tag: element.tagName, className: typeof element.className === 'string' ? element.className.slice(0, 120) : '', right: Math.round(element.getBoundingClientRect().right) })));
        reports.overflow.push({ route, width, actual, offenders });
      }
    }
    await page.setViewportSize({ width: 390, height: 844 });
    const mobileAudit = await page.evaluate(() => {
      const inScrollContainer = (el) => {
        let p = el.parentElement;
        while (p && p !== document.body) {
          const ox = getComputedStyle(p).overflowX;
          if ((ox === 'auto' || ox === 'scroll') && p.scrollWidth > p.clientWidth) return true;
          p = p.parentElement;
        }
        return false;
      };
      const clipped = [...document.querySelectorAll('main input, main select, main textarea, main button')]
        .filter((el) => el.getClientRects().length && !inScrollContainer(el))
        .filter((el) => {
          const box = el.getBoundingClientRect();
          return box.left < -1 || box.right > window.innerWidth + 1;
        })
        .map((el) => el.outerHTML.slice(0, 100));
      const ids = [...document.querySelectorAll('[id]')].map((el) => el.id);
      const dupIds = [...new Set(ids.filter((id, i) => ids.indexOf(id) !== i))];
      const small = [...document.querySelectorAll('main button, main a, main input, main select, main textarea, header button')]
        .filter((el) => el.getClientRects().length)
        .map((el) => {
          const box = el.getBoundingClientRect();
          return { tag: el.tagName, cls: typeof el.className === 'string' ? el.className : '', label: (el.getAttribute('aria-label') || el.textContent || '').trim().slice(0, 40), w: Math.round(box.width), h: Math.round(box.height) };
        })
        .filter((item) => !(item.cls.includes('sr-only') || (item.w <= 1 && item.h <= 1)))
        .filter((item) => item.w < 24 || item.h < 24)
        .map(({ tag, label, w, h }) => ({ tag, label, w, h }));
      return { clipped, dupIds, small };
    });
    for (const item of mobileAudit.clipped) reports.clippedControls.push({ route, item });
    for (const id of mobileAudit.dupIds) reports.duplicateIds.push({ route, id });
    for (const item of mobileAudit.small) reports.smallTargets.push({ route, ...item });
    await page.screenshot({ path: evidence + '/phone-' + name + '.png', animations: 'disabled' });
    const audit = await new AxeBuilder({ page }).withTags(['wcag2a','wcag2aa','wcag21aa','wcag22aa']).analyze();
    for (const finding of audit.violations) {
      reports.accessibility.push({ route, id: finding.id, impact: finding.impact, nodes: finding.nodes.map(n => n.html) });
    }
    if (route === '/admin/dashboard') {
      await page.getByRole('button', { name: 'Open navigation menu' }).click();
      reports.drawer = await page.locator('button[aria-label="Open IT Helpdesk Chat"]').evaluate(el => {
        const b = el.getBoundingClientRect();
        return { chatAboveBackdrop: el.contains(document.elementFromPoint(b.x + b.width / 2, b.y + b.height / 2)) };
      });
      await page.screenshot({ path: evidence + '/phone-drawer.png', animations: 'disabled' });
      await page.keyboard.press('Escape');
    }
    await ready(baseline, process.env.QA_REFERENCE_URL, route, heading);
    for (const [width, height] of [[1024,768],[1280,720],[1440,900],[1920,1080]]) {
      const captures = [];
      for (const tab of [baseline, page]) {
        await tab.setViewportSize({ width, height });
        await tab.evaluate(() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r))));
        // Freeze chart transitions and mask only the non-deterministic GIF pixels.
        captures.push(await tab.screenshot({ animations: 'disabled', mask: [tab.locator('img[src$=".gif"]')] }));
      }
      const key = name + '-' + width;
      if (captures[0].equals(captures[1])) {
        reports.matches.push(key);
      } else {
        reports.differences.push(key);
        await writeFile(evidence + '/baseline-' + key + '.png', captures[0]);
        await writeFile(evidence + '/current-' + key + '.png', captures[1]);
      }
    }
  }
  await baseline.close();
  await writeFile(evidence + '/workspace.json', JSON.stringify(reports, null, 2));
  expect.soft(reports.overflow).toEqual([]);
  expect.soft(reports.clippedControls).toEqual([]);
  expect.soft(reports.duplicateIds).toEqual([]);
  expect.soft(reports.drawer?.chatAboveBackdrop).toBe(false);
  expect.soft(reports.accessibility.filter(v => ['serious','critical'].includes(v.impact)).map(v => [v.route, v.id])).toEqual([]);
  // Pixel differences remain in the evidence folder for review. The tracked
  // reference predates local UI work, and the AA contrast correction changes
  // text pixels intentionally; exact equality is not a valid regression gate.
});
