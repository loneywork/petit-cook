// petit-helper: вкладка «Сад», раздел «Цветы» — схемы скрещивания, саженцы с названиями (цвета для мутаций урожая — в «Овощах», crops.js),
// распознавание «Объектов» / панели посадки / рюкзака (/scan_flowers). Механика — research/flowers/REPORT.md.
"use strict";

let FL = null, flLoading = null;
const flState = {view: (localStorage.getItem("flView") || "pairs").replace("crops", "pairs"), species: "", color: "", q: "", can: false,
  shot: ls("flowerShot", null)};  // {kind, time, cells: [{name, loc, count, row, col, flower, stage, sure, chosen}]}
const gicon = id => `/gicon/${id}.png?v=${FL ? FL.ver : 1}`;
const flV = id => FL.byFlower.get(id);
const flSp = id => FL.bySpecies.get(id);
const flStars = r => r ? `<span class="flstars" aria-hidden="true">${"★".repeat(r)}</span>` : "";

async function loadFlowers() {
  if (!FL) {
    if (!flLoading) flLoading = request(`/flowers?lang=${LANG}`).then(d => {
      d.ver = (d.meta.pairs_fetched || "1").replace(/\D/g, "");
      d.byFlower = new Map(d.variants.map(v => [v.flower, v]));
      d.bySpecies = new Map(d.species.map(s => [s.id, s]));
      // EN-имя любой стадии → [id цветка, стадия] (инвентарь приложения хранит EN-имена)
      d.byEn = new Map(); d.variants.forEach(v => Object.entries(v.en).forEach(([k, n]) => d.byEn.set(n, [v.flower, k])));
      d.variants.forEach(v => indexFields(v, [v.name, v.en.flower], [d.bySpecies.get(v.species).name, ...v.colors.map(c => c.name)],
        Object.values(v.names)));
      FL = d;
    }).catch(e => { flLoading = null; throw e; });
    try { await flLoading; } catch (e) { failBox($("#flList"), e, loadFlowers); return; }
    renderFlFilters();
  }
  renderFlShot(); renderFlowers();
}

// ---- что есть для посадки: снимок во вкладке «Цветы» + растения, бутоны, ростки и семена из обычного инвентаря
// (сорванные цветы не сажаются — не считаем)
function flHave() {
  const have = new Map();
  const add = (f, stage, n) => { if (f && stage !== "flower") have.set(f, (have.get(f) || 0) + n); };
  ((flState.shot && flState.shot.cells) || []).forEach(c => { const n = c.chosen ?? (c.sure ? c.name : null); if (n) add(c.flowerOf, c.stage, c.count); });
  for (const [n, c] of Object.entries(lastInv || {})) { const x = FL.byEn.get(n); if (x) add(x[0], x[1], c); }
  return have;
}

// ---- фильтры
function renderFlFilters() {
  $("#flSpecies").innerHTML = `<option value="">${esc(t("fl.species_all"))}</option>` +
    FL.species.slice().sort((a, b) => cmp(a.name, b.name)).map(s => `<option value="${s.id}">${esc(s.name)}</option>`).join("");
  $("#flSpecies").value = flState.species;
  const cols = Object.entries(FL.colors).filter(([k]) => FL.variants.some(v => v.colors.some(c => c.k === k)));
  $("#flColors").innerHTML = `<button data-c="">${esc(t("all"))}</button>` +
    cols.map(([k, n]) => `<button data-c="${k}"><i class="dot c-${k}" aria-hidden="true"></i>${esc(n)}</button>`).join("");
  setOn($("#flColors"), b => b.dataset.c === flState.color);
  setOn($("#flViews"), b => b.dataset.v === flState.view);
  $("#flCan").checked = flState.can;
}
$("#flViews").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.v === "crops") { crSetView("radiant"); switchTab("crops"); return; }  // общий блок «Цвета для урожая» — в «Овощах»
  flState.view = b.dataset.v; localStorage.setItem("flView", b.dataset.v); setOn($("#flViews"), x => x === b); renderFlowers(); };
