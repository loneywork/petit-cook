// petit-helper: основная логика — перевод, связь с сервером, состояние, вкладки и настройки, скриншоты, готовка, «Все рецепты».
"use strict";
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
const iconUrl = n => "/icon?name=" + encodeURIComponent(n);
const NONFOOD = "Не для готовки";  // внутренний ключ ответа «не для готовки» из старых версий: такие ячейки не учитываются
const SNAPSHOT_GAP = 30 * 60 * 1000, STALE_MS = 6 * 3600 * 1000;
const LANG_NAMES = {en: "English", ru: "Русский", chs: "简体中文", cht: "繁體中文", jp: "日本語", kr: "한국어", de: "Deutsch",
  fr: "Français", es: "Español", pt: "Português", it: "Italiano", id: "Bahasa Indonesia", th: "ไทย", tr: "Türkçe", vi: "Tiếng Việt"};
const COARSE = matchMedia("(pointer: coarse)").matches;

// ---- перевод: static/i18n/<lang>.json (I18N.ui), формы множественного числа — Intl.PluralRules
// числа от 1000 — с разделителем разрядов языка (Intl.NumberFormat)
const PLURAL = new Intl.PluralRules(LOCALE), NUMF = new Intl.NumberFormat(LOCALE, {maximumFractionDigits: 1});
const num = n => typeof n === "number" && Math.abs(n) >= 1000 ? NUMF.format(n) : n;
function t(key, p = {}) {
  let v = I18N.ui[key] ?? key;
  if (typeof v === "object") v = v[PLURAL.select(+p.n || 0)] ?? v.other ?? Object.values(v)[0];
  return v.replace(/\{(\w+)\}/g, (m, x) => x in p ? num(p[x]) : m);
}
const COLL = new Intl.Collator(LOCALE, {sensitivity: "base", numeric: true, ignorePunctuation: true});
const cmp = (a, b) => COLL.compare(String(a), String(b));
const list = a => a.join(t("list_sep"));
function applyI18n(root = document) {
  root.querySelectorAll("[data-i18n]").forEach(e => { e.textContent = t(e.dataset.i18n); });
  root.querySelectorAll("[data-i18n-html]").forEach(e => { e.innerHTML = t(e.dataset.i18nHtml); });
  root.querySelectorAll("[data-i18n-ph]").forEach(e => e.setAttribute("placeholder", t(e.dataset.i18nPh)));
  root.querySelectorAll("[data-i18n-title]").forEach(e => e.setAttribute("title", t(e.dataset.i18nTitle)));
  root.querySelectorAll("[data-i18n-aria]").forEach(e => e.setAttribute("aria-label", t(e.dataset.i18nAria)));
}
// кнопки-переключатели: .on и aria-pressed
function setOn(box, pred) {
  box.querySelectorAll("button").forEach(b => { const on = !!pred(b); b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
}

// ---- связь с сервером: сеть → баннер «не отвечает», ответ с ошибкой → исключение с текстом
let offline = false, pingTimer = 0;
function setOffline(v) {
  if (v === offline) return;
  offline = v;
  $("#offline").classList.toggle("hidden", !v);
  clearInterval(pingTimer); pingTimer = setInterval(ping, v ? 5000 : 60000);
  if (!v) recalc();
}
async function request(path, opts) {
  let r;
  try { r = await fetch(path, opts); } catch (e) {
    setOffline(true);
    throw Object.assign(new Error(t("err_net")), {net: true});
  }
  setOffline(false);
  let data = null;
  try { data = await r.json(); } catch { /* не JSON */ }
  if (!r.ok || data === null) throw Object.assign(new Error((data && data.error) || `HTTP ${r.status}`), {server: true});
  return data;
}
const api = (path, body) => request(path, {method: "POST", body: JSON.stringify({...body, lang: LANG})});
const errText = e => e && e.net ? t("err_net") : t("err_server", {x: (e && e.message) || ""});
function failBox(el, e, retry) {
  el.innerHTML = `<div class="errbox" role="alert">${esc(errText(e))} <button>${esc(t("retry"))}</button></div>`;
  el.querySelector(".errbox button").onclick = retry;
}
async function ping() {
  try { await fetch("/ping", {cache: "no-store"}); setOffline(false); } catch { setOffline(true); }
}

// ---- состояние
const KITCHEN_LEGACY = {"кастрюля": "Cooking Pot", "духовая печь": "Oven", "блендер": "Blender"};  // старые значения localStorage
const ls = (k, d) => { try { const v = localStorage.getItem(k); return v === null ? d : JSON.parse(v); } catch { return d; } };
const cpSaved = ls("compost", {});
const state = {
  shots: [],        // {id, url, blob, time, tab, cat, scanning, st, cells}
  extras: {},       // ручные добавки: name -> count
  overrides: {},    // поправки количества: name -> count
  used: {},         // потрачено: name -> count
  history: [],      // [{id, h: {k: dish|menu|compost|gift, …}, picks, t}]
  level: localStorage.getItem("level") || "",
  farmLevel: +(localStorage.getItem("farmLevel") || cpSaved["#cpFarm"] || 6),
  kitchen: KITCHEN_LEGACY[localStorage.getItem("kitchen")] ?? (localStorage.getItem("kitchen") || ""),
  missingNeighbors: ls("missingNeighbors", []),
  gifted: ls("gifted", {}),   // сосед -> игровой день, когда подарено
  triFilter: "",
  learned: new Set(ls("learned", [])),
  notInBook: new Set(ls("notInBook", [])),
  bookFilter: localStorage.getItem("bookFilter") ?? (localStorage.getItem("onlyLearned") === "1" ? "mine" : ""),
  sortBy: localStorage.getItem("sortBy") || "strength",
  tab: "cook", search: "", searchFilter: "", searchBook: "", searchSort: localStorage.getItem("searchSort") || "name",
  compostTarget: cpSaved.target || "yield", invKind: "food", almostAll: false, ingOff: "", ingPin: null,
};
// первый запуск: пока не настроено, показываем карточку настройки (у старых пользователей уровень/соседи уже сохранены)
state.setupDone = localStorage.getItem("setupDone") === "1" || localStorage.getItem("level") !== null || localStorage.getItem("missingNeighbors") !== null;
let nextId = 1, nameByLabel = new Map(), lastResult = null, allNames = [], nameInfo = new Map(), nbNames = {}, nbList = [];
const saveGifted = () => localStorage.setItem("gifted", JSON.stringify(state.gifted));

// ---- сохранение между перезагрузками (IndexedDB: скриншоты — как Blob)
const DB_NAME = "petit-cook", KEY = "state";
function idb() {
  return new Promise((ok, fail) => {
    const r = indexedDB.open(DB_NAME, 1);
    r.onupgradeneeded = () => r.result.createObjectStore("kv");
    r.onsuccess = () => ok(r.result); r.onerror = () => fail(r.error);
  });
}
let saveTimer = 0;
function save() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    try {
      const db = await idb();
      // скриншоты с ошибкой или без ячеек не сохраняем
      const data = {nextId, extras: state.extras, overrides: state.overrides, used: state.used, history: state.history,
        shots: state.shots.filter(s => s.blob && !s.scanning && s.cells.length && !(s.st && s.st.err))
          .map(s => ({id: s.id, blob: s.blob, hash: s.hash, time: s.time, tab: s.tab, cat: s.cat, st: s.st, cells: s.cells}))};
      db.transaction("kv", "readwrite").objectStore("kv").put(data, KEY);
    } catch (e) { console.warn("save failed", e); }
  }, 400);
}
// статус скриншота; у сохранённых старой версией (поле status — текст) выводится заново из ячеек
const shotSt = s => ({cloth: s.cat === "clothing", n: s.cells.length, unsure: s.cells.filter(c => !c.sure).length});
let histSeq = Date.now();
async function restore() {
  try {
    const db = await idb();
    const data = await new Promise(ok => { const r = db.transaction("kv").objectStore("kv").get(KEY); r.onsuccess = () => ok(r.result); r.onerror = () => ok(null); });
    if (!data) return;
    nextId = data.nextId || 1;
    Object.assign(state, {extras: data.extras || {}, overrides: data.overrides || {}, used: data.used || {}, history: data.history || []});
    state.history.forEach(e => { if (!e.id) e.id = ++histSeq; });
    histSeq = Math.max(histSeq, ...state.history.map(e => e.id));
    state.shots = (data.shots || []).map(s => ({...s, st: s.st || shotSt({...s, cells: s.cells || []}), url: URL.createObjectURL(s.blob)}));
    renderShots(); renderUnsure();
  } catch (e) { console.warn("restore failed", e); }
}

