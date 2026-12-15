// petit-helper: раздел «Овощи» вкладки «Сад» — что посадить сейчас, доход с грядки, грейды и шансы, Сияющие (цвета для
// урожая, общий блок с «Цветами»), раскладки грядок. Данные — /crops (crops.py), механика — research/crops/REPORT.md.
"use strict";

let CR = null, crLoading = null;
const crState = {view: localStorage.getItem("crView") || "now", q: "", color: "", crop: +(localStorage.getItem("crCrop") || 0)};
const crIcon = id => `/gicon/${id}.png?v=${CR ? CR.ver : 1}`;
const crN = v => v == null ? "–" : NUMF.format(v);
const CR_LAYOUTS = ["blocks2", "strips2", "checker", "bed_2x10_blocks2", "bed_2x5_blocks2", "bed_2x10", "bed_2x5", "mono",
  "beacon_strips2", "beacon_2x10"];
const CR_TIER_LEVEL = {alien: 2, giant: 2, king: 7, radiant: 13};

async function loadCrops() {
  if (!CR) {
    if (!crLoading) crLoading = request(`/crops?lang=${LANG}`).then(d => {
      d.bySeed = new Map(d.crops.map(c => [c.seed, c]));
      d.crops.forEach(c => {
        c.tier = Object.fromEntries(c.tiers.map(x => [x.k, x]));
        c.icon = c.tier.normal.item;
        c.text = normQ([c.name, c.seed_name, ...c.tiers.map(x => x.name), ...c.radiant.map(r => r.name)].join(" "));
      });
      d.fast = d.ferts.find(f => f.key === "fast");
      CR = d;
    }).catch(e => { crLoading = null; throw e; });
    try { await crLoading; } catch (e) { failBox($("#crNow"), e, loadCrops); return; }
    renderCrFilters();
  }
  renderCrNow(); renderCropTab();
}

// ---- неделя Гринмаркета (BMarketTimeCfg; время — как в таблице игры)
function crWeek(offset = 0) {
  const d = new Date(), p = x => String(x).padStart(2, "0");
  const now = `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:00`;
  const s = CR.market.schedule, i = s.findIndex(w => w.from <= now && now <= w.to);
  return i < 0 ? null : s[i + offset] || null;
}
const crDay = s => new Intl.DateTimeFormat(LOCALE, {day: "numeric", month: "long", timeZone: "UTC"})
  .format(Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10)));
const crWeekSeeds = w => w ? [...new Set(w.groups.flatMap(g => g.seeds))] : [];
const fastOk = () => state.farmLevel >= (CR.fast ? CR.fast.unlock : 6);
// доход с грядки в день по лучшей раскладке без удобрений (с FastGro — отдельной строкой)
const crValue = c => c.profit.best;
const crLocked = c => c.unlock && state.farmLevel < c.unlock;
function crGrow(c) {
  return c.harvests > 1 ? t("cr.grow2", {a: c.stages, b: c.harvests, c: c.cycle, d: c.cycle_fast || c.cycle}) : t("cr.grow1");
}
function crBadges(c, week) {
  const b = [];
  if (week.includes(c.seed)) b.push(`<span class="crb mk">${esc(t("cr.in_market"))}</span>`);
  else if (!c.market) b.push(`<span class="crb">${esc(t("cr.no_market"))}</span>`);
  if (crLocked(c)) b.push(`<span class="crb lock">${esc(t("cr.locked", {n: c.unlock}))}</span>`);
  return b.join(" ");
}
function crSeedLine(c) {
  if (c.shop) return t(c.shop === "fixed" ? "cr.seed_fixed" : "cr.seed_daily");
  return t("cr.seed_src", {s: c.get.join(", ") || "–"});
}

