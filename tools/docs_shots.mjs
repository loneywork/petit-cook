// Скриншоты для README (docs/*.png): только блоки с результатами, без миниатюр исходных скриншотов.
// Запуск: cp tools/docs_shots.mjs .devtools/ && node .devtools/docs_shots.mjs <папка со скриншотами инвентаря> [язык=en] → docs/<язык>/
import { chromium } from 'playwright-core';
import fs from 'fs';

const ROOT = `${process.env.HOME}/projects/petit-cook`;
const SRC = process.argv[2] || `${ROOT}/samples`;
const LANG = process.argv[3] || 'en';
const OUT = `${ROOT}/docs/${LANG}`;
fs.mkdirSync(OUT, { recursive: true });
const browser = await chromium.launch({ executablePath: `${process.env.HOME}/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome` });
const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1.5 });
page.on('dialog', d => d.accept());
await page.addInitScript(l => { localStorage.setItem('lang', l); localStorage.setItem('setupDone', '1'); localStorage.setItem('level', '8'); localStorage.setItem('farmLevel', '10'); }, LANG);
await page.goto('http://127.0.0.1:8765/');
for (const f of fs.readdirSync(SRC).filter(f => f.endsWith('.png'))) {
  const b64 = fs.readFileSync(`${SRC}/${f}`).toString('base64');
  await page.evaluate(async (b64) => {
    const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
    const dt = new DataTransfer(); dt.items.add(new File([bin], 'p.png', { type: 'image/png' }));
    document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true }));
  }, b64);
}
await page.waitForFunction(() => state.shots.length > 0 && state.shots.every(s => !s.scanning), null, { timeout: 120000 });
await page.waitForTimeout(1500);
await page.addStyleTag({ content: '#toast{display:none!important}' });
const shot = async (sel, name) => {
  const el = page.locator(sel).first();
  await el.scrollIntoViewIfNeeded();
  await el.screenshot({ path: `${OUT}/${name}.png` });
};
await page.evaluate(() => { document.querySelectorAll('#can .dish').forEach((d, i) => { if (i > 5) d.style.display = 'none'; }); });
await shot('section:has(#can)', 'cook');
await shot('#unsureBox', 'check');
await page.locator('#can .dish .nm').first().click(); await page.waitForTimeout(500);
await page.locator('#dlg').screenshot({ path: `${OUT}/dialog.png` }); await page.keyboard.press('Escape');
await page.click('#tabs [data-tab=gifts]'); await page.waitForTimeout(1500);
await shot('section:has(#giftPlan)', 'gifts');
await page.click('#tabs [data-tab=triage]'); await page.waitForTimeout(1500);
await page.evaluate(() => { document.querySelectorAll('.tri tbody tr').forEach((r, i) => { if (i > 9) r.style.display = 'none'; }); });
await shot('section:has(#triList)', 'triage');
await page.click('#main-triage .seg [data-go=compost]'); await page.click('#fert [data-t=vigor]'); await page.waitForTimeout(1200);
await shot('section:has(#cpResult)', 'compost');
await page.click('#tabs [data-tab=clothes]'); await page.waitForTimeout(1500);
await page.evaluate(() => scrollTo(0, 0)); await page.waitForTimeout(300);
await page.screenshot({ path: `${OUT}/clothes.png` });
await page.click('#tabs [data-tab=catalog]'); await page.waitForSelector('#catList .catcard', { timeout: 60000 }); await page.waitForTimeout(1500);
await page.evaluate(() => scrollTo(0, 0)); await page.waitForTimeout(300);
await page.screenshot({ path: `${OUT}/catalog.png` });
await page.evaluate(() => { indexedDB.deleteDatabase('petit-cook'); localStorage.clear(); });
await browser.close();
console.log('ok', fs.readdirSync(OUT));