// ---- журнал «Сделано»: у каждой записи свой id, отмена удаляет именно её
const HIST_ICON = {dish: "🍳", menu: "🍽", compost: "🌱", gift: "🎁"};
function pushHistory(h, picks) {
  const e = {id: ++histSeq, h, picks, t: Date.now()};
  picks.forEach(n => { state.used[n] = (state.used[n] || 0) + 1; });
  state.history.push(e);
  return e.id;
}
function undoHistory(id) {
  const i = id == null ? state.history.length - 1 : state.history.findIndex(e => e.id === id);
  if (i < 0) { toast(t("undo_gone")); return false; }
  const [e] = state.history.splice(i, 1);
  e.picks.forEach(n => { state.used[n] = Math.max(0, (state.used[n] || 0) - 1); });
  if (e.h && e.h.k === "gift" && e.h.nb && state.gifted[e.h.nb]) { delete state.gifted[e.h.nb]; saveGifted(); }
  if (typeof compostDone !== "undefined" && compostDone && compostDone.id === e.id) compostDone = null;
  recalc();
  return true;
}
function histText(e) {
  const x = e.h;
  if (!x) return LANG === "ru" ? e.dish : t("hist_old");  // запись старой версии (текст по-русски)
  if (x.k === "compost") return t("hist_compost", {n: x.n});
  if (x.k === "menu") return t("hist_menu", {n: x.n});
  if (x.k === "gift") return t("hist_gift", {nb: nbName(x.nb)}) + (x.x ? ` (${label(x.x)})` : "");
  const d = lastResult && lastResult.all.find(r => r.name === x.name);
  return (d ? dname(d) : label(x.name)) + (x.n > 1 ? ` ×${x.n}` : "");
}
// в «Сделано» — только записи текущего игрового дня (с отменой); более старые — числом, очистка — в ⚙
const todayHist = () => { const d = gameDay(Date.now()); return state.history.filter(e => gameDay(e.t || 0) === d); };
function renderCooked() {
  const today = todayHist(), older = state.history.length - today.length;
  $("#cooked").classList.toggle("hidden", !today.length);
  const last = today.slice(-12).reverse();
  $("#cooked .list").innerHTML = last.map(e => {
    const txt = histText(e);
    return `<span class="hi">${HIST_ICON[e.h && e.h.k] || "•"} ${esc(txt)}${e.base ? ` <small class="empty">${esc(t("hist_base"))}</small>` : ""}<button class="x" data-hid="${e.id}" title="${esc(t("undo"))}" aria-label="${esc(t("undo_this", {x: txt}))}">↶</button></span>`;
  }).join("") + (today.length - last.length + older > 0 ? ` <span class="empty">${esc(t("hist_more", {n: today.length - last.length + older}))}</span>` : "");
  $("#clearHist").disabled = !state.history.length;
  $("#clearHist").textContent = t("clear_hist", {n: state.history.length});
}
function clearHistory() {
  const prev = state.history;
  state.history = [];
  renderCooked(); save();
  toast(t("hist_cleared"), () => { state.history = prev; renderCooked(); save(); });
}

// ---- тост: текст и до двух действий (по умолчанию — «отменить»)
// действие с tab — переход на вкладку: если пользователь сам туда перешёл, тост прячется
let toastTimer = 0, toastTabs = [];
function toast(text, actions = [], ms = 7000) {
  if (typeof actions === "function") actions = [{label: t("undo"), fn: actions}];
  toastTabs = actions.map(a => a.tab).filter(Boolean);
  $("#toast .msg").textContent = text;
  const box = $("#toast .tbtns"); box.innerHTML = "";
  actions.forEach(a => {
    const b = document.createElement("button"); b.textContent = a.label;
    b.onclick = () => { $("#toast").classList.add("hidden"); a.fn(); };
    box.append(b);
  });
  $("#toast").classList.remove("hidden");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => $("#toast").classList.add("hidden"), ms);
}

// ---- вкладки: 7 разделов + настройки; «Все рецепты», «Компостер» и «Овощи» — переключатели внутри «Готовки», «Разбора» и «Сада».
// На телефоне 8 подписей не помещаются: «Астровояж» там — переключатель внутри «Каталога» (кнопка панели скрыта, .phoneseg)
const TAB_NAV = {search: "cook", compost: "triage", crops: "flowers"};
const TABS = ["cook", "search", "gifts", "triage", "compost", "clothes", "flowers", "crops", "catalog", "astro", "settings"];
const PHONE = matchMedia("(max-width: 700px)");
const navOf = tab => tab === "astro" && PHONE.matches ? "catalog" : TAB_NAV[tab] || tab;
function syncNav() {
  const nav = navOf(state.tab);
  $$("#tabs [role=tab]").forEach(b => {
    const on = b.dataset.tab === nav;
    b.classList.toggle("on", on); b.setAttribute("aria-selected", on); b.tabIndex = on ? 0 : -1;
    b.setAttribute("aria-controls", "main-" + (on ? state.tab : b.dataset.tab));
  });
}
PHONE.addEventListener("change", syncNav);
function switchTab(tab, {push = true, focus = false} = {}) {
  if (!TABS.includes(tab)) tab = "cook";
  const prev = state.tab;
  state.tab = tab;
  if (prev === "compost" && tab !== "compost") compostDone = null;
  if (toastTabs.includes(tab)) $("#toast").classList.add("hidden");
  syncNav();
  $$("main[data-tab]").forEach(m => m.classList.toggle("hidden", m.dataset.tab !== tab));
  $$(".seg").forEach(g => setOn(g, b => b.dataset.go === tab));
  document.body.dataset.tab = tab;
  renderInvBar();
  setHash(push && prev !== tab);
  if (tab === "search") { renderSearch(); if (focus || !COARSE) $("#search").focus({preventScroll: true}); }
  if (tab === "compost") loadCompost();
  if (tab === "gifts") loadGifts();
  if (tab === "triage") loadTriage();
  if (tab === "clothes") loadClothing();
  if (tab === "flowers") loadFlowers();
  if (tab === "crops") loadCrops();
  if (tab === "astro") loadAstro();
  if (tab === "catalog") loadCatalog().then(() => { if (!COARSE) $("#catSearch").focus({preventScroll: true}); });
  if (prev !== tab) window.scrollTo({top: 0});
}
function setHash(push) {
  const h = "#" + state.tab + (state.tab === "catalog" ? catHashParams() : "");
  if (location.hash === h) return;
  if (push) history.pushState(null, "", h); else history.replaceState(null, "", h);
}
function readHash() {
  const [tab, qs] = location.hash.slice(1).split("?");
  if (tab === "catalog" && qs !== undefined) catFromHash(qs);
  return tab === "nbrs" ? "settings" : tab;
}
$("#tabs").onclick = e => { const b = e.target.closest("[role=tab]"); if (b) switchTab(b.dataset.tab); };
$("#tabs").addEventListener("keydown", e => {
  const bs = $$("#tabs [role=tab]").filter(b => b.getClientRects().length), i = bs.indexOf(document.activeElement);
  if (i < 0) return;
  const j = {ArrowRight: (i + 1) % bs.length, ArrowLeft: (i - 1 + bs.length) % bs.length, Home: 0, End: bs.length - 1}[e.key];
  if (j === undefined) return;
  e.preventDefault(); bs[j].focus(); switchTab(bs[j].dataset.tab);
});
document.addEventListener("click", e => { const b = e.target.closest(".seg [data-go], [data-goto]"); if (b) switchTab(b.dataset.go || b.dataset.goto); });
// «Назад» при открытом окне закрывает окно (окно кладёт запись в историю, см. openDialog)
let dlgBack = false;
window.addEventListener("popstate", () => {
  if (dlgBack) { dlgBack = false; return; }
  if ($("#dlg").open) { $("#dlg").close(); return; }
  const tab = readHash(); switchTab(tab, {push: false}); if (tab === "catalog" && CAT) { syncCatControls(); renderCatalog(); }
});

// ---- настройки: уровень готовки, уровень фермерства, язык, соседи; карточка первого запуска
function fillSelect(sel, from, to, withAny) {
  sel.innerHTML = (withAny ? `<option value="">${esc(t(withAny === "pick" ? "setup_pick_level" : "level_unknown"))}</option>` : "")
    + Array.from({length: to - from + 1}, (_, i) => `<option value="${from + i}">${from + i}</option>`).join("");
}
function renderLevel() {
  $("#level").value = state.level; $("#farmLevel").value = state.farmLevel;
  const chip = $("#lvlChip");
  chip.textContent = state.level ? t("lvl_chip", {n: state.level}) : t("lvl_chip_none");
  chip.classList.toggle("warn", !state.level);
  chip.title = t("set_title");
}
function setLevel(v) {
  state.level = v; localStorage.setItem("level", v); renderLevel(); recalc();
}
function setFarm(v) {
  state.farmLevel = Math.max(1, Math.min(13, +v || 1)); localStorage.setItem("farmLevel", state.farmLevel); renderLevel();
  if (state.tab === "compost") loadCompost();
}
function setMissing(list) {
  state.missingNeighbors = list; localStorage.setItem("missingNeighbors", JSON.stringify(list));
  $$("#nbrs input").forEach(i => { i.checked = !list.includes(i.dataset.n); });
  recalc();
}
// первая настройка: уровень нужно выбрать, «без соседей» — подтвердить вторым нажатием «Готово»
let obNoNb = false;
function obReset() {
  obNoNb = false; $("#obDone").textContent = t("setup_done");
  $("#obLevel").removeAttribute("aria-invalid"); $("#obLevelErr").classList.add("hidden");
}
function renderSetup() {
  $("#setupCard").classList.toggle("hidden", state.setupDone);
  if (state.setupDone) return;
  obReset();
  $("#obLevel").value = state.level || ""; $("#obFarm").value = Math.min(state.farmLevel, 13);
  if (nbList.length) $("#obNbrs").innerHTML = nbList.map(n => `<button type="button" data-n="${esc(n.name)}" aria-pressed="false">${esc(n.loc || n.name)}</button>`).join("");
}
function finishSetup(apply) {
  if (apply) {
    if (!$("#obLevel").value) {
      $("#obLevel").setAttribute("aria-invalid", "true"); $("#obLevelErr").classList.remove("hidden"); $("#obLevel").focus();
      return;
    }
    const have = new Set($$("#obNbrs button.on").map(b => b.dataset.n));
    if (!have.size && !obNoNb) { obNoNb = true; $("#obDone").textContent = t("setup_no_nbrs"); return; }
    setLevel($("#obLevel").value); setFarm($("#obFarm").value);
    setMissing(nbList.map(n => n.name).filter(n => !have.has(n)));
    toast(t("setup_done_toast", {n: state.level, m: have.size}), [{label: t("tab.settings"), fn: () => switchTab("settings"), tab: "settings"}]);
  }
  state.setupDone = true; localStorage.setItem("setupDone", "1"); renderSetup();
  const p = $("#drop .pick"); if (p) p.focus({preventScroll: true});
}