// ---- фильтры
function renderCrFilters() {
  const crops = CR.crops.slice().sort((a, b) => cmp(a.name, b.name));
  if (!CR.bySeed.has(crState.crop)) crState.crop = (crWeekSeeds(crWeek()).find(s => CR.bySeed.get(s).stages > 1) || 30213);
  $("#crCrop").innerHTML = crops.map(c => `<option value="${c.seed}">${esc(c.name)}</option>`).join("");
  $("#crCrop").value = crState.crop;
  $("#crColors").innerHTML = `<button data-c="">${esc(t("all"))}</button>` + Object.keys(CR.sources)
    .map(k => `<button data-c="${k}"><i class="dot c-${k}" aria-hidden="true"></i>${esc(crColorName(k))}</button>`).join("");
  setOn($("#crColors"), b => b.dataset.c === crState.color);
  setOn($("#crViews"), b => b.dataset.v === crState.view);
}
const crColorName = k => { for (const c of CR.crops) for (const r of c.radiant) for (const x of r.colors) if (x.k === k) return x.name; return k; };
function crSetView(v) {
  crState.view = v; localStorage.setItem("crView", v);
  if (CR) { setOn($("#crViews"), b => b.dataset.v === v); renderCropTab(); }
}
$("#crViews").onclick = e => { const b = e.target.closest("button"); if (b) crSetView(b.dataset.v); };
$("#crColors").onclick = e => { const b = e.target.closest("button"); if (!b) return; crState.color = b.dataset.c; setOn($("#crColors"), x => x === b); renderCropTab(); };
$("#crCrop").onchange = e => { crState.crop = +e.target.value; localStorage.setItem("crCrop", crState.crop); renderCropTab(); };
let crTimer = 0;
$("#crSearch").oninput = e => { crState.q = e.target.value; clearTimeout(crTimer); crTimer = setTimeout(renderCropTab, 80); };

// ---- схема грядки: A, B — культуры (иконки обычного плода), p / s — неубранные Наливная и Удивительная культуры A
function crGrid(id, a, b, cols = 10) {
  const rows = CR.layouts[id];
  const ic = ch => ch === "A" ? a.icon : ch === "B" ? b.icon : ch === "p" ? a.tier.giant.item : ch === "s" ? a.tier.alien.item : 0;
  return `<div class="crgrid" style="--cols:${Math.min(cols, rows[0].length)}" role="img" aria-label="${esc(t("cr.diagram_aria", {a: a.name, b: b.name}))}">${
    rows.map(r => [...r].slice(0, cols).map(ch => ic(ch) ? `<img class="${ch === "p" || ch === "s" ? "bc" : ch === "B" ? "pb" : ""}" src="${crIcon(ic(ch))}" alt="">` : `<i></i>`).join("")).join("")}</div>`;
}
// пара для раскладки: другая культура той же группы роста — из недели рынка, из рюкзака или первая открытая
function crPartner(a, prefer = []) {
  const same = CR.crops.filter(c => c !== a && c.stages === a.stages);
  return prefer.map(s => CR.bySeed.get(s)).find(c => c && same.includes(c)) || same.find(c => !crLocked(c)) || same[0];
}

