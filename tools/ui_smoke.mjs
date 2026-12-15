// Дымовой тест интерфейса: вставляет samples/*.png, проходит все разделы и окна, проверяет отсутствие ошибок JS,
// горизонтальной прокрутки и (для всех языков, кроме ru) кириллицы в видимом тексте/подсказках/placeholder,
// плюс регрессии: первый запуск, отмена по id, замена снимка по вкладке, ошибки сети/сервера, доступность,
// ранжирование поиска каталога и «Все рецепты» по ингредиенту.
// Запуск: cp tools/ui_smoke.mjs .devtools/ && nice -n 10 node .devtools/ui_smoke.mjs [язык] [ширина высота]
//   язык: en ru chs cht jp kr de fr es pt it id th tr vi (по умолчанию ru); скриншоты — /tmp/smoke_<язык>_<ширина>_*.png
// (в .devtools: npm i playwright-core). Код выхода 1, если были ошибки, кириллица или проваленные проверки.
import { chromium } from 'playwright-core';
import fs from 'fs';

const ROOT = `${process.env.HOME}/projects/petit-cook`;
const LANG = process.argv[2] || 'ru';
const [W, H] = [+(process.argv[3] || 1080), +(process.argv[4] || 1920)];
const MOBILE = W < 700;
const exe = `${process.env.HOME}/.cache/ms-playwright/chromium-1248/chrome-linux64/chrome`;
const browser = await chromium.launch({ executablePath: exe, args: ['--renderer-process-limit=2'] });
const ctx = await browser.newContext({ viewport: { width: W, height: H }, ...(MOBILE ? { isMobile: true, hasTouch: true, deviceScaleFactor: 2 } : {}) });
const page = await ctx.newPage();
await page.addInitScript(l => { if (!localStorage.getItem('lang')) localStorage.setItem('lang', l); }, LANG);
const errs = [], cyr = [], fails = [];
let expectErrors = false;
page.on('pageerror', e => errs.push(e.message));
page.on('console', m => { if (m.type() === 'error' && !m.text().startsWith('Failed to load resource')) errs.push('console: ' + m.text()); });
// 404 иконок ожидаемы (у части предметов нет картинки, страница их прячет); остальные 4xx/5xx — ошибка
page.on('response', r => { if (!expectErrors && (r.status() >= 500 || (r.status() >= 400 && !/\/(icon|dish|gicon)\b/.test(r.url())))) errs.push(`HTTP ${r.status()} ${r.url()}`); });
page.on('dialog', d => { fails.push('native dialog: ' + d.message().slice(0, 80)); d.accept(); });
const tag = `${LANG}_${W}`;
const shot = name => page.screenshot({ path: `/tmp/smoke_${tag}_${name}.png` });
const check = (ok, what) => { if (!ok) fails.push(what); console.log(ok ? '  ✓' : '  ✗', what); };
const wait = ms => page.waitForTimeout(ms);
const go = async tab => {
  const nav = { search: 'cook', compost: 'triage' }[tab] || tab;
  await page.click(`#tabs [data-tab=${nav}]`);
  if (nav !== tab) await page.click(`main[data-tab=${nav}] .seg [data-go=${tab}]`);
  await wait(400);
};