// ---- подсказки названий, соседи
const labelOf = x => x.loc && x.loc !== x.name ? `${x.loc} (${x.name})` : x.name;
const label = n => n === NONFOOD ? t("not_food") : (nameInfo.get(n) || {}).loc || n;
const resolveName = raw => nameByLabel.get(normQ(raw)) || nameByLabel.get(raw.trim().toLowerCase()) || raw.trim();
const nbName = n => nbNames[n] || n;

// ---- ввод картинок: вставка на любой вкладке, без перехода
document.addEventListener("paste", e => {
  const hasText = [...(e.clipboardData?.items || [])].some(i => i.type === "text/plain");
  if (e.target.closest && e.target.closest("input, textarea") && hasText) return;
  const files = [...(e.clipboardData?.items || [])].filter(i => i.type.startsWith("image/")).map(i => i.getAsFile());
  if (files.length && state.tab === "flowers") { e.preventDefault(); flowerFiles(files); return; }
  if (files.length) { e.preventDefault(); files.forEach(f => addShot(f)); }
});
const drop = $("#drop");
["dragenter", "dragover"].forEach(x => drop.addEventListener(x, e => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach(x => drop.addEventListener(x, e => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", e => [...e.dataTransfer.files].filter(f => f.type.startsWith("image/")).forEach(f => addShot(f)));
$("#file").onchange = e => { [...e.target.files].forEach(f => addShot(f)); e.target.value = ""; };
document.addEventListener("click", e => { if (e.target.closest(".pick")) $("#file").click(); });

const fmtTime = (ms, month) => new Date(ms).toLocaleString(LOCALE, {day: "numeric", month, hour: "2-digit", minute: "2-digit"});
const gameDay = ms => { const d = new Date(ms - 6 * 3600 * 1000); return `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`; };
const tabName = s => s.tab ? t("stab." + s.tab) : s.cat === "clothing" ? t("stab.clothing") : "";
// точный дубль скриншота (тот же файл ещё раз) не добавляется; хэш — по исходному файлу
async function fileHash(b) {
  try {
    const d = await crypto.subtle.digest("SHA-256", await b.arrayBuffer());
    return [...new Uint8Array(d).slice(0, 12)].map(x => x.toString(16).padStart(2, "0")).join("");
  } catch { return null; }
}
// после распознавания храним уменьшенную копию для миниатюры (ячейки уже распознаны): ~30 КБ вместо ~3 МБ
async function shrinkShot(s) {
  if (!s.blob || s.blob.size < 200000 || typeof OffscreenCanvas === "undefined") return;
  try {
    const bm = await createImageBitmap(s.blob), w = Math.min(480, bm.width), h = Math.round(bm.height * w / bm.width);
    const c = new OffscreenCanvas(w, h);
    c.getContext("2d").drawImage(bm, 0, 0, w, h); bm.close();
    const small = await c.convertToBlob({type: "image/webp", quality: 0.8});
    if (small.size >= s.blob.size) return;
    URL.revokeObjectURL(s.url);
    s.blob = small; s.url = URL.createObjectURL(small);
  } catch { /* остаётся исходник */ }
}
async function addShot(file, shot) {
  if (!shot) {
    const hash = await fileHash(file);
    if (hash && state.shots.some(s => s.hash === hash)) { toast(t("dup_shot")); return; }
    shot = {id: nextId++, url: URL.createObjectURL(file), blob: file, hash, time: Date.now(), cells: []};
    state.shots.push(shot);
  } else if (shot.hash && state.shots.some(s => s !== shot && s.hash === shot.hash && s.st && s.st.n)) {
    state.shots = state.shots.filter(s => s !== shot);
    renderShots(); toast(t("dup_shot"));
    return;
  }
  shot.scanning = true; shot.st = null; renderShots();
  let replaced = false;
  try {
    const data = await request(`/scan?lang=${LANG}`, {method: "POST", body: shot.blob});
    if (data.error) throw new Error(data.error);
    if (data.squares) {
      // «Объекты» или панель посадки — не инвентарь рюкзака: разбирает вкладка «Цветы»
      state.shots = state.shots.filter(s => s !== shot); renderShots();
      toast(t("fl.squares_toast"), [{label: t("fl.open"), tab: "flowers", fn: () => flowerFiles([shot.blob])}], 10000);
      return;
    }
    shot.tab = data.tab || null;
    shot.cat = data.tab === "clothing" ? "clothing" : "items";
    shot.cells = data.cells.map(c => ({...c, chosen: c.sure ? c.name : undefined}));
    shot.st = shotSt(shot);
    if (shot.cells.length) { replaced = replaceOld(shot); await shrinkShot(shot); }
  } catch (err) { shot.st = {err: err.net ? "net" : err.message, retry: !!(err.net || err.server)}; }
  shot.scanning = false;
  renderShots(); renderUnsure(); recalc();
  if (!replaced && shot.st.n && (state.tab !== "cook" || (shot.cat === "clothing" && state.tab !== "clothes"))) {
    const acts = [];
    if (shot.st.unsure) acts.push({label: t("check_btn"), tab: "cook", fn: () => { switchTab("cook"); $("#unsureBox").scrollIntoView({block: "center"}); }});
    if (shot.cat === "clothing" && state.tab !== "clothes") acts.push({label: t("open_clothes"), tab: "clothes", fn: () => switchTab("clothes")});
    toast(t("shot_added", {x: shotStatus(shot)}), acts);
  }
}
// новый скриншот вкладки заменяет скриншоты той же вкладки старше 30 минут (прокрученные страницы одного снимка остаются)
function replaceOld(shot) {
  if (!shot.tab) return false;
  const now = Date.now();
  const old = state.shots.filter(s => s !== shot && !s.scanning && (s.tab ? s.tab === shot.tab : (s.cat || "items") === shot.cat)
    && now - (s.time || 0) > SNAPSHOT_GAP);
  if (!old.length) return false;
  const names = new Set(old.flatMap(s => s.cells.map(c => c.chosen).filter(Boolean)));
  const saved = {};
  for (const k of ["used", "overrides", "extras"]) {
    saved[k] = {};
    names.forEach(n => { if (n in state[k]) { saved[k][n] = state[k][n]; delete state[k][n]; } });
  }
  // расход записей журнала уже учтён в новом снимке: их отмена не должна возвращать эти продукты
  const picks = new Map();
  state.history.forEach(e => {
    const keep = e.picks.filter(n => !names.has(n));
    if (keep.length !== e.picks.length) { picks.set(e, {picks: e.picks, base: e.base}); e.picks = keep; e.base = true; }
  });
  state.shots = state.shots.filter(s => !old.includes(s));
  const when = fmtTime(Math.min(...old.map(s => s.time || now)), "short");
  toast(t("shot_replaced", {x: tabName(shot), when}), [{label: t("shot_keep_old"), fn: () => {
    state.shots = [...old, ...state.shots].sort((a, b) => (a.time || 0) - (b.time || 0));
    for (const k of Object.keys(saved)) Object.assign(state[k], saved[k]);
    picks.forEach((v, e) => { e.picks = v.picks; if (v.base) e.base = true; else delete e.base; });
    renderShots(); renderUnsure(); recalc();
  }}], 10000);
  return true;
}
function shotStatus(s) {
  if (s.scanning) {
    const q = state.shots.filter(x => x.scanning);
    return q.length > 1 ? t("st.scanning_n", {i: q.indexOf(s) + 1, n: q.length}) : t("st.scanning");
  }
  const st = s.st || {};
  if (st.err === "net") return t("st.net");
  if (st.err) return t("st.err", {x: st.err});
  if (!st.n) return t("st.none");
  return [tabName(s), t("st.cells", {n: st.n}), st.unsure ? t("st.unsure", {n: st.unsure}) : ""].filter(Boolean).join(" · ");
}
function invAge() {
  const ok = state.shots.filter(s => !s.scanning && s.st && s.st.n);
  if (!ok.length) return null;
  const now = Date.now(), today = gameDay(now);
  const stale = ok.filter(s => gameDay(s.time || 0) !== today || now - (s.time || 0) > STALE_MS);
  return {newest: Math.max(...ok.map(s => s.time || 0)), tabs: new Set(ok.map(s => s.tab || s.cat)).size,
          stale: [...new Set(stale.map(s => tabName(s) || t("stab.unknown")))]};
}
function renderShots() {
  const has = state.shots.length > 0;
  drop.classList.toggle("big", !has);
  $("#shots").innerHTML = state.shots.map(s => {
    const st = shotStatus(s), bad = !s.scanning && (!s.st || s.st.err || !s.st.n);
    return `<div class="shot${bad ? " bad" : ""}${s.scanning ? " busy" : ""}"><img src="${s.url}" alt="${esc(t("shot_alt", {x: tabName(s) || t("stab.unknown")}))}">
      <div class="st" title="${esc(st + (s.time ? " · " + fmtTime(s.time, "short") : ""))}">${esc(st)}</div>
      ${s.st && s.st.retry ? `<button class="retry" data-retry="${s.id}">${esc(t("retry"))}</button>` : ""}
      <button class="x" data-rm="${s.id}" title="${esc(t("remove"))}" aria-label="${esc(t("remove_shot"))}">×</button></div>`;
  }).join("");
  const age = invAge(), info = $("#shotInfo"), none = state.shots.some(s => !s.scanning && s.st && !s.st.err && !s.st.n);
  info.classList.toggle("hidden", !age && !none);
  info.title = t("saved_note2");
  info.innerHTML = (age ? esc(t("inv_from", {when: fmtTime(age.newest, "short"), n: age.tabs})) : "")
    + (age && age.stale.length ? ` <span class="warn">${esc(t("inv_stale", {x: list(age.stale)}))}</span>` : "")
    + (none ? ` <span class="warn">${esc(t("st.none_hint"))}</span>` : "");
  renderInvBar();
}
$("#shots").onclick = e => {
  const r = e.target.closest("[data-retry]");
  if (r) { const s = state.shots.find(x => x.id === +r.dataset.retry); if (s) addShot(null, s); return; }
  const id = +(e.target.closest("[data-rm]") || {dataset: {}}).dataset.rm; if (!id) return;
  state.shots = state.shots.filter(s => s.id !== id);
  renderShots(); renderUnsure(); recalc();
};
// полоса «Инвентарь от …» над вкладками, которые зависят от снимка
function renderInvBar() {
  const bar = $("#invBar");
  const show = !["cook", "catalog", "astro", "settings", "flowers"].includes(state.tab);
  bar.classList.toggle("hidden", !show);
  if (!show) return;
  const age = invAge(), n = Object.keys(lastInv).length;
  bar.innerHTML = age
    ? `📸 ${esc(t("inv_from", {when: fmtTime(age.newest, "short"), n: age.tabs}))} · ${esc(t("bar_items", {n}))}<span class="empty kbdhint"> · ${t("bar_update")}</span>
       <button class="sm" data-edit-inv>${esc(t("edit_inv"))}</button>${age.stale.length ? ` <span class="warn">${esc(t("inv_stale", {x: list(age.stale)}))}</span>` : ""}`
    : `📸 ${t("bar_empty")} <button class="sm pick">${esc(t("pick_files"))}</button>`;
}
document.addEventListener("click", e => {
  if (!e.target.closest("[data-edit-inv]")) return;
  switchTab("cook"); $("#invBox").open = true;
  $("#invSec").scrollIntoView({block: "start"}); $("#invSearch").focus({preventScroll: true});
});

// ---- неуверенные ячейки: одинаковые (те же кандидаты и количество) — одна группа; вопросы по одному, клавиши 1–9, S, ←
const unsureKey = c => c.candidates.map(o => o.name).join("|") + "#" + c.count;
const answerLog = [];
function unsureGroups() {
  const groups = new Map();
  state.shots.forEach(s => s.cells.forEach(c => {
    if (c.sure) return;
    const k = unsureKey(c);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(c);
  }));
  return groups;
}
const candName = o => (nameInfo.get(o.name) || {}).loc || o.loc || o.name;
function renderUnsure() {
  const groups = [...unsureGroups().entries()];
  const pending = groups.filter(([, cs]) => cs[0].chosen === undefined), done = groups.filter(([, cs]) => cs[0].chosen !== undefined);
  $("#unsureBox").classList.toggle("hidden", groups.length === 0);
  $("#unsureBox h2 small").textContent = pending.length ? t("unsure_pending", {n: pending.length}) : t("unsure_done");
  const cur = pending[0];
  let html = "";
  if (cur) {
    const [k, cs] = cur, c = cs[0], key = esc(k);
    html += `<div class="ustep"><div class="uprog">${esc(t("unsure_step", {i: done.length + 1, n: groups.length}))}${cs.length > 1 ? ` · ${esc(t("unsure_same", {n: cs.length}))}` : ""}</div>
      <div class="uc"><div class="uthumb"><img src="${c.thumb}" alt="${esc(t("cell_alt", {n: c.count, x: candName(c.candidates[0])}))}"><b>×${c.count}</b></div><div class="opts">
      ${c.candidates.map((o, i) => `<button data-k="${key}" data-n="${esc(o.name)}"><kbd>${i + 1}</kbd>${o.icon ? `<img src="${iconUrl(o.name)}" alt="">` : ""}${esc(candName(o))}</button>`).join("")}
      <div class="other"><input type="text" list="allnames" placeholder="${esc(t("other_ph"))}" data-k="${key}" aria-label="${esc(t("item_aria"))}">
        <button data-k="${key}" data-other="1">${esc(t("ok"))}</button></div>
      <button class="skip" data-k="${key}" data-skip="1"><kbd>S</kbd> ${esc(t("skip"))}</button>
    </div></div><p class="empty keys">${esc(t("unsure_keys"))}</p></div>`;
  }
  if (done.length) html += `<div class="udone">${done.map(([k, cs]) => {
    const c = cs[0];
    const what = c.chosen === null ? t("skipped") : c.chosen === NONFOOD ? t("not_food") : "✓ " + label(c.chosen);
    return `<span class="ud">${esc(what)} ×${c.count}<button class="linkbtn" data-k="${esc(k)}" data-undo="1">${esc(t("change"))}</button></span>`;
  }).join("")}</div>`;
  if (!cur && done.length) html = `<p class="empty">${esc(t("unsure_note"))}</p>` + html;
  $("#unsure").innerHTML = html;
}
async function choose(key, name) {
  const group = unsureGroups().get(key) || [];
  if (!group.length) return;
  group.forEach(c => { c.chosen = name; });
  if (name !== undefined) answerLog.push(key);
  renderUnsure(); recalc();
  if (!name) return;
  try {
    await request("/teach", {method: "POST", body: JSON.stringify({name, patch: group[0].patch})});
    // перепроверяем оставшиеся вопросы: копии этой же ячейки теперь узнаются по образцу
    const pending = []; unsureGroups().forEach(cs => cs.forEach(c => { if (c.chosen === undefined) pending.push(c); }));
    if (!pending.length) return;
    const res = await api("/rematch", {cells: pending.map(c => ({patch: c.patch, bg: c.bg, clothing: c.clothing}))});
    res.cells.forEach((r, i) => {
      const c = pending[i];
      c.candidates = r.candidates;
      if (r.sure) { c.chosen = r.name; c.name = r.name; }
    });
    renderUnsure(); recalc();
  } catch (e) { if (!e.net) toast(errText(e)); }
}
function skipGroup(key) {
  (unsureGroups().get(key) || []).forEach(c => { c.chosen = null; });
  answerLog.push(key); renderUnsure(); recalc();
}
$("#unsure").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.undo) return choose(b.dataset.k, undefined);
  if (b.dataset.skip) return skipGroup(b.dataset.k);
  if (b.dataset.other) {
    const inp = b.parentElement.querySelector("input");
    if (inp.value.trim()) choose(b.dataset.k, resolveName(inp.value));
    return;
  }
  choose(b.dataset.k, b.dataset.n);
};
$("#unsure").addEventListener("keydown", e => {
  if (e.key === "Enter" && e.target.matches(".other input") && e.target.value.trim())
    choose(e.target.dataset.k, resolveName(e.target.value));
});
document.addEventListener("keydown", e => {
  if (state.tab !== "cook" || e.ctrlKey || e.metaKey || e.altKey || document.querySelector("dialog[open]")) return;
  if (e.target.closest && e.target.closest("input, select, textarea")) return;
  // «←» работает и после последнего ответа, когда вопросов уже нет
  if ((e.key === "ArrowLeft" || e.key === "Backspace") && answerLog.length && !$("#unsureBox").classList.contains("hidden")) {
    e.preventDefault(); choose(answerLog.pop(), undefined); return;
  }
  const step = $("#unsure .ustep");
  if (!step) return;
  const btns = [...step.querySelectorAll("[data-n]")];
  if (/^[1-9]$/.test(e.key) && btns[+e.key - 1]) { e.preventDefault(); btns[+e.key - 1].click(); }
  else if (e.key.toLowerCase() === "s" || e.key.toLowerCase() === "ы") { e.preventDefault(); step.querySelector("[data-skip]").click(); }
  else if (e.key === "Enter" && !e.target.closest("button, a") && btns[0]) { e.preventDefault(); btns[0].click(); }
});

// ---- инвентарь: одна ячейка может попасть на два скриншота, объединяем пары (имя, кол-во) как мультимножества
function baseInventory() {
  const merged = {};
  for (const s of state.shots) {
    const local = {};
    for (const c of s.cells) if (c.chosen && c.chosen !== NONFOOD) {
      const k = c.chosen + "\u0000" + c.count; local[k] = (local[k] || 0) + 1;
    }
    for (const [k, v] of Object.entries(local)) merged[k] = Math.max(merged[k] || 0, v);
  }
  const inv = {};
  for (const [k, v] of Object.entries(merged)) {
    const [n, cnt] = k.split("\u0000"); inv[n] = (inv[n] || 0) + (+cnt) * v;
  }
  return inv;
}
function inventory() {
  const inv = baseInventory();
  for (const [n, v] of Object.entries(state.extras)) inv[n] = (inv[n] || 0) + v;
  for (const [n, v] of Object.entries(state.overrides)) if (n in inv) inv[n] = v;
  for (const [n, v] of Object.entries(state.used)) if (n in inv) inv[n] = Math.max(0, inv[n] - v);
  return inv;
}
let lastInv = {};
const INV_KINDS = ["food", "creature", "material", "dish", "clothing", ""];
const kindOf = n => (nameInfo.get(n) || {}).kind || (n in state.extras ? "food" : "material");
// поиск в инвентаре — по всем видам сразу (чипы показывают число совпадений), с ранжированием как в каталоге
function renderInventory(inv) {
  const cnt = {}; Object.keys(inv).forEach(n => { cnt[kindOf(n)] = (cnt[kindOf(n)] || 0) + 1; });
  if (state.invKind && !cnt[state.invKind] && Object.keys(inv).length) state.invKind = "";
  $("#invNote").textContent = t("inv_note", {food: cnt.food || 0, creature: cnt.creature || 0, material: cnt.material || 0})
    + (cnt.dish ? t("inv_note_dish", {n: cnt.dish}) : "");
  const qs = prepQuery($("#invSearch").value);
  let score = null;
  if (qs) {
    const objs = Object.keys(inv).map(n => indexFields({n}, [label(n), n.startsWith("cloth:") ? "" : n], [t("inv." + kindOf(n))], []));
    score = new Map(searchAll(objs, qs).found.map(o => [o.n, o._s]));
  }
  const shown = score ? {} : cnt;
  if (score) score.forEach((_, n) => { shown[kindOf(n)] = (shown[kindOf(n)] || 0) + 1; });
  const kind = score ? "" : state.invKind;
  $("#invFilter").innerHTML = INV_KINDS.map(k => {
    const n = k ? shown[k] || 0 : score ? score.size : Object.keys(inv).length;
    return `<button data-k="${k}" ${k && !n ? "disabled" : ""}>${esc(k ? t("inv." + k) : t("all"))} <small>${n}</small></button>`;
  }).join("");
  setOn($("#invFilter"), b => b.dataset.k === kind);
  const rows = Object.entries(inv).filter(([n]) => (!kind || kindOf(n) === kind) && (!score || score.has(n)));
  rows.sort((a, b) => (score ? score.get(b[0]) - score.get(a[0]) : 0) || cmp(label(a[0]), label(b[0])));
  const q = !!qs;
  $("#inv").innerHTML = rows.map(([n, c]) => `
    <div class="it"><img src="${iconUrl(n)}" alt="" onerror="this.style.visibility='hidden'">
    <span title="${esc(label(n) + (label(n) !== n && !n.startsWith("cloth:") ? ` (${n})` : ""))}">${esc(label(n))}</span>
    <input type="number" min="0" value="${c}" data-n="${esc(n)}" aria-label="${esc(t("count_aria", {x: label(n)}))}"></div>`).join("")
    || `<div class="empty">${esc(q ? t("nothing_found") : t("empty"))}</div>`;
}
$("#invFilter").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  state.invKind = b.dataset.k; $("#invSearch").value = ""; renderInventory(inventory());
};
$("#invSearch").oninput = () => renderInventory(inventory());
function setCount(n, v) {
  const val = Math.max(0, +v || 0) + (state.used[n] || 0);
  if (n in state.extras || !(n in baseInventory())) state.extras[n] = val; else state.overrides[n] = val;
  recalc();
}
$("#inv").onchange = e => { const n = e.target.dataset.n; if (n) setCount(n, e.target.value); };
function addExtra(n, c) {
  if (!n) return;
  state.extras[n] = (state.extras[n] || 0) + c;
  $("#invBox").open = true; recalc();
}
$("#addBtn").onclick = () => {
  addExtra(resolveName($("#addName").value), Math.max(1, +$("#addCount").value || 1));
  $("#addName").value = "";
};
document.querySelectorAll("[data-quick]").forEach(b => b.onclick = () => addExtra(b.dataset.quick, 1));
function resetAll() {
  const prev = {shots: state.shots, extras: state.extras, overrides: state.overrides, used: state.used, history: state.history};
  toast(t("cleared"), () => { Object.assign(state, prev); renderShots(); renderUnsure(); recalc(); });
  Object.assign(state, {shots: [], extras: {}, overrides: {}, used: {}, history: []});
  renderShots(); renderUnsure(); recalc();
}
$("#reset").onclick = resetAll; $("#reset2").onclick = resetAll;
// окно «сколько у тебя»: клик по чипу ингредиента
let qName = null;
function openQty(n) {
  qName = n;
  $("#qdlgT").innerHTML = `<img src="${iconUrl(n)}" alt="" onerror="this.remove()"> ${esc(label(n))}`;
  $("#qdlgN").value = inventory()[n] ?? 0;
  $("#qdlgN").setAttribute("aria-label", t("count_aria", {x: label(n)}));
  $("#qdlg").showModal(); $("#qdlgN").select();
}
$("#qdlg").addEventListener("close", () => { if ($("#qdlg").returnValue === "save" && qName) setCount(qName, $("#qdlgN").value); qName = null; });

// ---- расчёт
let recalcTimer = 0, seq = 0;
function recalc() {
  clearTimeout(recalcTimer);
  recalcTimer = setTimeout(async () => {
    const inv = inventory(), my = ++seq;
    lastInv = inv; giftsData = null;
    renderInventory(inv); renderInvBar();
    save();
    let data;
    try {
      data = await api("/cook", {inventory: inv, level: +state.level || null, missing_neighbors: state.missingNeighbors});
    } catch (e) {
      if (my !== seq) return;
      $("#canSec").classList.add("stale");
      $("#canNote").textContent = e.net ? t("stale_net") : t("stale_err");
      if (!e.net) toast(errText(e), [{label: t("retry"), fn: recalc}]);
      return;
    }
    if (my !== seq) return;
    $("#canSec").classList.remove("stale");
    data.hasInv = Object.keys(inv).length > 0;
    data.all.forEach((d, i) => { d._i = i; indexFields(d, [dname(d), d.name], [d.category, d.kitchen], [...d.slots, ...(d.slots_en || [])]); });
    lastResult = data; render();
    if (state.tab === "compost") loadCompost();
    if (state.tab === "gifts") loadGifts();
    if (state.tab === "triage") loadTriage();
    if (state.tab === "clothes") loadClothing();
    if (state.tab === "flowers") renderFlowers();
    if (state.tab === "crops") { renderCrNow(); renderCropTab(); }
    if (state.tab === "astro") renderAstro();
    if (!$("#menuPanel").classList.contains("hidden")) loadMenu();
  }, 120);
}
const cookable = d => !d.freestyle && !d.hidden_slots;
const inBook = d => state.learned.has(d.name), notInBook = d => state.notInBook.has(d.name);
// «изучить»: рецепта нет в книге (или не отмечен), но его открывают сами — «Изучение блюда» / «По вдохновению»
const discoverable = d => d.discover && !inBook(d);
const bookOk = (f, d) => ({"": true, mine: inBook(d), missing: notInBook(d), discover: discoverable(d)})[f] ?? true;
const mine = d => bookOk(state.bookFilter, d);
Object.defineProperty(state, "onlyLearned", {get: () => state.bookFilter === "mine"});
const canCook = d => cookable(d) && !d.blocked && d.picks;
const almostCook = d => cookable(d) && !d.blocked && !d.picks && d.missing.length === 1;
const kitchenOk = d => !state.kitchen || d.kitchen_key === state.kitchen;
function setBook(name, value) {  // value: "have" | "missing" | null
  state.learned.delete(name); state.notInBook.delete(name);
  if (value === "have") state.learned.add(name);
  if (value === "missing") state.notInBook.add(name);
  saveBook(); render();
}
const saveBook = () => {
  localStorage.setItem("learned", JSON.stringify([...state.learned]));
  localStorage.setItem("notInBook", JSON.stringify([...state.notInBook]));
};
function setBookFilter(v) {
  state.bookFilter = v; localStorage.setItem("bookFilter", v);
  setOn($("#bookFilter"), b => b.dataset.b === v); render();
}
$("#bookFilter").onclick = e => { const b = e.target.closest("button"); if (b) setBookFilter(b.dataset.b); };
$("#sortBy").onchange = e => { state.sortBy = e.target.value; localStorage.setItem("sortBy", state.sortBy); render(); };
const KITCHENS = ["", "Cooking Pot", "Oven", "Blender"];
const kitchenName = k => k ? t("k." + k) : t("all");
function renderKitchens() {
  $$(".kitchens").forEach(box => {
    box.innerHTML = `<span class="grp-l">${esc(t("kitchen_l"))}</span>` + KITCHENS.map(k => `<button data-k="${k}">${esc(kitchenName(k))}</button>`).join("");
    setOn(box, b => b.dataset.k === state.kitchen);
  });
}
function setKitchen(k) {
  state.kitchen = k; localStorage.setItem("kitchen", k);
  $$(".kitchens").forEach(box => setOn(box, b => b.dataset.k === k));
  render();
}
document.addEventListener("click", e => { const b = e.target.closest(".kitchens button"); if (b) setKitchen(b.dataset.k); });
const learnBox = d => `<div class="book" data-book="${esc(d.name)}">
  <button class="${inBook(d) ? "on" : ""}" aria-pressed="${inBook(d)}" data-v="have" title="${esc(t("in_book_title"))}">${esc(t("in_book"))}</button>
  <button class="${notInBook(d) ? "on miss" : ""}" aria-pressed="${notInBook(d)}" data-v="missing" title="${esc(t("not_in_book_title"))}">${esc(t("not_in_book"))}</button>
  ${discoverable(d) ? `<span class="hint" title="${esc(t("can_learn_title", {k: d.kitchen}))}">${esc(t("sf.discover"))}</span>` : ""}</div>`;
const dname = d => d.loc || d.name;
function sortDishes(list, by = state.sortBy) {
  const nm = (a, b) => cmp(dname(a), dname(b));
  const f = {strength: (a, b) => (b.strength || 0) - (a.strength || 0) || nm(a, b), times: (a, b) => (b.times || 0) - (a.times || 0) || nm(a, b),
             level: (a, b) => (a.level || 0) - (b.level || 0) || nm(a, b), name: nm}[by] || nm;
  return list.slice().sort(f);
}
// чип ингредиента: в карточке — только мышью (клавиатурой — в окне блюда), в окне — кнопка «сколько у тебя»
const picksHtml = (picks, focusable) => picks.map(p => `<button type="button" class="ing" data-edit="${esc(p.name)}" ${focusable ? "" : `tabindex="-1"`}
  title="${esc(t("edit_count", {x: label(p.name)}))}">${p.icon ? `<img src="${iconUrl(p.name)}" alt="">` : ""}${esc(label(p.name) !== p.name ? label(p.name) : p.loc || p.name)}</button>`).join("");
const DISH_EMOJI = {"Cooking Pot": "🍲", "Oven": "🔥", "Blender": "🥤"};
const dishImg = d => d.icon ? `<img src="/dish?name=${encodeURIComponent(d.name)}" alt="">` : `<div class="noimg" aria-hidden="true">${DISH_EMOJI[d.kitchen_key] || "🍽"}</div>`;
function giftFor(d) {
  const p = (typeof lastGiftPlan !== "undefined" ? lastGiftPlan : []).filter(e => e.choice && e.choice.cook && e.choice.name === d.name && state.gifted[e.neighbor] !== giftDay);
  return p.length ? `<div class="giftnote">${esc(t("in_gift_plan", {x: list(p.map(e => e.loc || e.neighbor))}))}</div>` : "";
}
// на карточках «Можно приготовить» книга — значком (отметить — в окне блюда или во «Всех рецептах»)
const bookBadge = d => inBook(d) ? `<span class="bk" title="${esc(t("in_book_title"))}">📖</span>`
  : notInBook(d) ? `<span class="bk miss" title="${esc(t("not_in_book_title"))}">✗📖</span>`
  : discoverable(d) ? `<span class="bk" title="${esc(t("can_learn_title", {k: d.kitchen}))}">💡</span>` : "";
function dishHead(d, badge) {
  const lvlWarn = !state.level && d.level > 1 ? `<span class="lvlneed">${esc(t("need_lvl", {n: d.level}))}</span>` : "";
  const meta = [d.kitchen, state.level || !d.level ? (d.level ? t("lvl", {n: d.level}) : "") : "", d.strength ? t("strength", {n: d.strength}) : "", d.quality_loc || ""]
    .filter(Boolean).map(esc).join(" · ");
  const bk = badge ? bookBadge(d) : "";
  return `${dishImg(d)}<button type="button" class="nm" data-open="${d._i}">${esc(dname(d))}</button>`
    + (canCook(d) ? `<span class="times" title="${esc(t("times_title"))}">×${d.times}</span>` : `<span></span>`)
    + `<div class="meta">${lvlWarn}${lvlWarn && meta ? " · " : ""}${meta}${bk ? " " + bk : ""}</div>`;
}
function statusLine(d) {
  if (d.freestyle) return `<div class="status">${esc(t("freestyle_status"))}</div>`;
  if (d.blocked) return `<div class="status block">${esc(d.blocked)}</div>`;
  if (d.picks) return `<div class="status ok">${esc(t("can_status", {n: d.times}))}</div>`;
  return `<div class="status warn">${esc(t("missing", {x: list(d.missing)}) + (d.hidden_slots ? t("unknown_ing") : ""))}</div>`;
}
const qtyBox = d => d.times > 1
  ? `<label class="qtyl" title="${esc(t("qty_title", {n: d.times}))}">${esc(t("srv_l"))} <input type="number" class="qty" min="1" max="${d.times}" value="1" data-qty="${d._i}"></label>`
  : "";
const pasteFirst = () => `<div class="empty">${t("paste_here")} <button class="pick sm">${esc(t("pick_files"))}</button></div>`;
const bookLabel = f => ({mine: t("book.mine"), missing: t("book.missing"), discover: t("sf.discover")})[f] || "";

function render() {
  renderCooked();
  if (!lastResult) return;
  const has = lastResult.hasInv;
  $("#almostSec").classList.toggle("hidden", !has);
  // пока нет инвентаря: без фильтров и ссылки «Перейти к результатам»
  $("#canSec").classList.toggle("noinv", !has);
  $("#skipLink").classList.toggle("hidden", !has);
  $("#lvlWarn").classList.toggle("hidden", !!state.level || !has);
  $("#lvlWarn").innerHTML = `<span>${t("lvl_warn")}</span> <button class="sm" data-set-level>${esc(t("lvl_set"))}</button>`;
  $("#learnedNote").textContent = (state.learned.size || state.notInBook.size)
    ? t("learned_note", {a: state.learned.size, b: state.notInBook.size}) : t("learned_hint");
  if (state.bookFilter === "discover" && +state.level && +state.level < 3) $("#learnedNote").textContent += t("discover_low");
  if (!has) {
    $("#can").innerHTML = `<div class="empty">${esc(t("paste_inv"))}</div>`;
    $("#canNote").textContent = $("#almostNote").textContent = "";
  } else {
    const base = lastResult.all.filter(d => canCook(d) && kitchenOk(d));
    const can = sortDishes(base.filter(mine));
    const almost = sortDishes(lastResult.all.filter(d => almostCook(d) && mine(d) && kitchenOk(d)));
    $("#canNote").textContent = t("can_note2", {n: can.length});
    $("#almostNote").textContent = `— ${almost.length}`;
    let empty = esc(t("nothing_cooks"));
    if (!can.length && state.bookFilter && base.length) {
      empty = esc(state.bookFilter === "mine" && !state.learned.size ? t("book_empty_mine")
        : t("book_filter_zero", {f: bookLabel(state.bookFilter), n: base.length})) + ` <button class="sm" data-bookall>${esc(t("show_all"))}</button>`;
    } else if (!can.length && state.kitchen && lastResult.all.some(canCook)) {
      empty = esc(t("kitchen_zero", {k: kitchenName(state.kitchen)})) + ` <button class="sm" data-kclear>${esc(t("show_all"))}</button>`;
    }
    $("#can").innerHTML = can.map(d => `<div class="dish q-${d.quality}" data-i="${d._i}">${dishHead(d, true)}
      <div class="ings">${picksHtml(d.picks)}</div>${giftFor(d)}
      <div class="cookrow"><button class="cook" data-cook="${d._i}">${esc(t("done_btn"))}</button>${qtyBox(d)}</div></div>`).join("")
      || `<div class="empty">${empty}</div>`;
    const shown = state.almostAll ? almost : almost.slice(0, 6);
    $("#almost").innerHTML = shown.map(d => `<div class="dish q-${d.quality}" data-i="${d._i}">${dishHead(d, true)}
      <div class="need">${esc(t("missing", {x: d.missing[0]}))}</div></div>`).join("") || `<div class="empty">—</div>`;
    $("#almostMore").classList.toggle("hidden", shown.length >= almost.length);
    $("#almostMore").textContent = t("show_all_n", {n: almost.length});
  }
  renderSearch();
}
$("#almostMore").onclick = () => { state.almostAll = true; render(); };

// ---- «Все рецепты»: поиск с ранжированием, по ингредиенту — все рецепты, куда он подходит (/uses)
const usesCache = new Map();
function fetchUses(en) {
  if (!usesCache.has(en)) usesCache.set(en, request(`/uses?name=${encodeURIComponent(en)}`).catch(e => { usesCache.delete(en); throw e; }));
  return usesCache.get(en);
}
// запрос → ингредиенты (EN-ключи): точное название, ссылка «Показать все во «Всех рецептах»» или до 3 предметов:
// CJK/тайский — часть названия («银板»), остальные — лучшие совпадения поиска без опечаток (слово целиком, начало или основа:
// «паку» → оба паку, «клубнику», «strawberries», «манг»)
const ingOk = en => en && !en.startsWith("cloth:") && (nameInfo.get(en) || {}).kind !== "dish";
let ingIndex = null;
function ingredientFor(q) {
  const n = normQ(q);
  if (!n || state.ingOff === n) return null;
  if (state.ingPin && state.ingPin.q === n) return [state.ingPin.en];
  const en = nameByLabel.get(n);
  if (ingOk(en)) return [en];
  let hits;
  if (NOSPACE.test(n)) {
    if (n.replace(/ /g, "").length < 2) return null;
    hits = allNames.filter(x => ingOk(x.name) && (normQ(x.loc).includes(n) || normQ(x.name).includes(n))).map(x => x.name);
  } else {
    if (n.length < 3) return null;
    if (!ingIndex || ingIndex.src !== allNames) {
      ingIndex = allNames.filter(x => ingOk(x.name)).map(x => indexFields({en: x.name}, [x.loc || x.name, x.name], [], []));
      ingIndex.src = allNames;
    }
    const r = searchAll(ingIndex, prepQuery(q));
    if (r.typo || !r.found.length) return null;
    const top = Math.max(...r.found.map(o => o._s));
    let best = r.found.filter(o => o._s >= Math.max(50, top - 5));
    // совпало только начало названия («манг»): самое короткое имя (манго, а не манговое дерево)
    if (top < 85) { const len = Math.min(...best.map(o => o._n.length)); best = best.filter(o => o._n.length === len); }
    hits = best.map(o => o.en);
  }
  return hits.length && hits.length <= 3 ? hits : null;
}
let searchTimer = 0;
$("#search").oninput = e => { state.search = e.target.value; clearTimeout(searchTimer); searchTimer = setTimeout(renderSearch, 80); };
$("#search").onkeydown = e => {
  if (e.key === "Escape" && e.target.value) { e.preventDefault(); e.target.value = ""; state.search = ""; renderSearch(); }
  if (e.key === "Enter") { const first = $("#searchList .dish .nm"); if (first) first.click(); }
};
$("#searchFilter").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  state.searchFilter = b.dataset.f; setOn($("#searchFilter"), x => x.dataset.f === state.searchFilter); renderSearch();
};
$("#searchBook").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  state.searchBook = b.dataset.b; setOn($("#searchBook"), x => x.dataset.b === state.searchBook); renderSearch();
};
$("#searchSort").onchange = e => { state.searchSort = e.target.value; localStorage.setItem("searchSort", state.searchSort); renderSearch(); };
let searchFound = [];
function renderSearch() {
  if (state.tab !== "search" || !lastResult) return;
  const q = state.search.trim(), ing = ingredientFor(q);
  let uses = null;
  if (ing) {
    const ps = ing.map(en => usesCache.get(en));
    ing.forEach((en, i) => { if (!ps[i] || !ps[i].done) fetchUses(en).then(r => { usesCache.get(en).done = r; renderSearch(); }).catch(() => {}); });
    if (ps.every(p => p && p.done)) {
      const all = ps.flatMap(p => p.done);
      if (all.length) uses = all;
    }
  }
  const ff = {"": () => true, can: canCook, almost: almostCook, blocked: d => !!d.blocked}[state.searchFilter] || (() => true);
  // рецепты, которых ещё нет в игре, — только в «закрытых»
  const pool = lastResult.all.filter(d => kitchenOk(d) && ff(d) && bookOk(state.searchBook, d) && (state.searchFilter === "blocked" || d.released !== false));
  let found;
  const plaque = $("#ingPlaque");
  if (uses) {
    const set = new Set(uses.map(u => u.name)), exact = new Set(uses.filter(u => u.exact).map(u => u.name));
    found = sortDishes(pool.filter(d => set.has(d.name)), state.searchSort).sort((a, b) => exact.has(b.name) - exact.has(a.name));
    plaque.innerHTML = `${esc(t("ing_plaque", {x: ing.map(label).join(t("list_sep")), n: found.length}))} <button class="x" data-ingoff aria-label="${esc(t("ing_off"))}" title="${esc(t("ing_off"))}">×</button>`;
  } else if (q) {
    found = searchAll(pool, prepQuery(q)).found.sort((a, b) => b._s - a._s || cmp(dname(a), dname(b)));
  } else found = sortDishes(pool, state.searchSort);
  plaque.classList.toggle("hidden", !uses);
  const nf = [state.kitchen, state.searchFilter, state.searchBook, state.searchSort !== "name"].filter(Boolean).length;
  $("#searchFCount").textContent = nf ? `(${nf})` : "";
  searchFound = found;
  const total = lastResult.all.filter(d => d.released !== false).length;
  $("#searchNote").innerHTML = esc(t("found_of", {n: found.length, total}))
    + (state.kitchen ? ` · ${esc(t("kitchen_l"))} ${esc(kitchenName(state.kitchen))} <button class="x" data-kclear aria-label="${esc(t("filter_off"))}">×</button>` : "");
  $("#markAll").classList.toggle("hidden", !found.length || found.every(inBook));
  $("#searchList").innerHTML = found.map(d => `<div class="dish q-${d.quality}" data-i="${d._i}">${dishHead(d)}
    <div class="status slots">${esc(d.slots.join(" + "))}</div>
    ${statusLine(d)}${learnBox(d)}</div>`).join("") || `<div class="empty">${esc(t("nothing_found"))}${
      state.searchFilter || state.searchBook || state.kitchen ? ` <button class="sm" data-sreset>${esc(t("reset_filters"))}</button>` : ""}</div>`;
}
$("#markAll").onclick = () => {
  const prev = new Set(state.learned), prevNo = new Set(state.notInBook);
  searchFound.forEach(d => { state.learned.add(d.name); state.notInBook.delete(d.name); });
  saveBook(); render();
  toast(t("marked_all", {n: searchFound.length}), () => { state.learned = prev; state.notInBook = prevNo; saveBook(); render(); });
};
document.addEventListener("click", e => {
  if (e.target.closest("[data-ingoff]")) { state.ingOff = normQ(state.search); state.ingPin = null; renderSearch(); }
  if (e.target.closest("[data-kclear]")) setKitchen("");
  if (e.target.closest("[data-bookall]")) setBookFilter("");
  if (e.target.closest("[data-set-level]")) { switchTab("settings"); $("#level").focus(); }
  if (e.target.closest("[data-sreset]")) {
    state.searchFilter = state.searchBook = ""; setOn($("#searchFilter"), b => !b.dataset.f); setOn($("#searchBook"), b => !b.dataset.b); setKitchen("");
  }
});
// поиск рецептов по ингредиенту из окна каталога
function searchIngredient(en, text) {
  state.search = text; state.ingOff = ""; state.ingPin = {q: normQ(text), en};
  $("#search").value = text;
  if ($("#dlg").open) $("#dlg").close();
  switchTab("search");
}

