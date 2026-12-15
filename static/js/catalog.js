// petit-helper: каталог всех вещей игры — поиск с ранжированием, фильтры с живыми счётчиками, состояние в адресе (#catalog?…).
"use strict";
let CAT = null, catShown = 120, catLoading = null;
const CAT_DEFAULT = {q: "", kind: "", gift: "", nb: "", mode: "", fit: "", slot: "", wear: "", src: "", price: "", season: "", time: "",
                     cook: false, trade: false, mine: false, sort: ""};
const catState = {...CAT_DEFAULT};
const CLOTH_KEYS = ["fit", "slot", "wear"], CRE_KEYS = ["season", "time"];

function catHashParams() {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(catState)) if (v && v !== CAT_DEFAULT[k]) p.set(k, v === true ? "1" : v);
  const s = p.toString();
  return s ? "?" + s : "";
}
function catFromHash(qs) {
  const p = new URLSearchParams(qs);
  for (const k of Object.keys(CAT_DEFAULT)) {
    const v = p.get(k);
    catState[k] = typeof CAT_DEFAULT[k] === "boolean" ? v === "1" : (v || "");
  }
}
const kindName = x => CAT.meta.kinds[x.kind || x]?.name || "";
const catKey = x => x.kind === "clothing" ? `cloth:${x.id}` : x.en;
function catHave() {
  const m = new Map();
  for (const [n, c] of Object.entries(inventory())) m.set(n, c);
  return m;
}
const reactSfx = () => t("react_also");
const cleanNb = n => { const s = reactSfx(); return s && n.endsWith(s) ? n.slice(0, -s.length) : n; };

