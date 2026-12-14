// Дымовой тест интерфейса: вставляет samples/*.png, проходит все вкладки, проверяет отсутствие ошибок.
// Запуск: cp tools/ui_smoke.mjs .devtools/ && nice -n 10 node .devtools/ui_smoke.mjs [ширина высота]  (в .devtools: npm i playwright-core)
import { chromium } from 'playwright-core';
import fs from 'fs';

const ROOT = `${process.env.HOME}/projects/petit-cook`;
const [W, H] = [+(process.argv[2] || 1080), +(process.argv[3] || 1920)];
const exe = `${process.env.HOME}/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome`;
const browser = await chromium.launch({ executablePath: exe });
const page = await browser.newPage({ viewport: { width: W, height: H } });
const errs = [];
page.on('pageerror', e => errs.push(e.message));
page.on('response', r => { if (r.status() >= 500) errs.push(`HTTP ${r.status()} ${r.url()}`); });
page.on('dialog', d => d.accept());
await page.goto('http://127.0.0.1:8765/');
for (const f of ['creatures', 'crops', 'clothing']) {
  const b64 = fs.readFileSync(`${ROOT}/samples/${f}.png`).toString('base64');
  await page.evaluate(async (b64) => {
    const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
    const dt = new DataTransfer(); dt.items.add(new File([bin], 'p.png', { type: 'image/png' }));
    document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true }));
  }, b64);
}
const t0 = Date.now();
await page.waitForFunction(() => state.shots.length === 3 && state.shots.every(s => !s.status.startsWith('распозна')), null, { timeout: 300000 });
console.log('scan seconds', (Date.now() - t0) / 1000);
await page.waitForTimeout(1500);
console.log('can', await page.locator('#can .dish').count(), 'almost', await page.locator('#almost .dish').count(),
  'unsure', await page.locator('#unsure .uc').count(), 'docWidth', await page.evaluate(() => document.documentElement.scrollWidth));
await page.screenshot({ path: '/tmp/smoke_cook.png' });
await page.locator('#can [data-cook]').first().click(); await page.waitForTimeout(500);
console.log('toast', await page.locator('#toast span').textContent());
await page.locator('#can .dish').first().click(); await page.waitForTimeout(400);
await page.screenshot({ path: '/tmp/smoke_dialog.png' }); await page.keyboard.press('Escape');
await page.click('#tabs [data-tab=search]'); await page.fill('#search', 'торт'); await page.waitForTimeout(400);
console.log('search торт', await page.locator('#searchList .dish').count());
await page.fill('#search', '');
await page.click('#tabs [data-tab=compost]'); await page.click('#fert [data-t=vigor]'); await page.waitForTimeout(1000);
console.log('compost:', (await page.locator('#cpResult').innerText()).replace(/\s+/g, ' ').slice(0, 300));
await page.screenshot({ path: '/tmp/smoke_compost.png' });
await page.click('#tabs [data-tab=gifts]'); await page.waitForTimeout(1500);
console.log('gift cards', await page.locator('.nb').count());
await page.screenshot({ path: '/tmp/smoke_gifts.png' });
console.log('gift plan', await page.locator('#giftPlan .pl').count(), (await page.locator('#giftPlan').innerText()).replace(/\s+/g, ' ').slice(0, 200));
await page.locator('#giftPlan [data-gift]').first().click(); await page.waitForTimeout(1500);
console.log('gifted', await page.locator('#giftDay').textContent());
await page.click('#tabs [data-tab=triage]'); await page.waitForTimeout(1500);
console.log('triage rows', await page.locator('.tri tbody tr').count());
await page.screenshot({ path: '/tmp/smoke_triage.png' });
await page.click('#tabs [data-tab=cook]'); await page.click('#menuBtn'); await page.waitForTimeout(1500);
console.log('menu:', (await page.locator('#menuPanel').innerText()).replace(/\s+/g, ' ').slice(0, 200));
await page.screenshot({ path: '/tmp/smoke_menu.png' });
await page.click('#menuDone'); await page.waitForTimeout(1000);
console.log('after menu can', await page.locator('#can .dish').count());
await page.click('#tabs [data-tab=clothes]'); await page.waitForTimeout(1500);
console.log('clothes rows', await page.locator('#clList tbody tr').count(), '|', (await page.locator('#clUnlock').innerText()).replace(/\s+/g, ' ').slice(0, 220));
await page.screenshot({ path: '/tmp/smoke_clothes.png' });
await page.click('#tabs [data-tab=nbrs]'); await page.waitForTimeout(300);
console.log('neighbors', await page.locator('#nbrs input').count());
console.log('errors', errs);
await page.evaluate(() => { indexedDB.deleteDatabase('petit-cook'); localStorage.clear(); });
await browser.close();