// ---- готовка и журнал
async function cookDish(d, n = 1) {
  n = Math.max(1, Math.min(n || 1, d.times || 1));
  let picks = d.picks.map(p => p.name), done = 1;
  if (n > 1) {
    try { const r = await api("/dish_batch", {inventory: inventory(), name: d.name, n}); picks = r.picks; done = r.done; }
    catch (e) { toast(errText(e)); return null; }
    if (!done) return null;
  }
  const id = pushHistory({k: "dish", name: d.name, n: done}, picks);
  recalc();
  toast(t("cooked_toast", {x: dname(d) + (done > 1 ? ` ×${done}` : "")}), () => undoHistory(id));
  return id;
}
$("#cooked").onclick = e => { const b = e.target.closest("[data-hid]"); if (b) undoHistory(+b.dataset.hid); };
$("#undoCook").onclick = () => { const e = todayHist().at(-1); if (e) undoHistory(e.id); };

// ---- окно блюда
function openDialog(html, focusSel) {
  $("#dlgBody").innerHTML = html;
  $("#dlgClose").onclick = () => $("#dlg").close();
  if (!$("#dlg").open) { $("#dlg").showModal(); history.pushState({dlg: 1}, "", location.hash); }
  const f = (focusSel && $(focusSel)) || $("#dlgTitle");
  f.focus();
}
const dlgHead = (img, cls, title, sub) => `<div class="dlg-head ${cls}">${img}
  <div><h2 class="nm" id="dlgTitle" tabindex="-1">${esc(title)}</h2>${sub ? `<div class="empty">${esc(sub)}</div>` : ""}</div>
  <button id="dlgClose" title="${esc(t("close"))}" aria-label="${esc(t("close"))}">✕</button></div>`;