async function loadCatalog() {
  if (CAT) { renderCatalog(); return; }
  if (!catLoading) catLoading = request(`/catalog?lang=${LANG}`).then(c => { CAT = c; indexCatalog(); buildCatControls(); })
    .finally(() => { catLoading = null; });
  try { await catLoading; } catch (e) { failBox($("#catList"), e, loadCatalog); return; }
  syncCatControls(); renderCatalog();
}
function indexCatalog() {
  const names = {};
  CAT.byId = new Map();
  CAT.items.forEach((x, i) => {
    x._i = i;
    CAT.byId.set(x.id, x);
    const w = x.where || {};
    indexFields(x, [x.name || x.en, x.en], [x.sub, x.slot, kindName(x), x.tags_en, x.twin ? t("own_twin") : ""],
      [...(x.get || []), ...(x.shop || []).map(s => s.shop), w.area, w.region, w.time, w.weather, w.season,
       ...((x.diy && x.diy.mats) || []).map(m => m.name)]);
    const r = x.react || (x.twin && x.twin.react) || {};
    x._love = (r.love || []).map(cleanNb); x._like = (r.like || []).map(cleanNb);
    x._giftOk = !!((x.gift && x.gift.ok) || (x.twin && x.twin.gift && x.twin.gift.ok));
    const shops = [...(x.shop || []), ...((x.twin && x.twin.shop) || [])];
    x._srcs = new Set([...(x.srcs || []), ...shops.map(s => "shop:" + s.k)]);
    const coin = shops.filter(s => s.ci === CAT.meta.coin).map(s => s.price);
    x._buy = coin.length ? Math.min(...coin) : null;
    x._buyAny = shops.length ? shops.reduce((a, s) => (!a || s.price < a.price ? s : a), null) : null;
    x._junk = x.kind === "other";
    names[x._n] = (names[x._n] || 0) + 1;
  });
  CAT.items.forEach(x => { x._dup = names[x._n] > 1; });
  CAT.nbs = [...new Set(CAT.items.flatMap(x => [...x._love, ...x._like]))].sort(cmp);
  CAT.slots = {};
  CAT.items.forEach(x => { if (x.slot) CAT.slots[x.slot] = (CAT.slots[x.slot] || 0) + 1; });
}
// цена покупки для фильтра «цена до»: в выбранном магазине — в его валюте, иначе — в монетках
function priceFor(x, src) {
  if (src && src.startsWith("shop:")) {
    const k = src.slice(5), p = [...(x.shop || []), ...((x.twin && x.twin.shop) || [])].filter(s => s.k === k).map(s => s.price);
    return p.length ? Math.min(...p) : null;
  }
  return x._buy;
}
function buildCatControls() {
  const m = CAT.meta;
  $("#catSrc").innerHTML = `<option value="">${esc(t("any"))}</option>` + Object.entries(m.srcs).map(([k, v]) => `<option value="${esc(k)}">${esc(v.name)} (${v.count})</option>`).join("");
  $("#catNb").innerHTML = `<option value="">—</option>` + CAT.nbs.map(n => `<option>${esc(n)}</option>`).join("")
    + (m.nb_nodata || []).filter(n => !CAT.nbs.includes(n)).map(n => `<option disabled>${esc(t("nb_nodata", {x: n}))}</option>`).join("");
  const fits = [...new Set(CAT.items.flatMap(x => (x.nb && x.nb.who) || []))].sort(cmp);
  $("#catFit").innerHTML = `<option value="">—</option>` + fits.map(n => `<option>${esc(n)}</option>`).join("");
  $("#catSlot").innerHTML = `<option value="">${esc(t("any"))}</option>` + Object.entries(CAT.slots).sort((a, b) => b[1] - a[1])
    .map(([sl, n]) => `<option value="${esc(sl)}">${esc(sl)} (${n})</option>`).join("");
  $("#catWhen").innerHTML = `<span class="grp-l">${esc(t("w.season"))}</span>` + Object.entries(m.seasons).map(([k, v]) => `<button data-season="${esc(k)}">${esc(v)}</button>`).join("")
    + `<span class="grp-l">${esc(t("w.time"))}</span>` + Object.entries(m.times).map(([k, v]) => `<button data-time="${k}">${esc(v)}</button>`).join("");
  $("#catFilters").open = matchMedia("(min-width: 701px)").matches;
}
// значения фильтров — названия на языке интерфейса; неподходящие (после смены языка) сбрасываются
function syncCatControls() {
  if (!CAT) return;
  $("#catSearch").value = catState.q;
  for (const [id, k] of [["#catSrc", "src"], ["#catGift", "gift"], ["#catNb", "nb"], ["#catSlot", "slot"], ["#catFit", "fit"], ["#catWear", "wear"], ["#catSort", "sort"]]) {
    $(id).value = catState[k];
    if ($(id).value !== catState[k]) { catState[k] = ""; $(id).value = ""; }
  }
  $("#catPrice").value = catState.price;
  for (const [id, k] of [["#catCook", "cook"], ["#catTrade", "trade"], ["#catMine", "mine"]]) $(id).checked = catState[k];
  setOn($("#catNbMode"), b => b.dataset.m === catState.mode);
  setOn($("#catWhen"), b => (b.dataset.season && b.dataset.season === catState.season) || (b.dataset.time && b.dataset.time === catState.time));
}
function catChanged() { catShown = 120; renderCatalog(); }
let catTimer = 0;
$("#catSearch").oninput = () => { clearTimeout(catTimer); catTimer = setTimeout(() => { catState.q = $("#catSearch").value; catChanged(); }, 120); };
$("#catSearch").onkeydown = e => {
  if (e.key === "Escape" && e.target.value) { e.preventDefault(); e.target.value = ""; catState.q = ""; catChanged(); }
  if (e.key === "Enter") { clearTimeout(catTimer); catState.q = e.target.value; renderCatalog(); const c = $("#catList [data-cat]"); if (c) openCatItem(CAT.items[+c.dataset.cat]); }
};
for (const [id, k] of [["#catSrc", "src"], ["#catGift", "gift"], ["#catNb", "nb"], ["#catSlot", "slot"], ["#catFit", "fit"], ["#catWear", "wear"], ["#catSort", "sort"]])
  $(id).onchange = () => {
    catState[k] = $(id).value;
    if (CLOTH_KEYS.includes(k) && catState[k] && catState.kind !== "clothing") catState.kind = "clothing";
    catChanged();
  };