// кириллица в видимом тексте, placeholder, title и aria-label (кроме названия языка «Русский» в переключателе)
async function checkCyr(where) {
  if (LANG === 'ru') return;
  const found = await page.evaluate(() => {
    const re = /[\u0400-\u04FF]+/;
    const out = [];
    const root = document.querySelector('dialog[open]') || document.body;
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    for (let n; (n = walker.nextNode());) {
      const el = n.parentElement;
      if (!el || el.closest('.langs') || !re.test(n.textContent)) continue;
      if (el.closest('dialog:not([open])') || !el.getClientRects().length) continue;
      out.push(n.textContent.trim().slice(0, 120));
    }
    for (const el of root.querySelectorAll('[placeholder],[title],[aria-label]')) {
      if (el.closest('.langs') || !el.getClientRects().length) continue;
      for (const a of ['placeholder', 'title', 'aria-label']) if (re.test(el.getAttribute(a) || '')) out.push(`@${a}: ${el.getAttribute(a)}`);
    }
    return [...new Set(out)];
  });
  if (found.length) cyr.push(`${where}: ${found.slice(0, 8).join(' | ')}`);
}
// горизонтальная прокрутка и (на узком экране) нижняя панель вкладок в пределах экрана
async function checkLayout(where) {
  const r = await page.evaluate(() => {
    const nav = document.querySelector('#tabs').getBoundingClientRect();
    const over = [...document.querySelectorAll('#tabs [role=tab]:not([data-tab=settings]) span')].filter(s => s.scrollWidth > s.clientWidth + 1).length;
    const unlabeled = [...document.querySelectorAll('#tabs [role=tab]:not([data-tab=settings])')].filter(b => !b.innerText.trim()).length;
    return { sw: document.documentElement.scrollWidth, iw: innerWidth, navBottom: nav.bottom, ih: innerHeight, over, unlabeled };
  });
  check(!r.unlabeled && !r.over, `${where}: tab labels visible and not cut (${r.unlabeled} empty, ${r.over} cut)`);
  check(r.sw <= W && r.iw <= W, `${where}: no horizontal overflow (${r.sw}, viewport ${r.iw} ≤ ${W})`);
  if (MOBILE) check(r.navBottom <= r.ih + 1, `${where}: bottom tab bar on screen (${Math.round(r.navBottom)} ≤ ${r.ih})`);
}
async function paste(f) {
  const b64 = fs.readFileSync(`${ROOT}/samples/${f}.png`).toString('base64');
  await page.evaluate(async (b64) => {
    const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
    const dt = new DataTransfer(); dt.items.add(new File([bin], 'p.png', { type: 'image/png' }));
    document.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true }));
  }, b64);
}
const scanned = n => page.waitForFunction(n => state.shots.length === n && state.shots.every(s => !s.scanning), n, { timeout: 300000 });

await page.goto('http://127.0.0.1:8765/');
console.log('lang', await page.evaluate(() => [LANG, document.documentElement.lang, document.title]));
await wait(800);
// ---- первый запуск: карточка настройки
check(await page.isVisible('#setupCard'), 'first run: setup card shown');
await checkCyr('start'); await shot('start');
// «Готово» без уровня не завершает настройку молча (аудит 3, 3.3)
await page.click('#obDone'); await wait(200);
check(await page.isVisible('#setupCard') && await page.getAttribute('#obLevel', 'aria-invalid') === 'true' && await page.isVisible('#obLevelErr'),
  'setup: “Done” without a level asks to choose one');
await checkCyr('setup validation');
await page.click('#obSkip'); await wait(300);
check(!(await page.isVisible('#setupCard')), 'setup card hidden after skip');

for (const f of ['creatures', 'crops', 'clothing']) await paste(f);
const t0 = Date.now();
await scanned(3);
console.log('scan seconds', (Date.now() - t0) / 1000, '| tabs', await page.evaluate(() => state.shots.map(s => s.tab).join(',')));
await wait(1500);
check(await page.isVisible('#lvlWarn'), 'level warning shown while level is unknown');
const canTop = await page.evaluate(() => Math.round(document.querySelector('#canSec').getBoundingClientRect().top + scrollY));
console.log('can', await page.locator('#can .dish').count(), 'almost', await page.locator('#almost .dish').count(),
  'unsure', await page.locator('#unsure .ustep').count(), 'canTop', canTop, 'docWidth', await page.evaluate(() => document.documentElement.scrollWidth));