function openDish(d) {
  const rows = [dlgHead(dishImg(d), "q-" + d.quality, dname(d), d.loc && d.loc !== d.name ? d.name : "")];
  const meta = [d.category && t("dlg_cat", {x: d.category}), d.kitchen, d.level ? t("dlg_level", {n: d.level}) : "",
    d.strength ? t("dlg_strength", {n: d.strength}) : "", d.quality_loc && t("dlg_quality", {x: d.quality_loc})].filter(Boolean);
  rows.push(`<p>${esc(meta.join(" · "))}${d.effect ? `<br>${esc(t("effect"))} <b>${esc(d.effect)}</b>` : ""}</p>`);
  if (d.blocked) rows.push(`<div class="blockmsg">${esc(t("unavailable", {x: d.blocked}))}</div>`);
  rows.push(learnBox(d));
  rows.push(`<div class="src"><h3>${esc(t("h.source"))}</h3><p>${esc(d.source)}</p></div>`);
  rows.push(`<div><h3>${esc(t("h.ingredients"))}</h3><ul>${d.slots.map(x => `<li>${esc(x)}</li>`).join("")}</ul></div>`);
  if (d.freestyle) rows.push(`<p>${esc(t("freestyle_dish"))}</p>`);
  else if (d.picks) rows.push(`<div><h3>${esc(t("h.take"))}</h3><div class="chips">${picksHtml(d.picks, true)}</div><p class="empty"><small>${esc(t("edit_hint"))}</small></p></div>
    <div class="cookrow">${d.times > 1 ? `<input type="number" class="qty" id="dlgQty" min="1" max="${d.times}" value="1" aria-label="${esc(t("qty_aria"))}">` : ""}
      <button class="primary" id="dlgCook">${esc(t("done_btn"))}</button> <span class="empty">${esc(t("enough_for", {n: d.times}))}</span></div>`);
  else rows.push(`<p class="status warn">${esc(t("missing_long", {x: list(d.missing)}) + (d.hidden_slots ? t("unknown_ing") : ""))}</p>`);
  if (d.description) rows.push(`<p class="desc">${esc(d.description)}</p>`);
  openDialog(rows.join(""), "#dlgCook");
  if (d.picks && !d.freestyle) $("#dlgCook").onclick = () => { $("#dlg").close(); cookDish(d, $("#dlgQty") ? +$("#dlgQty").value : 1); };
}
$("#dlg").addEventListener("click", e => { if (e.target === $("#dlg")) $("#dlg").close(); });
// закрыли крестиком/Esc — убираем запись окна из истории («Назад» должна вести на прошлую вкладку)
$("#dlg").addEventListener("close", () => { if (history.state && history.state.dlg) { dlgBack = true; history.back(); } });
document.body.addEventListener("click", e => {
  const bk = e.target.closest("[data-book] button");
  if (bk) {
    const name = bk.closest("[data-book]").dataset.book, v = bk.dataset.v;
    const cur = state.learned.has(name) ? "have" : state.notInBook.has(name) ? "missing" : null;
    setBook(name, cur === v ? null : v);
    if ($("#dlg").open && bk.closest("dialog")) { const d = lastResult.all.find(x => x.name === name); if (d) openDish(d); }
    e.stopPropagation(); return;
  }
  const ing = e.target.closest(".ing[data-edit]");
  if (ing) { e.stopPropagation(); openQty(ing.dataset.edit); return; }
  if (!lastResult || e.target.closest("dialog")) return;
  const cookBtn = e.target.closest("[data-cook]");
  if (cookBtn) {
    const q = cookBtn.parentElement.querySelector(".qty");
    cookBtn.disabled = true;
    cookDish(lastResult.all[+cookBtn.dataset.cook], q ? +q.value : 1); return;
  }
  if (e.target.closest(".qty, button:not(.nm), a, input, select, label")) return;
  const card = e.target.closest(".dish[data-i]");
  if (card) openDish(lastResult.all[+card.dataset.i]);
});
$("#skipLink").onclick = e => {
  e.preventDefault();
  if (state.tab !== "cook") switchTab("cook");
  const first = $("#can .dish .nm");
  (first || $("#can")).focus();
  (first || $("#can")).scrollIntoView({block: "center"});
};
document.addEventListener("keydown", e => {
  if (e.key !== "/" || e.ctrlKey || e.metaKey || (e.target.closest && e.target.closest("input, select, textarea")) || document.querySelector("dialog[open]")) return;
  const inp = state.tab === "catalog" ? $("#catSearch") : state.tab === "search" ? $("#search") : null;
  if (inp) { e.preventDefault(); inp.focus(); inp.select(); }
});