$("#catPrice").oninput = () => { clearTimeout(catTimer); catTimer = setTimeout(() => { catState.price = $("#catPrice").value; catChanged(); }, 250); };
for (const [id, k] of [["#catCook", "cook"], ["#catTrade", "trade"], ["#catMine", "mine"]]) $(id).onchange = () => { catState[k] = $(id).checked; catChanged(); };
$("#catNbMode").onclick = e => { const b = e.target.closest("button"); if (!b) return; catState.mode = b.dataset.m; syncCatControls(); catChanged(); };
$("#catWhen").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.season) catState.season = catState.season === b.dataset.season ? "" : b.dataset.season;
  if (b.dataset.time) catState.time = catState.time === b.dataset.time ? "" : b.dataset.time;
  catState.kind = "creature"; syncCatControls(); catChanged();
};
function setCatKind(k) {
  catState.kind = k;
  if (k && k !== "clothing") CLOTH_KEYS.forEach(x => { catState[x] = ""; });
  if (k !== "creature") CRE_KEYS.forEach(x => { catState[x] = ""; });
  syncCatControls(); catChanged();
}
$("#catKinds").onclick = e => { const b = e.target.closest("button"); if (b) setCatKind(b.dataset.k); };
$("#catKinds").addEventListener("keydown", e => {
  const bs = $$("#catKinds button"), i = bs.indexOf(document.activeElement);
  const j = {ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: bs.length - 1}[e.key];
  if (i < 0 || j === undefined) return;
  e.preventDefault();
  const b = bs[(j + bs.length) % bs.length];
  b.focus(); setCatKind(b.dataset.k);
});
$("#catSkip").onclick = e => {
  e.preventDefault();
  const c = $("#catList .cn") || $("#catList");
  c.focus(); c.scrollIntoView({block: "center"});
};
function clearCat(k) {
  if (k === "*") Object.assign(catState, CAT_DEFAULT);
  else if (k === "nb") { catState.nb = ""; catState.mode = ""; }
  else catState[k] = CAT_DEFAULT[k];
  syncCatControls(); catChanged();
}
document.addEventListener("click", e => { const b = e.target.closest("[data-catclear]"); if (b) clearCat(b.dataset.catclear); });
$("#catMore").onclick = () => { catShown += 240; renderCatalog(); };
$("#catTop").onclick = () => { window.scrollTo({top: 0}); $("#catSearch").focus({preventScroll: true}); };
const catMoreObs = new IntersectionObserver(es => {
  if (es.some(x => x.isIntersecting) && state.tab === "catalog" && !$("#catMore").classList.contains("hidden")) { catShown += 240; renderCatalog(); }
}, {rootMargin: "600px"});
catMoreObs.observe($("#catMore"));
window.addEventListener("scroll", () => { $("#catTop").classList.toggle("hidden", state.tab !== "catalog" || scrollY < 1500); }, {passive: true});