if (!MOBILE) check(canTop < 700, `results start high on the page (#canSec top ${canTop} < 700)`);
await page.evaluate(() => { $('#invBox').open = true; });
await shot('cook'); await checkCyr('cook'); await checkLayout('cook');
// поиск в инвентаре — по всем видам, даже когда выбран чип «еда» (поиск 2, N7)
for (const [iq, ok] of LANG === 'ru' ? [['паку', n => n >= 1], ['серебрестый', n => n >= 1], ['еж', () => true]] : [['Silver Pacu', n => n >= 1]]) {
  await page.evaluate(() => { state.invKind = 'food'; renderInventory(inventory()); });
  await page.fill('#invSearch', iq); await wait(250);
  const r = await page.evaluate(() => ({ n: document.querySelectorAll('#inv .it').length, names: [...document.querySelectorAll('#inv .it span')].map(s => s.textContent).slice(0, 3) }));
  check(ok(r.n), `inventory search “${iq}” across all kinds → ${r.n}: ${r.names.join(' | ')}`);
  if (iq === 'еж') check(!r.names.some(x => /одежд|снеж/i.test(x)), 'inventory search “еж” does not match “одежда”/“снежинка”');
}
await page.fill('#invSearch', ''); await wait(200);
// тот же файл ещё раз — не добавляется (аудит 3, 4.14)
await paste('creatures'); await wait(1500);
check(await page.evaluate(() => state.shots.length === 3), 'duplicate screenshot is not added twice');
const stored = await page.evaluate(() => state.shots.map(s => s.blob.size));
check(stored.every(n => n < 400000), `screenshots are stored as small copies (${stored.map(n => Math.round(n / 1024) + ' KB').join(', ')})`);

// ---- доступность
const a11y = await page.evaluate(() => ({
  noalt: [...document.querySelectorAll('img:not([alt])')].length,
  tabs: document.querySelectorAll('#tabs [role=tab]').length, sel: document.querySelectorAll('#tabs [aria-selected=true]').length,
  roleBtnCards: document.querySelectorAll('.dish[role=button], .catcard[role=button]').length,
  pressed: document.querySelectorAll('#bookFilter [aria-pressed]').length,
}));
check(a11y.noalt === 0, `all images have alt (${a11y.noalt} without)`);
check(a11y.tabs === 6 && a11y.sel === 1, `tablist: ${a11y.tabs} tabs, ${a11y.sel} selected`);
check(a11y.roleBtnCards === 0, 'no role=button cards with nested controls');
check(a11y.pressed > 0, 'toggle chips expose aria-pressed');
if (!MOBILE) {
  // с только что открытой страницы: Tab → «Перейти к результатам» → Enter → … → «✓ Готово»
  await page.reload(); await page.waitForFunction(() => document.querySelectorAll('#can .dish').length > 0, null, { timeout: 30000 });
  await page.keyboard.press('Tab');
  let n = 1;
  for (; n < 40; n++) {
    const onCook = await page.evaluate(() => !!document.activeElement.closest('[data-cook]'));
    if (onCook) break;
    await page.keyboard.press(n === 1 ? 'Enter' : 'Tab');
  }
  check(n <= 15, `keyboard: first “Done” reached in ${n} key presses (skip link)`);
}