// соседи: ⚙ и карточка первого запуска; EN-имя рядом с переводом — только в RU (в остальных языках — в подсказке)
async function loadNeighbors() {
  let list;
  try { list = await request(`/neighbors?lang=${LANG}`); } catch (e) {
    failBox($("#nbrs"), e, loadNeighbors); failBox($("#obNbrs"), e, loadNeighbors);
    return;
  }
  nbList = list;
  list.forEach(n => { nbNames[n.name] = n.loc; });
  $("#nbrs").innerHTML = list.map(n => `<label${LANG !== "ru" && n.loc && n.loc !== n.name ? ` title="${esc(n.name)}"` : ""}><input type="checkbox" data-n="${esc(n.name)}"
    ${state.missingNeighbors.includes(n.name) ? "" : "checked"}> ${esc(n.loc || n.name)}
    ${LANG === "ru" && n.loc && n.loc !== n.name ? `<span class="empty" style="font-size:12px">${esc(n.name)}</span>` : ""}</label>`).join("");
  renderSetup(); renderCooked();
}

// нижняя панель вкладок на телефоне: подпись, которая не влезает в кнопку, чуть уменьшается (не меньше 85%)
function fitTabs() {
  $$("#tabs [role=tab] span").forEach(s => { s.style.fontSize = ""; });
  if (!matchMedia("(max-width: 700px)").matches) return;
  $$("#tabs [role=tab] span").forEach(s => {
    if (!s.getClientRects().length || s.clientWidth < 5 || s.scrollWidth <= s.clientWidth) return;
    const px = parseFloat(getComputedStyle(s).fontSize), min = px * 0.85;
    let f = Math.max(min, Math.floor(px * s.clientWidth / s.scrollWidth * 10) / 10);
    s.style.fontSize = f + "px";
    while (s.scrollWidth > s.clientWidth && f > min) { f -= 0.2; s.style.fontSize = f + "px"; }
  });
}