// фильтры: проверка, подпись для строки активных фильтров
const wearOk = (x, w) => x.kind === "clothing" && ({any: !!x.nb, twin: !!x.nb && !x.nb.own, own: !!(x.nb && x.nb.own), none: !x.nb})[w];
const CF = [
  {k: "src", test: (x, s) => x._srcs.has(s.src), label: s => (CAT.meta.srcs[s.src] || {}).name || s.src},
  {k: "price", on: s => +s.price > 0, test: (x, s) => { const p = priceFor(x, s.src); return p != null && p <= +s.price; }, label: s => t("chip_price", {n: s.price})},
  {k: "gift", test: (x, s) => (s.gift === "ok") === x._giftOk, label: s => t(s.gift === "ok" ? "gift_ok_f" : "gift_no_f")},
  {k: "nb", test: (x, s) => { const l = x._love.includes(s.nb), k = x._like.includes(s.nb); return s.mode === "love" ? l : s.mode === "like" ? k : l || k; },
   label: s => t(s.mode === "love" ? "chip_love" : s.mode === "like" ? "chip_like" : "chip_react", {x: s.nb})},
  {k: "slot", test: (x, s) => x.slot === s.slot, label: s => s.slot},
  {k: "fit", test: (x, s) => !!(x.nb && x.nb.who.includes(s.fit)), label: s => t("chip_fit", {x: s.fit})},
  {k: "wear", test: (x, s) => wearOk(x, s.wear), label: s => $(`#catWear option[value="${s.wear}"]`).textContent},
  {k: "season", test: (x, s) => !!x.ws && (x.ws.includes(s.season) || x.ws.includes("AllSeason")), label: s => CAT.meta.seasons[s.season] || s.season},
  {k: "time", test: (x, s) => !!x.wt && (x.wt === s.time || x.wt === "all"), label: s => CAT.meta.times[s.time] || s.time},
  {k: "cook", test: x => !!x.cook, label: () => t("cat_cook")},
  {k: "trade", test: x => !!(x.trade_in && x.trade_in.ok), label: () => t("cat_trade")},
  {k: "mine", test: (x, s, have) => !!have.get(catKey(x)), label: () => t("cat_mine")},
];
CF.forEach(f => { f.on = f.on || (s => !!s[f.k]); });
const reactOrder = (x, nb) => x._love.includes(nb) ? 0 : x._like.includes(nb) ? 1 : 2;
function catSorter(s, hasQ) {
  const nm = (a, b) => (a._junk - b._junk) || cmp(a._n, b._n);
  const sort = s.sort || (hasQ ? "rel" : "name");
  const by = {
    rel: (a, b) => b._s - a._s || nm(a, b),
    name: nm,
    buy: (a, b) => ((a._buy ?? 1e12) - (b._buy ?? 1e12)) || ((a._buyAny ? a._buyAny.price : 1e12) - (b._buyAny ? b._buyAny.price : 1e12)) || nm(a, b),
    sell: (a, b) => (b.sell || 0) - (a.sell || 0) || nm(a, b),
    rank: (a, b) => (b.rank || 0) - (a.rank || 0) || nm(a, b),
  }[sort] || nm;
  return s.nb ? (a, b) => reactOrder(a, s.nb) - reactOrder(b, s.nb) || by(a, b) : by;
}
// подсказки по запросу: сосед, магазин, слот одежды, вид вещей → чип, который ставит фильтр
function queryHints(qs, test) {
  if (!qs) return [];
  const out = [], seen = new Set(), ws = qs.words.flatMap(a => [a.w, ...a.syn.map(b => b.w)]);
  // письменности без пробелов: точное имя («靴») или часть из 2+ знаков («缇卡», «鞋子», «家具»)
  const hit = name => {
    const n = normQ(name), nw = words(n);
    return ws.some(w => n === w || (NOSPACE.test(w) ? w.length >= 2 && n.includes(w)
      : w.length >= 3 && nw.some(x => x.startsWith(w) && w.length >= Math.min(4, x.length))));
  };
  const count = f => CAT.items.reduce((a, x) => a + (f(x) ? 1 : 0), 0);
  const nbs = new Map(CAT.nbs.map(n => [n, n]));
  Object.entries(nbNames).forEach(([en, loc]) => { if (nbs.has(loc)) nbs.set(en, loc); });
  for (const [k, loc] of nbs) if (hit(k) && !seen.has(loc)) {
    seen.add(loc);
    out.push({text: t("hint_nb", {x: loc, n: count(x => x._love.includes(loc) || x._like.includes(loc))}), set: {nb: loc, mode: ""}});
  }
  for (const [k, v] of Object.entries(CAT.meta.srcs)) if (k.startsWith("shop:") && hit(v.name)) out.push({text: t("hint_shop", {x: v.name, n: v.count}), set: {src: k}});
  for (const [sl, n] of Object.entries(CAT.slots)) if (hit(sl)) out.push({text: t("hint_slot", {x: sl, n}), set: {slot: sl, kind: "clothing"}});
  for (const [k, v] of Object.entries(CAT.meta.kinds)) if (hit(v.name)) out.push({text: t("hint_kind", {x: v.name, n: v.count}), set: {kind: k}});
  return out.slice(0, 5);
}
let catHintSets = [];
$("#catHints").onclick = e => {
  const b = e.target.closest("[data-hint]"); if (!b) return;
  Object.assign(catState, catHintSets[+b.dataset.hint], {q: ""});
  syncCatControls(); catChanged();
};