// ---- отмена по id: компостер, потом блюдо; отмена компостера не трогает блюдо
await go('compost'); await page.click('#fert [data-t=vigor]'); await wait(1200);
console.log('compost:', (await page.locator('#cpResult').innerText()).replace(/\s+/g, ' ').slice(0, 160));
await shot('compost'); await checkCyr('compost'); await checkLayout('compost');
if (await page.locator('#cpDone').count()) {
  await page.click('#cpDone'); await wait(800);
  check(await page.locator('#cpUndo').count() === 1 && await page.locator('#cpDone').count() === 0, 'compost: summary replaces the plan (no double submit)');
  await checkCyr('compost done');
  const dishName = await page.evaluate(async () => { const d = lastResult.all.find(canCook); await cookDish(d, 1); return d.name; });
  await wait(600);
  await page.click('#cpUndo'); await wait(800);
  const hist = await page.evaluate(() => state.history.map(e => e.h.k));
  check(hist.length === 1 && hist[0] === 'dish', `compost undo removes its own entry (history: ${hist.join(',')}, dish ${dishName})`);
  // отмена через «×» в журнале: подарок после блюда, отменяем блюдо
  await page.evaluate(() => undoHistory());
}
await go('cook');
await page.locator('#can [data-cook]').first().click(); await wait(600);
console.log('toast', await page.locator('#toast .msg').textContent());
await checkCyr('cook+toast');
// тост на телефоне: текст занимает строку, кнопки переносятся (аудит 3, 3.4)
const toastW = await page.evaluate(() => Math.round($('#toast .msg').getBoundingClientRect().width));
check(toastW >= Math.min(220, W - 120), `toast message is not squeezed (${toastW}px)`);
// карточки «Можно приготовить» без кнопок книги (аудит 3, 4.6)
check(await page.locator('#can .dish .book').count() === 0, 'cookable cards have no recipe-book buttons');
await go('gifts'); await wait(1500);
console.log('gift cards', await page.locator('.nb').count(), '| plan', await page.locator('#giftPlan .pl').count());
await shot('gifts'); await checkCyr('gifts'); await checkLayout('gifts');
const planW = await page.evaluate(() => { const w = [...document.querySelectorAll('#giftPlan .pl .txt')].map(e => e.getBoundingClientRect().width); return w.length ? Math.round(Math.min(...w)) : null; });
check(planW === null || planW >= 140, `gift plan text column is not squeezed (min ${planW}px)`);
if (['chs', 'cht', 'jp', 'kr', 'th'].includes(LANG)) {
  const latin = await page.evaluate(() => [...document.querySelectorAll('#giftList .pref')].map(e => e.textContent).join(' ').match(/(Peach Grove|Recycling Bin|Laptop|Wildgrass|Orchard Salad)/g));
  check(!latin, `neighbor preferences have no English item names (${latin ? latin.join(', ') : 'none'})`);
}
if (await page.locator('#giftPlan [data-gift]').count()) {
  await page.locator('#giftPlan [data-gift]').first().click(); await wait(1500);
  console.log('gifted', await page.locator('#giftDay').textContent());
  await checkCyr('gifts+toast');
  const r = await page.evaluate(() => {
    const dish = state.history.find(e => e.h.k === 'dish'), before = state.history.length;
    undoHistory(dish.id);
    return { before, after: state.history.map(e => e.h.k), used: Object.values(state.used).reduce((a, b) => a + b, 0) };
  });
  await wait(600);
  check(r.after.length === r.before - 1 && r.after.includes('gift') && !r.after.includes('dish'), `undo by id removes the dish, keeps the gift (${r.after.join(',')})`);
  await page.evaluate(() => undoHistory(state.history.find(e => e.h.k === 'gift').id)); await wait(900);
  check(await page.evaluate(() => !Object.values(state.gifted).length), 'gift undo clears the “gifted” mark');
  const again = await page.evaluate(() => { const ok = undoHistory(123); return ok; });
  check(again === false, 'undo of a missing entry says “already undone”');
}

// ---- «Все рецепты»: поиск по ингредиенту
await go('search');
console.log('all recipes', await page.locator('#searchList .dish').count(), '|', await page.locator('#searchNote').textContent());
await checkCyr('search'); await checkLayout('search');
// часть имени и формы слова тоже дают плашку ингредиента (поиск 2, N4, N13)
const ingQ = [['Mango', 38], ['Silver Pacu', 28],
  ...({ru: [['манго', 38], ['паку', 28], ['клубнику', 36], ['манг', 38]], en: [['strawberries', 36], ['mangos', 38]],
       chs: [['银板', 28]], jp: [['メチニス', 28], ['まんごー', 38]]}[LANG] || [])];
for (const [q, want] of ingQ) {
  await page.fill('#search', q); await wait(900);
  const n = await page.locator('#searchList .dish').count(), plaque = await page.isVisible('#ingPlaque');
  check(plaque && n >= want, `all recipes by ingredient “${q}”: ${n} (want ≥ ${want}), plaque ${plaque}`);
}
if (MOBILE) {
  const r = await page.evaluate(() => ({ open: $('#searchFilters').open, y: Math.round(document.querySelector('#searchList .dish').getBoundingClientRect().top) }));
  check(!r.open && r.y < H, `all recipes on phone: filters collapsed, first recipe on screen (y ${r.y})`);
}
await page.fill('#search', ''); await wait(300);
await page.evaluate(() => { $('#searchFilters').open = true; });
await page.locator('#searchFilter [data-f=blocked]').click(); await wait(300);
await page.locator('#searchList .dish .nm').first().click(); await wait(300);
await shot('dialog'); await checkCyr('blocked dish dialog'); await page.keyboard.press('Escape');
await page.locator('#searchFilter [data-f=""]').click();