// ---- запуск
const cap = s => s.charAt(0).toLocaleUpperCase(LOCALE) + s.slice(1);
async function checkUpdate() {
  const on = localStorage.getItem("updCheck") !== "0";
  let v;
  try { v = await (await fetch("/version" + (on ? "?check=1" : ""))).json(); } catch { return; }
  const st = [t("upd_ver", {v: v.local || "?"})];
  if (on) st.push(v.latest == null ? t("upd_fail") : v.newer ? t("upd_new", {v: v.latest}) : t("upd_latest"));
  $("#updState").textContent = st.join(" · ") + ".";
  const bar = $("#updBar");
  if (!on || !v.newer || localStorage.getItem("updHide") === v.latest) { bar.classList.add("hidden"); return; }
  bar.innerHTML = `<span>${esc(cap(t("upd_new", {v: v.latest})))}</span> <a href="${esc(v.url)}" target="_blank" rel="noopener">${esc(t(v.git ? "upd_get_git" : "upd_get"))}</a> <button type="button">${esc(t("upd_hide"))}</button>`;
  bar.querySelector("button").onclick = () => { localStorage.setItem("updHide", v.latest); bar.classList.add("hidden"); };
  bar.classList.remove("hidden");
}

function boot() {
  applyI18n();
  document.title = t("title");
  if (COARSE) document.body.classList.add("coarse");
  // высота липкой шапки — для липкого поиска каталога
  new ResizeObserver(() => {
    const h = $("header");
    document.documentElement.style.setProperty("--hdr", getComputedStyle(h).position === "sticky" ? h.offsetHeight + "px" : "0px");
  }).observe($("header"));
  fitTabs(); addEventListener("resize", fitTabs);
  if (document.fonts) document.fonts.ready.then(fitTabs);
  $$(".langs").forEach(s => { s.innerHTML = Object.entries(LANG_NAMES).map(([k, v]) => `<option value="${k}" lang="${k}">${esc(v)}</option>`).join(""); s.value = LANG; });
  $$(".langs").forEach(s => { s.onchange = e => { localStorage.setItem("lang", e.target.value); location.reload(); }; });
  fillSelect($("#level"), 1, 10, true); fillSelect($("#obLevel"), 1, 10, "pick");
  fillSelect($("#farmLevel"), 1, 13, false); fillSelect($("#obFarm"), 1, 13, false);
  $("#level").onchange = e => setLevel(e.target.value);
  $("#farmLevel").onchange = e => setFarm(e.target.value);
  $("#lvlChip").onclick = () => { switchTab("settings"); $("#level").focus(); };
  $("#obNbrs").onclick = e => { const b = e.target.closest("button"); if (b) { b.classList.toggle("on"); b.setAttribute("aria-pressed", b.classList.contains("on")); obReset(); } };
  $("#obAll").onclick = () => { setOn($("#obNbrs"), () => true); obReset(); };
  $("#obNone").onclick = () => { setOn($("#obNbrs"), () => false); obReset(); };
  $("#obLevel").onchange = obReset;
  $("#clearHist").onclick = clearHistory;
  $("#updCheck").checked = localStorage.getItem("updCheck") !== "0";
  $("#updCheck").onchange = e => { localStorage.setItem("updCheck", e.target.checked ? "1" : "0"); checkUpdate(); };
  checkUpdate();
  $("#searchFilters").open = matchMedia("(min-width: 701px)").matches;
  $("#obDone").onclick = () => finishSetup(true);
  $("#obSkip").onclick = () => finishSetup(false);
  $("#setupAgain").onclick = () => { state.setupDone = false; localStorage.removeItem("setupDone"); renderSetup(); switchTab("cook"); $("#setupCard").scrollIntoView(); };
  renderLevel(); renderKitchens(); renderSetup();
  setOn($("#bookFilter"), b => b.dataset.b === state.bookFilter);
  setOn($("#searchFilter"), b => b.dataset.f === ""); setOn($("#searchBook"), b => b.dataset.b === "");
  setOn($("#triFilter"), b => b.dataset.f === "");
  $("#sortBy").value = state.sortBy; $("#searchSort").value = state.searchSort;
  if (COARSE) {
    $("#drop .drop-big").innerHTML = `<b>${esc(t("drop_touch"))}</b><br><button type="button" class="pick primary">${esc(t("pick_files"))}</button>`;
    $("#drop .drop-line > span").textContent = t("drop_touch");
  }
  initCompost();
  pingTimer = setInterval(ping, 60000);
  $("#offRetry").onclick = ping;
  const allReady = request(`/names?all=1&lang=${LANG}`).then(list => {
    allNames = list;
    list.forEach(x => {
      nameInfo.set(x.name, x);
      for (const k of [labelOf(x), x.name, x.loc]) if (k) { if (!nameByLabel.has(normQ(k))) nameByLabel.set(normQ(k), x.name); nameByLabel.set(k.toLowerCase(), x.name); }
    });
    $("#allnames").innerHTML = list.map(x => `<option value="${esc(labelOf(x))}">`).join("");
  });
  Promise.all([allReady, restore()]).then(() => {
    document.querySelectorAll("[data-quick]").forEach(b => { b.textContent = label(b.dataset.quick); });
    recalc();
  }, e => { failBox($("#can"), e, () => location.reload()); });
  loadNeighbors();
  $("#nbrs").onchange = () => setMissing($$("#nbrs input").filter(i => !i.checked).map(i => i.dataset.n));
  renderShots();
  switchTab(readHash() || "cook", {push: false});
}