function renderCatalog() {
  if (!CAT) return;
  const s = catState, have = catHave();
  const qs = prepQuery(s.q);
  const active = CF.filter(f => f.on(s));
  let base = CAT.items, typo = null;
  if (qs) {
    const r = searchAll(CAT.items, qs);
    base = r.found; typo = r.typo;
    // «Карта идей: …», «Рецепт: …» — ниже самого предмета с тем же словом
    base.forEach(x => { if (!x._junk) x._s += 1; if (x.kind === "learn") x._s -= 5; });
  }
  const pass = (x, skip) => active.every(f => f === skip || f.test(x, s, have));
  const counts = {}, found = [];
  let all = 0;
  for (const x of base) {
    if (!pass(x)) continue;
    counts[x.kind] = (counts[x.kind] || 0) + 1; all++;
    if (!s.kind || x.kind === s.kind) found.push(x);
  }
  found.sort(catSorter(s, !!qs));
  const shownTypo = typo && found.length ? typo : null;
  $("#catTypo").classList.toggle("hidden", !shownTypo);
  if (shownTypo) $("#catTypo").textContent = t("typo_note", {a: shownTypo[1], b: shownTypo[0]});
  const hints = queryHints(qs);
  catHintSets = hints.map(h => h.set);
  $("#catHints").classList.toggle("hidden", !hints.length);
  $("#catHints").innerHTML = hints.map((h, i) => `<button data-hint="${i}">${esc(h.text)} →</button>`).join("");
  // виды вещей с числами по текущему запросу и фильтрам (нулевые приглушены)
  // виды — одна остановка Tab (активный чип), переключение стрелками; фокус переживает перерисовку
  const kindFocus = document.activeElement && document.activeElement.closest && document.activeElement.closest("#catKinds");
  $("#catKinds").innerHTML = `<button data-k="">${esc(t("all"))} <small>${num(all)}</small></button>` + Object.entries(CAT.meta.kinds).map(([k, v]) =>
    `<button data-k="${k}" class="${counts[k] ? "" : "zero"}">${esc(v.name)} <small>${num(counts[k] || 0)}</small></button>`).join("");
  setOn($("#catKinds"), b => b.dataset.k === s.kind);
  $$("#catKinds button").forEach(b => { b.tabIndex = b.classList.contains("on") ? 0 : -1; });
  if (kindFocus) $("#catKinds button.on").focus({preventScroll: true});
  // одежда/существа: дополнительные фильтры только там, где они имеют смысл
  $("#main-catalog").classList.toggle("k-cloth", !s.kind || s.kind === "clothing");
  $("#main-catalog").classList.toggle("k-cre", s.kind === "creature");
  $("#catSort option[value=\"\"]").textContent = t(qs ? "sort.rel" : "sort.auto");
  $("#catFCount").textContent = active.length ? `(${active.length})` : "";
  $("#catNote").textContent = t("cat_note", {n: found.length, total: CAT.items.length})
    + (found.length > catShown ? t("cat_shown", {n: Math.min(catShown, found.length)}) : "");
  const chips = active.map(f => `<button data-catclear="${f.k}" aria-label="${esc(t("filter_off_x", {x: f.label(s)}))}">${esc(f.label(s))} ×</button>`);
  if (s.kind) chips.unshift(`<button data-catclear="kind" aria-label="${esc(t("filter_off_x", {x: kindName(s.kind)}))}">${esc(kindName(s.kind))} ×</button>`);
  $("#catActive").classList.toggle("hidden", !chips.length && !s.q);
  $("#catActive").innerHTML = chips.join("") + `<button class="linkbtn" data-catclear="*">${esc(t("reset_all"))}</button>`;
  const nb = s.nb;
  renderCatGift(nb);
  $("#catList").innerHTML = found.slice(0, catShown).map(x => catCard(x, have, nb)).join("") || catEmpty(s, base, active, pass, all);
  $("#catMore").classList.toggle("hidden", found.length <= catShown);
  if (state.tab === "catalog") setHash(false);
}
// при выбранном соседе: сколько блюд для него можно приготовить из инвентаря (данные «Подарков»)
let catGiftReq = null;
function renderCatGift(nb) {
  const box = $("#catGift");
  box.classList.add("hidden");
  if (!nb || !Object.keys(lastInv).length) return;
  if (!giftsData) {
    if (!catGiftReq) catGiftReq = fetchGifts().then(() => { if (state.tab === "catalog" && catState.nb) renderCatGift(catState.nb); }, () => {}).finally(() => { catGiftReq = null; });
    return;
  }
  const g = giftsData.neighbors.find(n => (n.loc || n.name) === nb);
  const n = g ? g.love_cook.length + g.like_cook.length : 0;
  if (!n) return;
  box.innerHTML = `${esc(t("cat_gift_cook", {x: nb, n}))} <button class="sm" data-goto="gifts">${esc(t("tab.gifts"))} →</button>`;
  box.classList.remove("hidden");
}
function priceLine(x) {
  const b = x._buy != null ? `${t("price_buy", {n: x._buy})} 🪙` : x._buyAny ? `${t("price_buy", {n: x._buyAny.price})} ${x._buyAny.cur || ""}` : "";
  const sl = x.sell ? `${t("price_sell_s", {n: x.sell})}${b ? "" : " 🪙"}` : "";
  return [b, sl].filter(Boolean).join(" · ");
}
const nbShort = a => a.length > 2 ? `${list(a.slice(0, 2))} +${a.length - 2}` : list(a);
function catCard(x, have, nb) {
  const n = have.get(catKey(x));
  let react = [];
  if (nb) react = [x._love.includes(nb) ? `❤ ${nb}` : x._like.includes(nb) ? `👍 ${nb}` : ""];
  else react = [x._love.length ? `❤ ${nbShort(x._love)}` : "", x._like.length ? `👍 ${nbShort(x._like)}` : ""];
  const sub = [x._dup ? kindName(x) : "", x.twin ? t("own_twin") : x.sub || kindName(x), x.slot, x.rarity, priceLine(x)];
  // строку «подарить» не показываем у вещей, которые не дарятся и не продаются (аватары, титулы, предметы заданий)
  const gift = x.twin ? (x._giftOk ? t("gift_twin_ok") : t("gift_no_s")) : x.gift && (x.gift.ok || x.sell || x.shop) ? (x.gift.ok ? t("gift_ok_s") : t("gift_no_s")) : "";
  const line2 = [gift, ...react, x.cook ? t("cook_n", {n: x.cook}) : "", x.trade_in && x.trade_in.ok ? `♻ ${x.trade_in.tokens}` : "",
    x.nb ? `🐰 ${x.nb.own ? t("nb_own_s") : t("nb_twin_s")} ${x.nb.sizes.join("/")}` : ""].filter(Boolean).join(" · ");
  const title = [x._love.length ? t("react_love", {x: list(x._love)}) : "", x._like.length ? t("react_like", {x: list(x._like)}) : ""].filter(Boolean).join("\n");
  return `<div class="catcard q${x.rank || 0}" data-cat="${x._i}">
    ${x.icon ? `<img src="/gicon/${encodeURIComponent(x.icon)}?v=${encodeURIComponent(CAT.meta.version)}" alt="" loading="lazy">` : `<span class="noimg"></span>`}
    <div class="ct"><button type="button" class="cn">${esc(x.name || x.en)}</button>${n ? ` <span class="have">${esc(t("have", {n}))}</span>` : ""}
      <div class="sub">${esc(sub.filter(Boolean).join(" · "))}</div>
      ${line2 ? `<div class="sub"${title ? ` title="${esc(title)}"` : ""}>${esc(line2)}</div>` : ""}</div></div>`;
}
// пустой результат: почему и какой фильтр снять
function catEmpty(s, base, active, pass, all) {
  const tips = [];
  if (s.kind && all) tips.push({k: "kind", x: kindName(s.kind), n: all});
  for (const f of active) {
    let n = 0;
    for (const x of base) if ((!s.kind || x.kind === s.kind) && pass(x, f)) n++;
    if (n) tips.push({k: f.k, x: f.label(s), n});
  }
  let why = "";
  if (s.fit && s.slot) why = t("why_fit_slot", {x: s.fit, s: s.slot});
  else if (s.q && !base.length) why = t("why_query", {q: s.q});
  return `<div class="empty catempty">${esc(t("nothing_found"))}${why ? `<br>${esc(why)}` : ""}<div class="chips">${
    tips.map(x => `<button data-catclear="${x.k}">${esc(t("tip_without", {x: x.x, n: x.n}))}</button>`).join("")}
    <button data-catclear="*">${esc(t("reset_all"))}</button></div></div>`;
}
$("#catList").addEventListener("click", e => {
  if (e.target.closest("[data-catclear]")) return;
  const c = e.target.closest("[data-cat]"); if (c) openCatItem(CAT.items[+c.dataset.cat]);
});