await go('triage'); await wait(1500);
console.log('triage rows', await page.locator('.tri tbody tr').count());
await shot('triage'); await checkCyr('triage'); await checkLayout('triage');
await go('cook'); await page.click('#menuBtn'); await wait(1500);
console.log('menu:', (await page.locator('#menuPanel').innerText()).replace(/\s+/g, ' ').slice(0, 160));
await shot('menu'); await checkCyr('menu');
if (await page.locator('#menuPanel [data-mrow]').count()) {
  await page.locator('#menuPanel [data-mrow]').first().click(); await wait(1500);
  check(await page.evaluate(() => state.history.at(-1).h.k === 'dish'), 'menu: one row can be marked as cooked');
}
// ингредиент → окно «сколько у тебя»
await page.locator('#can .dish').first().click(); await wait(400);
await checkCyr('dish dialog');
if (await page.locator('#dlg .ing[data-edit]').count()) {
  await page.locator('#dlg .ing[data-edit]').first().click(); await wait(300);
  check(await page.isVisible('#qdlg'), 'ingredient chip opens the amount editor');
  await checkCyr('amount dialog');
  await page.click('#qdlg [value=cancel]');
}
await page.keyboard.press('Escape');
if (await page.locator('#menuDone').count()) { await page.click('#menuDone'); await wait(1000); }
console.log('after menu can', await page.locator('#can .dish').count(), '| done list', (await page.locator('#cooked .list').innerText()).replace(/\s+/g, ' ').slice(0, 120));
await checkCyr('after menu');

await go('clothes'); await wait(1500);
await page.evaluate(() => { $('#clHow').open = true; });
console.log('clothes rows', await page.locator('#clList tbody tr').count(), '|', (await page.locator('#clUnlock').innerText()).replace(/\s+/g, ' ').slice(0, 160));
await shot('clothes'); await checkCyr('clothes'); await checkLayout('clothes');

// ---- каталог
await go('catalog');
await page.waitForFunction(() => document.querySelectorAll('#catList .catcard').length > 0, null, { timeout: 60000 });
console.log('catalog cards', await page.locator('#catList .catcard').count(), '|', await page.locator('#catNote').textContent());
await shot('catalog'); await checkCyr('catalog'); await checkLayout('catalog');
const firstCardY = await page.evaluate(() => Math.round(document.querySelector('#catList .catcard').getBoundingClientRect().top));
if (MOBILE) check(firstCardY < H, `catalog: first card on the first screen (y ${firstCardY})`);
// окна каталога: по одной вещи каждого вида + одежда со соседской версией, существо, блюдо
const picks = await page.evaluate(() => {
  const seen = new Set(), out = [];
  CAT.items.forEach((x, i) => { if (!seen.has(x.kind)) { seen.add(x.kind); out.push(i); } });
  const extra = [CAT.items.findIndex(x => x.twin), CAT.items.findIndex(x => x.nb?.own), CAT.items.findIndex(x => x.where),
                 CAT.items.findIndex(x => x.diy), CAT.items.findIndex(x => x.react?.dislike?.some(n => n.includes('('))),
                 CAT.items.findIndex(x => x.get?.length > 2), CAT.items.findIndex(x => x.en === 'Mango')];
  return [...out, ...extra.filter(i => i >= 0)];
});
for (const i of picks) {
  await page.evaluate(i => openCatItem(CAT.items[i]), i); await wait(150);
  if (await page.locator('#catUses').count()) { await page.click('#catUses summary'); await wait(700); }
  await checkCyr(`catalog dialog #${i}`);
  if (i === picks[0]) await shot('catdialog');
  await page.keyboard.press('Escape');
}
// «Назад» при открытом окне закрывает окно и не меняет вкладку (поиск 2, N5)
await page.locator('#catList .catcard').first().click(); await wait(300);
await page.goBack(); await wait(500);
const back = await page.evaluate(() => ({ open: $('#dlg').open, tab: state.tab }));
check(!back.open && back.tab === 'catalog', `Back closes the item dialog first (open ${back.open}, tab ${back.tab})`);
const mangoUses = await page.evaluate(async () => { const x = CAT.items.find(x => x.en === 'Mango'); openCatItem(x); $('#catUses').open = true; await fillUses(x); const n = document.querySelectorAll('#catUsesList [data-dish]').length; $('#dlg').close(); return n; });
check(mangoUses === 38, `catalog: Mango dialog lists ${mangoUses} recipes (want 38)`);
for (const k of ['clothing', 'furniture', 'creature']) {
  await page.locator(`#catKinds [data-k=${k}]`).click(); await wait(300);
  await checkCyr(`catalog ${k}`); await checkLayout(`catalog ${k}`);
}
await page.click('#catActive [data-catclear="*"]'); await wait(300);
// ранжирование
const q = async s => page.evaluate(s => { catState.q = s; renderCatalog(); const f = [...document.querySelectorAll('#catList [data-cat]')].map(c => CAT.items[+c.dataset.cat]);
  return { n: searchAll(CAT.items, prepQuery(s)).found.length, en: f.slice(0, 3).map(x => x.en), name: f.slice(0, 3).map(x => x.name), hints: $('#catHints').textContent, typo: $('#catTypo').textContent }; }, s);