// ---- что посадить сейчас: семена из рюкзака + неделя Гринмаркета + уровень фермерства
function crHaveSeeds() {
  const inv = lastInv || {};
  return CR.crops.filter(c => inv[c.seed_en] > 0).map(c => ({c, n: inv[c.seed_en]}));
}
function renderCrNow() {
  if (!CR) return;
  const box = $("#crNow"), week = crWeek(), next = crWeek(1), ws = crWeekSeeds(week);
  const have = crHaveSeeds();
  const pool = have.length ? have : ws.map(s => ({c: CR.bySeed.get(s), n: 0}));
  pool.sort((x, y) => (crLocked(x.c) - crLocked(y.c)) || (ws.includes(y.c.seed) - ws.includes(x.c.seed)) || (crValue(y.c) - crValue(x.c)) || cmp(x.c.name, y.c.name));
  const wkLine = (w, key) => w ? `<div class="crweek"><b>${esc(t(key, {d: crDay(w.to)}))}</b> ${crWeekSeeds(w).map(s => CR.bySeed.get(s))
    .map(c => `<span class="crchip"><img src="${crIcon(c.icon)}" alt="">${esc(c.name)}</span>`).join("")}</div>` : "";
  const cards = pool.slice(0, 6).map(({c, n}) => `<div class="crnow${crLocked(c) ? " locked" : ""}">
      <img src="${crIcon(c.seed)}" alt=""><div><b>${esc(c.name)}</b>${n ? ` <span class="have">×${n}</span>` : ""} ${crBadges(c, ws)}
      <div class="flmeta">${esc(crGrow(c))}</div>
      <div class="crv">${esc(t("cr.per_day", {v: crN(crValue(c))}))}</div>
      ${c.cycle_fast && fastOk() ? `<div class="flmeta">${esc(t("cr.with_fast", {v: crN(c.profit.best_fast)}))}</div>` : ""}</div></div>`).join("");
  const top = pool.filter(x => !crLocked(x.c));
  const a = (top[0] || pool[0] || {}).c;
  let pair = "";
  if (a) {
    const b = (top.find(x => x.c !== a && x.c.stages === a.stages) || {}).c || crPartner(a, ws);
    pair = `<div class="crpair">${crGrid("blocks2", a, b, 6)}<div><p>${esc(t("cr.pair", {a: a.name, b: b.name}))}</p>
      ${a.stages > 1 ? `<p class="flmeta">${esc(t("cr.fert_tip", {n: crN(a.layouts.blocks2.fast_per_bag)}))}</p>` : ""}
      ${CR.ferts.map(f => lastInv[f.en] ? `<span class="crchip"><img src="${crIcon(f.id)}" alt="">${esc(f.name)} ×${lastInv[f.en]}</span>` : "").join("")}</div></div>`;
  }
  box.innerHTML = wkLine(week, "cr.market_week") + wkLine(next, "cr.market_next")
    + `<p class="flmeta">${esc(t("cr.market_note", {n: CR.market.sell_limit}))}</p>`
    + `<h3 class="flsp">${esc(t(have.length ? "cr.have_seeds" : "cr.week_best"))}</h3>`
    + (have.length ? "" : `<p class="empty"><small>${esc(t("cr.no_seeds"))}</small></p>`)
    + `<div class="crnows">${cards}</div>` + pair;
}

// ---- доход с грядки
function renderProfit(week) {
  const q = normQ(crState.q);
  const crops = CR.crops.filter(c => !q || c.text.includes(q))
    .sort((a, b) => (crLocked(a) - crLocked(b)) || (crValue(b) - crValue(a)) || (week.includes(b.seed) - week.includes(a.seed)) || cmp(a.name, b.name));
  $("#crNote").textContent = t("fl.shown", {n: crops.length});
  $("#crList").innerHTML = `<div class="flcards">${crops.map(c => `<div class="flcard crcard${crLocked(c) ? " locked" : ""}">
      <div class="crhead"><img src="${crIcon(c.icon)}" alt=""><div><b>${esc(c.name)}</b> ${crBadges(c, week)}<div class="flmeta">${esc(crGrow(c))}</div></div>
        <div class="crbig"><b>${crN(crValue(c))}</b><small>${esc(t("cr.per_day_s"))}</small></div></div>
      <div class="flmeta">${esc([c.cycle_fast ? t("cr.with_fast", {v: crN(c.profit.best_fast)}) : t("cr.no_fast"),
        t("cr.with_quality", {v: crN(c.profit.best_quality)}), t("cr.mono", {v: crN(c.profit.mono)})].join(" · "))}</div>
      <div class="crtiers" aria-label="${esc(t("cr.tiers_aria"))}">${c.tiers.map(x => `<figure title="${esc(x.name)}"><img src="${crIcon(x.item)}" alt="${esc(x.name)}"><figcaption>${x.sell}</figcaption></figure>`).join("")}
        <figure title="${esc(c.radiant.map(r => r.name).join(", "))}"><img class="rad" src="${crIcon(c.radiant[0].item)}" alt="${esc(t("cr.tier.radiant"))}"><figcaption>${Math.min(...c.radiant.map(r => r.sell))}–${Math.max(...c.radiant.map(r => r.sell))}</figcaption></figure></div>
      <div class="flmeta">${esc(crSeedLine(c))}</div></div>`).join("") || `<div class="empty">${esc(t("nothing_found"))}</div>`}</div>`;
}