$("#flColors").onclick = e => { const b = e.target.closest("button"); if (!b) return; flState.color = b.dataset.c; setOn($("#flColors"), x => x === b); renderFlowers(); };
$("#flSpecies").onchange = e => { flState.species = e.target.value; renderFlowers(); };
$("#flCan").onchange = e => { flState.can = e.target.checked; renderFlowers(); };
let flTimer = 0;
$("#flSearch").oninput = e => { flState.q = e.target.value; clearTimeout(flTimer); flTimer = setTimeout(renderFlowers, 80); };

const colorDots = v => v.colors.map(c => `<i class="dot c-${c.k}" title="${esc(c.name)}"></i>`).join("");
const flMatch = (vs, found) => vs.some(v => found.has(v.flower));
function flFiltered(vs) {
  return vs.filter(v => (!flState.species || v.species === +flState.species) && (!flState.color || v.colors.some(c => c.k === flState.color)));
}
function flFound() {
  const qs = prepQuery(flState.q);
  return qs ? new Set(searchAll(FL.variants, qs).found.map(v => v.flower)) : null;
}

// ---- раскладка грядки: ряд «A B A B…», пустой ряд, ряд «B A B A…» (research/flowers/layouts.py)
function layoutHtml(a, b) {
  const cell = ch => ch === "." ? `<i class="flg-e"></i>` : `<img src="${gicon((ch === "A" ? a : b).bud)}" alt="">`;
  const rows = FL.layout.rows.slice(0, 3).map(r => r.slice(0, 6));
  return `<div class="flgrid" role="img" aria-label="${esc(t("fl.diagram_aria", {a: a.name, b: b.name}))}">${rows.map(r => [...r].map(cell).join("")).join("")}</div>
    <p class="empty"><small>${esc(t("fl.layout_text", {a: FL.layout.per10, b: FL.layout.per10_2x10, c: FL.layout.per10_2x5}))}</small></p>`;
}
const flFig = (v, n) => `<figure class="flfig${n ? " have" : ""}"><img src="${gicon(v.bud)}" alt=""><figcaption>${esc(v.name)}${n ? ` <b>×${n}</b>` : ""}</figcaption></figure>`;

function renderPairs(found, have) {
  const pairs = FL.pairs.map(p => ({...p, A: flV(p.a), B: flV(p.b), R: flV(p.r)}))
    .filter(p => (!found || flMatch([p.A, p.B, p.R], found)) && (!flState.species || p.species === +flState.species)
      && (!flState.color || [p.A, p.B, p.R].some(v => v.colors.some(c => c.k === flState.color))))
    .map(p => ({...p, ha: have.get(p.a) || 0, hb: have.get(p.b) || 0}))
    .map(p => ({...p, ok: p.a === p.b ? p.ha >= 2 : p.ha > 0 && p.hb > 0}))
    .filter(p => !flState.can || p.ok);
  pairs.sort((x, y) => (y.ok - x.ok) || cmp(flSp(x.species).name, flSp(y.species).name) || (x.R.gen || 0) - (y.R.gen || 0) || (x.R.rank - y.R.rank));
  const noPair = FL.variants.filter(v => v.hybrid && !FL.pairs.some(p => p.r === v.flower) && flFiltered([v]).length && (!found || found.has(v.flower)));
  $("#flNote2").textContent = t("fl.shown", {n: pairs.length});
  const html = pairs.map(p => `<div class="flcard q-${p.R.rank}${p.ok ? " ok" : ""}">
      <div class="flpair">${flFig(p.A, p.ha)}<span class="op" aria-hidden="true">+</span>${flFig(p.B, p.a === p.b ? 0 : p.hb)}<span class="op" aria-hidden="true">→</span>
        <figure class="flfig res"><img src="${gicon(p.R.bud)}" alt=""><figcaption><b>${esc(p.R.name)}</b> ${flStars(p.R.rank)}</figcaption></figure></div>
      <div class="flmeta">${esc(flSp(p.species).name)} · ${colorDots(p.R)} ${esc(p.R.rank_name)} · ${esc(t("fl.price", {n: p.R.sell}))}${p.R.gen ? " · " + esc(t("fl.gen", {n: p.R.gen})) : ""}
        ${p.a === p.b ? ` · ${esc(t("fl.same"))}` : ""}</div>
      ${p.ok ? `<div class="status ok">${esc(t("fl.can_plant"))}</div>` : ""}
      <details class="fllay"><summary>${esc(t("fl.layout"))}</summary>${layoutHtml(p.A, p.B)}</details></div>`).join("")
    + noPair.map(v => `<div class="flcard q-${v.rank} unknown"><div class="flpair"><span class="op">?</span><span class="op" aria-hidden="true">→</span>${flFig(v, 0)}</div>
      <div class="flmeta">${esc(flSp(v.species).name)} · ${esc(t("fl.no_pair"))}</div></div>`).join("");
  $("#flList").innerHTML = `<div class="flcards">${html || `<div class="empty">${esc(flState.can ? t("fl.can_none") : t("nothing_found"))}</div>`}</div>`;
}