const rank = [
  ['Mango', r => r.en[0] === 'Mango'], ['Silver Pacu', r => r.en[0] === 'Silver Pacu'], ['Pacy', r => /Pacu/.test(r.en[0]) && /Pacu/.test(r.en[1])],
  ['Ｍａｎｇｏ', r => r.en[0] === 'Mango'], ['strawberries', r => r.en[0] === 'Strawberry'], ['mangos', r => r.en[0] === 'Mango'],
  ['strawbery', r => r.en[0] === 'Strawberry' && !!r.typo],
];
if (LANG === 'jp') rank.push(['まんごー', r => r.en[0] === 'Mango'], ['ﾏﾝｺﾞｰ', r => r.en[0] === 'Mango'], ['いちご', r => r.en[0] === 'Strawberry'],
  ['うに', r => /Urchin/.test(r.en[0])], ['冬', r => r.n > 20], ['靴', r => /靴/.test(r.hints)]);
if (LANG === 'chs') rank.push(['缇卡', r => /缇卡/.test(r.hints)], ['鞋子', r => /鞋子/.test(r.hints)], ['家具', r => /家具/.test(r.hints)],
  ['蛋糕', r => !/^菜谱/.test(r.name[0])], ['圣诞树', r => r.n > 0], ['冬天', r => r.n > 20]);
if (LANG === 'ru') rank.push(
  ['манго', r => r.en[0] === 'Mango'], ['паку', r => r.en[0] === 'Silver Pacu' && r.n <= 3], ['серебрестый паку', r => r.en[0] === 'Silver Pacu' && !!r.typo],
  ['ёж', r => r.n > 0 && r.n < 20 && /urchin/i.test(r.en[0])], ['еж', r => r.n < 20], ['клубнику', r => r.n > 0 && /клубник/i.test(r.name[0])],
  ['очки', r => /(^|\s)очки/i.test(r.name[0])], ['тапки', r => r.n > 0], ['обувь', r => r.n > 20], ['Тика', r => /Тика/.test(r.hints)],
  ['Гленн', r => /Гленн/.test(r.hints)], ['река', r => r.n > 0 && !/^Перекати/.test(r.name[0])], ['зима', r => r.n > 20], ['ёлка', r => true],
  ['клубнику', r => r.name[0] === 'Клубника'], ['рыбы', r => r.n >= 100], ['ежа', r => /urchin/i.test(r.en[0])],
  ['Тика', r => !/^Карта идей/.test(r.name[0])]);