// ---- окно вещи
function catLink(o) {
  const x = o && CAT.byId.get(o.id);
  return x ? `<button class="linkbtn" data-catid="${x.id}">${esc(o.name)}</button>` : esc(o ? o.name : "");
}
function openCatItem(x) {
  const row = (title, v) => v ? `<div><h3>${esc(title)}</h3>${v}</div>` : "";
  const li = a => a && a.length ? `<ul>${a.map(v => `<li>${v}</li>`).join("")}</ul>` : "";
  const w = x.where;
  const img = x.icon ? `<img src="/gicon/${encodeURIComponent(x.icon)}?v=${encodeURIComponent(CAT.meta.version)}" alt="">` : `<div class="noimg"></div>`;
  const rows = [dlgHead(img, "q" + (x.rank || 0), x.name || x.en, x.name !== x.en ? x.en : ""),
    `<p>${esc([kindName(x), x.twin ? t("own_twin_long") : x.sub, x.slot, x.rarity && t("dlg_rarity", {x: x.rarity})].filter(Boolean).join(" · "))}</p>`];
  const n = catHave().get(catKey(x)); if (n) rows.push(`<p><b>${esc(t("you_have", {n}))}</b></p>`);
  if (x.astro) rows.push(`<p><button class="sm" data-goastro="${x.astro}">🪐 ${esc(t("ast.where_btn"))}</button></p>`);
  rows.push(row(t("h.get"), li([...(x.get || []).map(esc),
    ...(x.shop || []).map(s => `${esc(s.shop)}: ${esc(num(s.price))} ${esc(s.cur || "")}${s.page ? ` <span class="empty">(${esc(s.page)})</span>` : ""}`),
    x.diy ? esc(t("diy_line", {card: x.diy.card ? t("diy_card", {x: x.diy.card}) : "", mats: ""})) + x.diy.mats.map(m => `${catLink(m)} ×${m.n}`).join(esc(t("list_sep"))) : ""].filter(Boolean))
    || `<p class="empty">${esc(t("not_in_data"))}</p>`));
  if (w) rows.push(row(t("h.where"), `<dl class="where">${[["w.place", [w.area, w.region].filter(Boolean).join(" · ")], ["w.time", w.time], ["w.season", w.season], ["w.weather", w.weather]]
    .filter(r => r[1]).map(([k, v]) => `<dt>${esc(t(k))}</dt><dd>${esc(v)}</dd>`).join("")}</dl>`));
  const links = a => a.map(catLink).join(esc(t("list_sep")));
  if (x.seed || x.plant || x.grows || x.harvest) rows.push(row(t("h.plant"), `<p>${[["seed_l", x.seed], ["plant_l", x.plant], ["grows_l", x.grows], ["harvest_l", x.harvest]]
    .filter(r => r[1]).map(([k, a]) => esc(t(k, {x: "\u0000"})).replace("\u0000", links(a))).join("<br>")}</p>`));
  const nbBtns = (a, mode) => a.map(n => { const c = cleanNb(n); return CAT.nbs.includes(c) ? `<button class="linkbtn" data-nbf="${esc(c)}" data-mode="${mode}">${esc(n)}</button>` : esc(n); }).join(esc(t("list_sep")));
  const reactHtml = r => r ? `<p>${[r.love && r.love.length && esc(t("react_love", {x: "\u0000"})).replace("\u0000", nbBtns(r.love, "love")),
      r.like && r.like.length && esc(t("react_like", {x: "\u0000"})).replace("\u0000", nbBtns(r.like, "like")),
      r.dislike && r.dislike.length && esc(t("react_dislike", {x: list(r.dislike)}))].filter(Boolean).join("<br>")}</p>` : "";
  const unlock = x.nb && x.nb.unlock ? t("counts_unlock") : "";
  if (x.twin) {
    const tw = x.twin;
    rows.push(row(t("h.own"), `<p>${esc(t("own_no_gift"))}</p>`));
    rows.push(row(t("h.twin"), `<p>${tw.price ? esc(t("twin_price", {n: tw.price})) : ""}${esc(t("twin_buy") + unlock)}.</p>
      <p>${tw.gift ? `${tw.gift.ok ? "✓" : "✗"} ${esc(tw.gift.why || "")}` : ""}</p>${reactHtml(tw.react)}`));
  } else if (x.gift) rows.push(row(t("h.gift"), `<p>${x.gift.ok ? "✓" : "✗"} ${esc(x.gift.why || "")}</p>${reactHtml(x.react)}`));
  if (x.trade_in) rows.push(row(t("h.wardrobe"), `<p>${x.trade_in.ok ? "♻" : "✗"} ${esc(x.trade_in.why || "")}</p>`));
  if (x.nb) rows.push(row(x.twin ? t("h.twin_fit") : t("h.wear"), `<p>${x.twin ? "" : `🐰 ${esc(x.nb.own ? t("nb_own_long")
      : t("nb_twin_long", {price: x.nb.price ? t("nb_price", {n: x.nb.price}) : "", unlock}))}<br>`}
      ${esc(t("sizes", {x: list(x.nb.sizes) || "—"}))}${x.nb.who.length ? `<br>${esc(t("fits", {x: list(x.nb.who)}))}` : ""}</p>`));
  const use = [x.diy_uses && esc(t("use_diy", {n: x.diy_uses})),
    x.compost && esc(t("use_compost", {n: x.compost.n, p: x.compost.p, k: x.compost.k})), x.teaches && esc(t("use_teaches", {x: x.teaches}))].filter(Boolean);
  const cookBlock = x.cook ? `<details class="uses" id="catUses"><summary>${esc(t("uses_sum", {n: x.cook}))}</summary><div class="chips" id="catUsesList">${esc(t("cat_loading"))}</div>
    <button class="linkbtn" id="catUsesAll">${esc(t("uses_all"))}</button></details>` : "";
  if (use.length || cookBlock) rows.push(row(t("h.use"), cookBlock + li(use)));
  const price = [x.sell && t("price_sell", {n: x.sell}), x.stars && t("price_stars", {x: x.stars.map((v, i) => `${i + 1}★ ${v}`).join(" · ")}),
    x.greenmarket && t("price_gm", {x: x.greenmarket.join("–")})].filter(Boolean);
  if (price.length) rows.push(row(t("h.price"), `<p>${price.map(esc).join("<br>")}</p>`));
  if (x.desc) rows.push(`<p class="desc">${esc(x.desc)}</p>`);
  openDialog(rows.join(""));
  if (x.cook) {
    $("#catUses").ontoggle = () => { if ($("#catUses").open) fillUses(x); };
    $("#catUsesAll").onclick = () => searchIngredient(x.en, x.name || x.en);
  }
}
async function fillUses(x) {
  const box = $("#catUsesList");
  let uses;
  try { uses = await fetchUses(x.en); } catch (e) { failBox(box, e, () => fillUses(x)); return; }
  if (!box.isConnected) return;
  const byName = new Map((lastResult ? lastResult.all : []).map(d => [d.name, d]));
  box.innerHTML = uses.map(u => {
    const d = byName.get(u.name);
    return d ? `<button class="ing" data-dish="${d._i}">${d.icon ? `<img src="/dish?name=${encodeURIComponent(d.name)}" alt="">` : ""}${esc(dname(d))}${d.level ? ` <small>${esc(t("lvl", {n: d.level}))}</small>` : ""}</button>` : "";
  }).join("") || esc(t("nothing_found"));
}
$("#dlgBody").addEventListener("click", e => {
  const id = e.target.closest("[data-catid]");
  if (id) { const x = CAT.byId.get(+id.dataset.catid); if (x) openCatItem(x); return; }
  const d = e.target.closest("[data-dish]");
  if (d) { openDish(lastResult.all[+d.dataset.dish]); return; }
  const nb = e.target.closest("[data-nbf]");
  if (nb) {
    Object.assign(catState, {nb: nb.dataset.nbf, mode: nb.dataset.mode, q: ""});
    $("#dlg").close(); syncCatControls();
    if (state.tab !== "catalog") switchTab("catalog"); else catChanged();
  }
});