// ---- грейды и шансы выбранной культуры
function renderGrades() {
  const c = CR.bySeed.get(crState.crop);
  $("#crNote").textContent = "";
  const lock = k => CR_TIER_LEVEL[k] && state.farmLevel < CR_TIER_LEVEL[k] ? ` <span class="crb lock">${esc(t("cr.locked", {n: CR_TIER_LEVEL[k]}))}</span>` : "";
  const rows = c.tiers.map(x => `<div class="crtier q${x.k === "king" ? 3 : x.k === "alien" || x.k === "giant" ? 2 : x.k === "normal" ? 1 : 0}">
      <img src="${crIcon(x.item)}" alt=""><div><b>${esc(t("cr.tier." + x.k))}</b> · ${esc(x.name)}${lock(x.k)}
      <div class="flmeta">${esc(t("fl.price", {n: x.sell}))}${x.gm ? " · " + esc(t("cr.gm", {a: x.gm[0], b: x.gm[1]})) : ""}${x.multi ? " · " + esc(t("cr.multi")) : ""}</div>
      <div class="crhow">${esc(t("cr.how_get." + x.k))}</div></div></div>`).join("")
    + `<div class="crtier q3"><img class="rad" src="${crIcon(c.radiant[0].item)}" alt=""><div><b>${esc(t("cr.tier.radiant"))}</b>${lock("radiant")}
      <div class="flmeta">${esc(t("fl.price", {n: c.radiant.map(r => r.sell).filter((v, i, a) => a.indexOf(v) === i).join(" / ")}))}</div>
      <div class="crhow">${esc(t("cr.how_get.radiant", {n: CR.radiant_rate}))} <button class="sm linkbtn" data-crv="radiant">${esc(t("cr.view.radiant"))}</button></div></div></div>`;
  const pct = v => Math.round(v * 100);
  const nb = ["alone", "bed", "mixed", "checker", "mono"];
  const table = `<table class="crodds"><caption>${esc(t("cr.odds_title"))}</caption>
    <thead><tr><th>${esc(t("cr.col.where"))}</th>${["normal", "alien", "giant", "king"].map(k => `<th><img src="${crIcon(c.tier[k].item)}" alt=""><span>${esc(t("cr.tier." + k))}${k === "king" ? "*" : ""}</span></th>`).join("")}</tr></thead>
    <tbody>${nb.map(k => { const o = c.odds[k + "_none"], oq = c.odds[k + "_quality"];
      return `<tr><th>${esc(t("cr.nb." + k))}<small>${esc(t("cr.nb_counts", {a: o.same, b: o.diff}))}</small></th>
        <td>${pct(o.p.normal)}% <small>${pct(oq.p.normal)}%</small></td><td>${pct(o.p.alien)}% <small>${pct(oq.p.alien)}%</small></td><td>${pct(o.p.giant)}% <small>${pct(oq.p.giant)}%</small></td>
        <td>${crN(o.king_if_beacon * 100)}% <small>${crN(oq.king_if_beacon * 100)}%</small></td></tr>`; }).join("")}</tbody></table>
    <p class="flmeta">${esc(t("cr.odds_note"))}</p>`;
  $("#crList").innerHTML = `<div class="crgrades"><div class="crladder">${rows}</div><div class="crtable">${table}</div></div>`;
}