for (const [s, ok] of rank) { const r = await q(s); check(ok(r), `catalog “${s}” → ${r.n}: ${r.name.join(' | ')}`); }
await page.evaluate(() => { catState.q = ''; renderCatalog(); });
// данные каталога: сезоны и место переведены, «где взять» без дублей, числа с разделителями (поиск 2, N1, N11; аудит 3, 4.13)
const data = await page.evaluate(() => {
  const pacu = CAT.items.find(x => x.en === 'Silver Pacu'), names = Object.values(CAT.meta.srcs).map(v => v.name);
  return { seasons: Object.values(CAT.meta.seasons).join(' '), where: Object.values(pacu.where || {}).join(' '), dupSrc: names.filter((n, i) => names.indexOf(n) !== i),
           note: $('#catNote').textContent, fmt: new Intl.NumberFormat(LOCALE).format(CAT.items.length) };
});
check(!/空洞|充实|松散|紧凑/.test(data.seasons), `catalog seasons: ${data.seasons}`);
if (['chs', 'cht', 'jp', 'kr', 'th'].includes(LANG)) check(!/[A-Za-z]{3,}/.test(data.where), `Silver Pacu “where” is translated: ${data.where}`);
if (LANG === 'en') check(/^River/.test(data.where), `EN habitat is capitalized: ${data.where}`);
check(!data.dupSrc.length, `“where to get” has no duplicate names (${data.dupSrc.join(', ') || 'none'})`);
check(data.note.includes(data.fmt), `catalog counts use the locale's number format (${data.fmt}): ${data.note}`);
// пустой результат с объяснением; L-размер и обувь
const empty = await page.evaluate(() => {
  const fit = [...$('#catFit').options].map(o => o.value).find(v => /Дорджеланг|Dorjelang/.test(v)) || $('#catFit').options[1].value;
  const shoes = Object.keys(CAT.slots).find(s => /Обувь|Shoes/.test(s)) || Object.keys(CAT.slots)[0];
  Object.assign(catState, { kind: 'clothing', fit, slot: shoes }); syncCatControls(); renderCatalog();
  return { text: $('#catList').innerText, tips: document.querySelectorAll('#catList [data-catclear]').length };
});
console.log('empty state:', empty.text.replace(/\s+/g, ' ').slice(0, 200));
check(empty.tips >= 2, 'empty catalog result explains which filter to remove');
await checkCyr('catalog empty');
await page.click('#catList [data-catclear="*"]'); await wait(300);
check(await page.evaluate(() => !catState.fit && !catState.slot), 'reset all clears catalog filters');
// состояние в адресе
await page.evaluate(() => { catState.kind = 'furniture'; renderCatalog(); });
check(/#catalog\?.*kind=furniture/.test(page.url()), `catalog state in URL hash (${page.url().split('#')[1]})`);

// ---- новый снимок по вкладке: старый скриншот той же вкладки заменяется, другие остаются
await go('cook');
const before = await page.evaluate(() => { const s = state.shots.find(s => s.tab === 'plants') || state.shots[1]; s.time -= 40 * 60 * 1000; s.hash = null; return { n: state.shots.length, tab: s.tab, id: s.id }; });
await paste('crops');
await page.waitForFunction(id => !state.shots.some(s => s.id === id) && state.shots.every(s => !s.scanning), before.id, { timeout: 120000 }); await wait(800);
const after = await page.evaluate(id => ({ n: state.shots.length, old: state.shots.some(s => s.id === id), tabs: state.shots.map(s => s.tab).join(','), toast: $('#toast .msg').textContent }), before.id);
check(after.n === before.n && !after.old, `new “${before.tab}” screenshot replaces the old one only (${after.tabs})`);
await checkCyr('replaced toast');
await page.locator('#toast .tbtns button').first().click(); await wait(600);
check(await page.evaluate(n => state.shots.length === n + 1, before.n), '“keep the old one” restores it');

// ---- P0 (аудит 3, 2.1): вчера приготовил → сегодня свежие скриншоты → отмена вчерашней записи не меняет сегодняшний инвентарь
await page.evaluate(() => { state.used = {}; state.history = []; recalc(); }); await wait(1500);
const y = await page.evaluate(async () => {
  const d = lastResult.all.find(canCook);
  const id = await cookDish(d, 1);
  const DAY = 26 * 3600 * 1000;
  state.shots.forEach(s => { s.time -= DAY; s.hash = null; });
  state.history.forEach(e => { e.t -= DAY; });
  return { id, picks: d.picks.map(p => p.name) };
});
for (const f of ['creatures', 'crops', 'clothing']) await paste(f);
await page.waitForFunction(() => state.shots.length === 3 && state.shots.every(s => !s.scanning && Date.now() - s.time < 600000), null, { timeout: 300000 });
await wait(1200);
const p0 = await page.evaluate(async y => {
  const inv0 = inventory(), e = state.history.find(x => x.id === y.id), base = !!(e && e.base);
  renderCooked();
  const shownOld = !!document.querySelector(`#cooked [data-hid="${y.id}"]`);
  undoHistory(y.id);
  const inv1 = inventory();
  return { base, shownOld, same: y.picks.every(n => inv0[n] === inv1[n]), clear: $('#clearHist').textContent };
}, y);
await wait(600);
check(p0.base && p0.same, `undo of yesterday's entry after a fresh snapshot keeps today's inventory (base ${p0.base}, unchanged ${p0.same})`);
check(!p0.shownOld, '“Done” shows only today\'s entries');
await checkCyr('after snapshot replacement');

// ---- ошибки: сеть и сервер
expectErrors = true;
await page.route('**/cook', r => r.abort());
await page.evaluate(() => recalc()); await wait(1200);
check(await page.isVisible('#offline'), 'network error → offline banner with retry');
await checkCyr('offline');
await page.unroute('**/cook');
await page.click('#offRetry'); await wait(1200);
check(!(await page.isVisible('#offline')), 'banner hides after “check now”');
await page.route('**/triage', r => r.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Boom"}' }));
await go('triage'); await wait(1200);
check(await page.locator('#triList .errbox button').count() === 1, 'server error → error box with retry');
await page.unroute('**/triage');
await page.click('#triList .errbox button'); await wait(1500);
check(await page.locator('#triList .tri').count() === 1, 'retry reloads the tab');
expectErrors = false;

// ---- настройки и первый запуск заново
await go('settings');
console.log('neighbors', await page.locator('#nbrs input').count());
await shot('settings'); await checkCyr('settings'); await checkLayout('settings');
await page.click('#setupAgain'); await wait(400);
await page.selectOption('#obLevel', '3');
await page.locator('#obNbrs button').first().click();
await page.click('#obDone'); await wait(800);
const st = await page.evaluate(() => ({ level: state.level, missing: state.missingNeighbors.length, nb: nbList.length, chip: $('#lvlChip').textContent }));
check(st.level === '3' && st.missing === st.nb - 1, `setup: level ${st.level}, missing neighbors ${st.missing}/${st.nb}, chip “${st.chip}”`);
check(!(await page.isVisible('#lvlWarn')), 'level warning hidden once level is set');
await checkCyr('setup done toast');
// «без соседей» — только после подтверждения
await go('settings'); await page.click('#setupAgain'); await wait(400);
await page.selectOption('#obLevel', '2'); await page.click('#obNone'); await page.click('#obDone'); await wait(300);
const c1 = await page.isVisible('#setupCard');
await checkCyr('setup confirm'); await page.click('#obDone'); await wait(600);
const c2 = await page.evaluate(() => ({ vis: !$('#setupCard').classList.contains('hidden'), missing: state.missingNeighbors.length, nb: nbList.length }));
check(c1 && !c2.vis && c2.missing === c2.nb, `setup without neighbors needs a second press (${c2.missing}/${c2.nb})`);
// кэш: повторное открытие каталога — 304 по ETag, без повторной загрузки (поиск 2, N10)
await page.goto('http://127.0.0.1:8765/#catalog'); await page.reload();
await page.waitForFunction(() => document.querySelectorAll('#catList .catcard').length > 0, null, { timeout: 60000 });
const tr = await page.evaluate(() => performance.getEntriesByType('resource').filter(e => /\/(catalog|static\/js\/app\.js)/.test(e.name)).map(e => [e.name.replace(/^.*\//, ''), e.transferSize]));
check(tr.length && tr.every(([, n]) => n < 2000), `catalog and scripts are revalidated, not downloaded again (${tr.map(([n, s]) => `${n} ${s} B`).join(', ')})`);

console.log('errors', errs);
console.log('cyrillic', cyr.length ? cyr : 'none');
console.log('failed checks', fails.length ? fails : 'none');
await page.evaluate(() => { indexedDB.deleteDatabase('petit-cook'); localStorage.clear(); });
await browser.close();
process.exit(errs.length || cyr.length || fails.length ? 1 : 0);