function renderPlants(found, have) {
  const groups = FL.species.slice().sort((a, b) => cmp(a.name, b.name))
    .filter(s => !flState.species || s.id === +flState.species)
    .map(s => ({s, vs: flFiltered(s.variants.map(flV)).filter(v => (!found || found.has(v.flower)) && (!flState.can || have.get(v.flower)))}))
    .filter(g => g.vs.length);
  $("#flNote2").textContent = t("fl.shown", {n: groups.reduce((a, g) => a + g.vs.length, 0)});
  $("#flList").innerHTML = `<p class="empty"><small>${esc(t("fl.seedling_note"))}</small></p>` + (groups.map(g => `<h3 class="flsp">${esc(g.s.name)}</h3>
    <div class="flplants">${g.vs.map(v => `<div class="flplant q-${v.rank}${have.get(v.flower) ? " have" : ""}">
      <img class="big" src="${gicon(v.bud)}" alt="${esc(v.names.bud || v.name)}">
      <div><b>${esc(v.name)}</b> ${flStars(v.rank)}${have.get(v.flower) ? ` <span class="have">×${have.get(v.flower)}</span>` : ""}
        <div class="flmeta">${colorDots(v)} ${esc(v.colors.map(c => c.name).join(", "))}${v.hybrid ? ` · ${esc(t("fl.hybrid"))}` : ""}</div>
        <div class="flstages">${["plant", "bud"].filter(k => v[k]).map(k => `<span title="${esc(v.names[k])}"><img src="${gicon(v[k])}" alt="">${esc(v.names[k])}</span>`).join("")}</div>
        ${v.seed ? `<div class="flmeta">${esc(v.names.seed)}</div>` : `<div class="flmeta">${esc(FL.breeding_src || "")}</div>`}</div></div>`).join("")}</div>`).join("")
    || `<div class="empty">${esc(t("nothing_found"))}</div>`);
}

function renderFlowers() {
  if (!FL || state.tab !== "flowers") return;
  const found = flFound(), have = flHave();
  if (flState.view === "plants") renderPlants(found, have);
  else renderPairs(found, have);
}