// ---- Сияющие: цвета соседних растений (общий блок с «Цветами»); помощники: до 8 цветов и до 4 кустов, деревьев, культур
const crSrcPick = l => [...l.filter(s => s.kind === "flower").slice(0, 8), ...l.filter(s => s.kind !== "flower").slice(0, 4)];
function renderRadiant() {
  const q = normQ(crState.q);
  const srcs = ks => { const seen = new Set(); return ks.flatMap(k => CR.sources[k] || []).filter(s => !seen.has(s.name) && seen.add(s.name)); };
  const crops = CR.crops.filter(c => (!crState.color || c.radiant.some(r => r.colors.some(x => x.k === crState.color)))
    && (!q || c.text.includes(q) || c.radiant.some(r => r.colors.some(x => normQ(x.name).includes(q) || (CR.sources[x.k] || []).some(s => normQ(s.name).includes(q))))));
  $("#crNote").textContent = t("fl.shown", {n: crops.length});
  const lock = state.farmLevel < 13 ? `<p class="status warn">${esc(t("cr.radiant_locked", {n: state.farmLevel}))}</p>` : "";
  $("#crList").innerHTML = `<p class="empty">${esc(t("fl.crop_intro"))}</p>${lock}<div class="flcards">` + crops.map(c => `<div class="flcard crop">
      <div class="flcrop"><img src="${crIcon(c.tier.king.item)}" alt=""><b>${esc(c.tier.king.name)}</b> <span class="empty">· ${esc(t("fl.price", {n: c.tier.king.sell}))}</span></div>
      ${c.radiant.map(r => `<div class="flmut">
        <img src="${crIcon(r.item)}" alt=""><div><b>${esc(r.name)}</b> <span class="empty">· ${esc(t("fl.price", {n: r.sell}))}${r.kind === "material" ? " · " + esc(t("cr.material")) : ""}</span>
        <div class="flmeta">${r.colors.map(x => `<i class="dot c-${x.k}"></i>${esc(x.name)}`).join(" / ")} · ${esc(t("fl.crop_need", {n: r.need}))} · ${esc(t("fl.crop_chance", {a: r.p_base, b: r.p_boost}))}${r.own ? " · " + esc(t("cr.own")) : ""}</div>
        <div class="flsrc">${crSrcPick(srcs(r.colors.map(x => x.k))).map(s => `<img src="${crIcon(s.icon)}" alt="${esc(s.name)}" title="${esc(s.name)}">`).join("")}</div></div></div>`).join("")}</div>`).join("")
    + `</div>` + (crops.length ? "" : `<div class="empty">${esc(t("nothing_found"))}</div>`);
}

// ---- раскладки грядок для выбранной культуры
function renderLayouts(week) {
  const a = CR.bySeed.get(crState.crop), b = crPartner(a, [...crHaveSeeds().map(x => x.c.seed), ...week]);
  $("#crNote").textContent = "";
  const pct = v => Math.round(v * 100);
  $("#crList").innerHTML = `<p class="empty">${esc(t("cr.lay_verdict"))}</p><p class="flmeta">${esc(t("cr.legend", {a: a.name, b: b.name}))}</p>
    <div class="flcards">${CR_LAYOUTS.map(id => { const r = a.layouts[id];
      return `<div class="flcard crlay${id === a.best ? " ok" : ""}"><b>${esc(t("cr.lay." + id))}</b>${id === a.best ? ` <span class="crb mk">${esc(t("cr.best"))}</span>` : ""}
        ${crGrid(id, a, b)}
        <div class="crv">${esc(t("cr.per_day", {v: crN(r.none)}))}</div>
        <div class="flmeta">${esc([r.fast != null ? t("cr.with_fast", {v: crN(r.fast)}) : "", t("cr.with_quality", {v: crN(r.quality)})].filter(Boolean).join(" · "))}</div>
        <div class="flmeta">${esc(t("cr.lay_share", {a: pct(r.share.alien), b: pct(r.share.giant), c: pct(r.pest)}))}${r.share.king ? " · " + esc(t("cr.lay_king", {a: crN(r.share.king * 100)})) : ""}</div></div>`; }).join("")}</div>`;
}

function renderCropTab() {
  if (!CR || state.tab !== "crops") return;
  const v = crState.view, week = crWeekSeeds(crWeek());
  $("#crSearch").classList.toggle("hidden", !(v === "profit" || v === "radiant"));
  $("#crCrop").classList.toggle("hidden", !(v === "grades" || v === "layouts"));
  $("#crColors").classList.toggle("hidden", v !== "radiant");
  $("#crNow").classList.toggle("hidden", v !== "now");
  if (v === "grades") renderGrades();
  else if (v === "radiant") renderRadiant();
  else if (v === "layouts") renderLayouts(week);
  else if (v === "profit") renderProfit(week);
  else { $("#crList").innerHTML = ""; $("#crNote").textContent = ""; }
  $("#crList").classList.toggle("hidden", v === "now");
}
$("#crList").onclick = e => { const b = e.target.closest("[data-crv]"); if (b) crSetView(b.dataset.crv); };