// ---- снимок: «Объекты», панель посадки, рюкзак
function renderFlShot() {
  const s = flState.shot, box = $("#flShot");
  if (!s || !FL) { box.innerHTML = ""; return; }
  if (s.busy) { box.innerHTML = `<p class="empty">${esc(t("st.scanning"))}</p>`; return; }
  if (s.err) { box.innerHTML = `<div class="errbox" role="alert">${esc(s.err)}</div>`; return; }
  const cells = s.cells, fl = cells.filter(c => c.flowerOf || (!c.sure && c.isFlower));
  const head = `<div class="flshothead"><b>${esc(t("fl.kind." + s.kind))}</b> · ${esc(t("fl.found", {n: cells.length, f: fl.length}))}
    ${cells.length > fl.length ? `<span class="empty">· ${esc(t("fl.others", {n: cells.length - fl.length}))}</span>` : ""}
    <button class="sm linkbtn" id="flClear">${esc(t("fl.clear"))}</button></div>`;
  if (!fl.length) { box.innerHTML = head + `<p class="empty">${esc(t("fl.none"))}</p>`; $("#flClear").onclick = flClear; return; }
  let row = null;
  const out = [];
  cells.forEach((c, i) => {
    const name = c.chosen ?? (c.sure ? c.name : null);
    const v = c.flowerOf ? flV(c.flowerOf) : null;
    if (!c.isFlower && !v) return;  // не цветы (мебель, еда, материалы) не показываем: номер ячейки в ряду сохраняется
    if (s.kind !== "inventory" && c.row !== row) { row = c.row; out.push(`<div class="flrow">${esc(t("fl.row", {n: c.row + 1}))}</div>`); }
    if (name === undefined || name === null) {
      out.push(`<div class="flcell unsure"><span class="pos">${c.col + 1}</span><img src="${c.thumb}" alt=""><div><b>×${c.count}</b> ${esc(t("unsure_title"))}
        <div class="opts">${c.candidates.slice(0, 3).map((o, k) => `<button data-fi="${i}" data-n="${esc(o.name)}">${o.icon ? `<img src="${iconUrl(o.name)}" alt="">` : ""}${esc(o.loc || o.name)}</button>`).join("")}</div></div></div>`);
      return;
    }
    const st = c.stage ? t("fl.stage." + c.stage) : "";
    out.push(`<div class="flcell q-${v ? v.rank : 0}"><span class="pos">${c.col + 1}</span><img src="${v && v[c.stage] ? gicon(v[c.stage]) : iconUrl(name)}" alt="">
      <div><b class="nm">${esc(v ? v.name : c.loc)}</b> ${v ? flStars(v.rank) : ""} <b>×${c.count}</b>
      <div class="flmeta">${v ? colorDots(v) + " " + esc(flSp(v.species).name) + " · " : ""}${esc(st)}</div></div></div>`);
  });
  box.innerHTML = head + `<div class="flcells${s.kind === "inventory" ? " inv" : ""}" aria-label="${esc(t("fl.cells_aria"))}">${out.join("")}</div>`;
  $("#flClear").onclick = flClear;
}
function flClear() { flState.shot = null; localStorage.removeItem("flowerShot"); renderFlShot(); renderFlowers(); }
function saveFlShot() {
  const s = flState.shot;
  if (s && !s.busy && !s.err) localStorage.setItem("flowerShot", JSON.stringify({...s, cells: s.cells.map(({patch, thumb, ...c}) => (c.sure || c.chosen !== undefined) ? c : {...c, thumb, patch})}));
}
async function flowerFiles(files) {
  const f = files[0]; if (!f) return;
  if (state.tab !== "flowers") switchTab("flowers");
  flState.shot = {busy: true}; renderFlShot();
  try {
    const d = await request(`/scan_flowers?lang=${LANG}`, {method: "POST", body: f});
    if (d.error) throw new Error(d.error);
    if (!d.kind) { flState.shot = {err: t("fl.bad")}; renderFlShot(); return; }
    flState.shot = {kind: d.kind, time: Date.now(), cells: d.cells.map(c => ({
      name: c.name, loc: c.loc, count: c.count, row: c.row, col: c.col, sure: c.sure, bg: c.bg, thumb: c.thumb, patch: c.patch,
      candidates: c.candidates, stage: c.flower && c.flower.stage, flowerOf: c.flower && c.flower.flower,
      isFlower: !!c.flower}))};
    saveFlShot();
  } catch (e) { flState.shot = {err: errText(e)}; }
  await loadFlowers();
}
$("#flShot").onclick = async e => {
  const b = e.target.closest("[data-fi]"); if (!b) return;
  const c = flState.shot.cells[+b.dataset.fi], o = c.candidates.find(x => x.name === b.dataset.n);
  c.chosen = o.name; c.stage = o.flower && o.flower.stage; c.flowerOf = o.flower && o.flower.flower;
  saveFlShot(); renderFlShot(); renderFlowers();
  try { await request("/teach", {method: "POST", body: JSON.stringify({name: o.name, patch: c.patch, db: flState.shot.kind === "hotbar" ? "flowers" : ""})}); }
  catch (err) { if (!err.net) toast(errText(err)); }
};
$("#flPick").onclick = () => $("#flFile").click();
$("#flFile").onchange = e => { flowerFiles([...e.target.files]); e.target.value = ""; };
const flDrop = $("#flDrop");
["dragenter", "dragover"].forEach(x => flDrop.addEventListener(x, e => { e.preventDefault(); flDrop.classList.add("over"); }));
["dragleave", "drop"].forEach(x => flDrop.addEventListener(x, e => { e.preventDefault(); flDrop.classList.remove("over"); }));
flDrop.addEventListener("drop", e => flowerFiles([...e.dataTransfer.files].filter(f => f.type.startsWith("image/"))));
