// petit-helper: вкладка «Астровояж» — что где водится на островках Звёздного моря, с каким шансом и при каких условиях,
// список «хочу найти» с подбором зон и островков. Данные — /astro (astro.py ← data/game/astro.json), механика —
// research/astro/REPORT.md. Отметки «хочу» и «нашла» — в IndexedDB (ключ "astro").
"use strict";

let AS = null, asLoading = null;
const AS_KEY = "astro";
const asState = {view: localStorage.getItem("asView") || "items", q: "", grp: "", zone: 0, time: "", excl: false, noInv: false,
  notFound: false, onlyWant: false, sort: "name", zoneSel: +(localStorage.getItem("asZone") || 1)};
const asMarks = {want: new Set(), found: new Set()};
const AS_GROUPS = ["fish", "insect", "shore", "flower", "ore", "specialty", "seed", "furniture", "learn", "other"];
const AS_CATS = ["river", "sea", "insect", "shore"];
const PCT = new Intl.NumberFormat(LOCALE, {style: "percent", maximumFractionDigits: 1});
const pct = v => PCT.format(v / 100);
const asIcon = x => x && x.icon ? `<img src="/gicon/${encodeURIComponent(x.icon)}?v=${AS.ver}" alt="" loading="lazy">` : `<span class="noimg"></span>`;
const asCap = s => s ? s[0].toUpperCase() + s.slice(1) : "";
const PETITHUB = "https://petithub.ru/interactive-map/";

async function asRestore() {
  try {
    const db = await idb();
    const d = await new Promise(ok => { const r = db.transaction("kv").objectStore("kv").get(AS_KEY); r.onsuccess = () => ok(r.result); r.onerror = () => ok(null); });
    if (d) { asMarks.want = new Set(d.want || []); asMarks.found = new Set(d.found || []); }
  } catch (e) { console.warn("astro restore failed", e); }
}
async function asSave() {
  try {
    const db = await idb();
    db.transaction("kv", "readwrite").objectStore("kv").put({want: [...asMarks.want], found: [...asMarks.found], t: Date.now()}, AS_KEY);
  } catch (e) { console.warn("astro save failed", e); }
}

async function loadAstro() {
  if (!AS) {
    if (!asLoading) asLoading = Promise.all([request(`/astro?lang=${LANG}`), asRestore()]).then(([d]) => {
      d.byId = new Map(d.items.map(x => [x.id, x]));
      d.zoneById = new Map(d.zones.map(z => [z.id, z]));
      d.items.forEach(x => {
        x.grp = asGroup(x);
        x.zones = [...new Set(x.w.map(w => w.z).filter(Boolean))];
        x.anyZone = x.w.some(w => w.z === null);
        x.times = new Set(x.w.map(w => w.t).filter(Boolean));
        x.best = Math.max(0, ...x.w.map(w => w.p && w.p.length ? Math.max(...w.p) : 0));
        const isl = [...new Set(x.w.flatMap(w => w.i || []))].map(i => d.islands[i].name);
        indexFields(x, [x.name, x.en], [asGroupName(x.grp), d.kinds[x.kind]], [...isl, ...x.zones.map(z => d.zoneById.get(z).name)]);
      });
      AS = d;
    }).catch(e => { asLoading = null; throw e; });
    try { await asLoading; } catch (e) { failBox($("#asList"), e, loadAstro); return; }
    asControls();
  }
  renderAstro();
}
function asGroup(x) {
  const h = new Set(x.w.map(w => w.how));
  if (h.has("river") || h.has("sea")) return "fish";
  for (const g of ["insect", "shore", "flower"]) if (h.has(g)) return g;
  if (h.has("ore") || h.has("ore_rich")) return "ore";
  if (h.has("specialty")) return "specialty";
  if (h.has("seedbox") || x.kind === "seed") return "seed";
  return ["furniture", "learn"].includes(x.kind) ? x.kind : "other";
}
const asGroupName = g => t("ast.g." + g);
const asZoneName = z => AS.zoneById.get(z).name;
const asIsl = i => AS.islands[i];

// ---- уровень островка: веса из таблицы (в сумме не всегда 100) → вероятности
function asLevelP(isl) {
  const s = isl.q.reduce((a, b) => a + b, 0) || 1;
  return isl.q.map(w => w / s);
}
const asAt = (p, q) => p[Math.min(q, p.length - 1)];
// средний шанс на этом островке с учётом того, как часто выпадает каждый уровень
const asAvg = (p, isl) => asLevelP(isl).reduce((a, w, q) => a + w * asAt(p, q), 0);
function asChance(p) {
  if (!p) return "";
  if (p.every(v => v === p[0])) return pct(p[0]);
  return t("ast.chance_lv", {lv: p.map((_, i) => i).join(" / "), p: p.map(pct).join(" / ")});
}
const asTime = w => w.t === "n" ? `🌙 ${AS.terms.night}` : w.t === "d" ? `☀ ${AS.terms.day}` : "";

// одна строка «как»: способ, время, шанс, условие
function asHow(w, x) {
  const cond = w.if && w.if.habitat ? ` <span class="ascond">⚑ ${esc(t("ast.need_hab", {x: AS.hab[w.if.habitat]}))}</span>` : "";
  if (AS_CATS.includes(w.how)) {
    const isl = asIsl((w.i || [])[0]);
    return `${esc(AS.cats[w.how])} · ${esc(asTime(w))} · ${esc(asChance(w.p))}${isl ? ` <span class="empty">(${esc(t("ast.avg", {p: pct(asAvg(w.p, isl))}))})</span>` : ""}${cond}`;
  }
  if (w.how === "flower") return esc(w.q.length > 1 ? t("ast.flower_lvs", {lv: w.q.join(", ")}) : t(w.q[0] ? "ast.flower_lv" : "ast.flower_lv0", {lv: w.q[0]}));
  if (w.how === "ore" || w.how === "ore_rich") return esc(t("ast.ore_line", {rock: AS.rock[w.rock], p: pct(w.p)}));
  if (w.how === "specialty") return esc(t("ast.specialty_line"));
  if (w.how === "seedbox") return esc(t(w.q ? "ast.seedbox_lv" : "ast.seedbox", {n: w.n, lv: w.q}));
  if (w.how === "src") return esc(AS.src[w.src] || "");
  return "";
}

// ---- фильтры и список
function asControls() {
  $("#asZones").innerHTML = `<button data-z="0">${esc(t("all"))}</button>` + AS.zones.map(z => `<button data-z="${z.id}" title="${esc(z.name)}">${esc(z.code)}</button>`).join("");
  $("#asTime").innerHTML = `<button data-t="">${esc(t("ast.any_time"))}</button><button data-t="d">☀ ${esc(AS.terms.day)}</button><button data-t="n">🌙 ${esc(AS.terms.night)}</button>`;
  $("#asZoneSeg").innerHTML = AS.zones.map(z => `<button data-z="${z.id}">${esc(z.name)}</button>`).join("");
  $("#asFilters").open = matchMedia("(min-width: 701px)").matches;
  asSync();
}
function asSync() {
  setOn($("#asViews"), b => b.dataset.v === asState.view);
  setOn($("#asZones"), b => +b.dataset.z === asState.zone);
  setOn($("#asTime"), b => b.dataset.t === asState.time);
  setOn($("#asZoneSeg"), b => +b.dataset.z === asState.zoneSel);
  for (const [id, k] of [["#asExcl", "excl"], ["#asNoInv", "noInv"], ["#asNotFound", "notFound"], ["#asOnlyWant", "onlyWant"]]) $(id).checked = asState[k];
  $("#asSort").value = asState.sort;
  const w = [...asMarks.want].filter(i => !asMarks.found.has(i)).length;
  $("#asViews [data-v=wish]").textContent = t("ast.view.wish", {n: w});
}
function asSetView(v) { asState.view = v; localStorage.setItem("asView", v); asSync(); renderAstro(); window.scrollTo({top: 0}); }
$("#asViews").onclick = e => { const b = e.target.closest("button"); if (b) asSetView(b.dataset.v); };
$("#asGroups").onclick = e => { const b = e.target.closest("button"); if (!b) return; asState.grp = b.dataset.g; renderAstro(); };
$("#asZones").onclick = e => { const b = e.target.closest("button"); if (!b) return; asState.zone = +b.dataset.z; asSync(); renderAstro(); };
$("#asTime").onclick = e => { const b = e.target.closest("button"); if (!b) return; asState.time = b.dataset.t; asSync(); renderAstro(); };
$("#asZoneSeg").onclick = e => { const b = e.target.closest("button"); if (!b) return; asState.zoneSel = +b.dataset.z; localStorage.setItem("asZone", asState.zoneSel); asSync(); renderAstro(); };
for (const [id, k] of [["#asExcl", "excl"], ["#asNoInv", "noInv"], ["#asNotFound", "notFound"], ["#asOnlyWant", "onlyWant"]])
  $(id).onchange = () => { asState[k] = $(id).checked; renderAstro(); };
$("#asSort").onchange = () => { asState.sort = $("#asSort").value; renderAstro(); };
let asTimer = 0;
$("#asSearch").oninput = e => { clearTimeout(asTimer); asTimer = setTimeout(() => { asState.q = e.target.value; renderAstro(); }, 100); };
$("#asSearch").onkeydown = e => { if (e.key === "Escape" && e.target.value) { e.preventDefault(); e.target.value = ""; asState.q = ""; renderAstro(); } };

const asInv = x => (lastInv || {})[x.en] || 0;
const asHasTime = (x, tm) => !x.times.size || x.times.has(tm);
const AS_FILTERS = [
  {k: "zone", on: s => !!s.zone, test: (x, s) => x.zones.includes(s.zone) || x.anyZone},
  {k: "time", on: s => !!s.time, test: (x, s) => asHasTime(x, s.time)},
  {k: "excl", test: x => x.excl},
  {k: "noInv", test: x => !asInv(x)},
  {k: "notFound", test: x => !asMarks.found.has(x.id)},
  {k: "onlyWant", test: x => asMarks.want.has(x.id)},
];
AS_FILTERS.forEach(f => { f.on = f.on || (s => !!s[f.k]); });
function asSorter(sort, hasQ) {
  const nm = (a, b) => cmp(a.name, b.name);
  if (sort === "rank") return (a, b) => b.rank - a.rank || nm(a, b);
  if (sort === "chance") return (a, b) => b.best - a.best || nm(a, b);
  if (hasQ) return (a, b) => b._s - a._s || nm(a, b);
  return (a, b) => AS_GROUPS.indexOf(a.grp) - AS_GROUPS.indexOf(b.grp) || nm(a, b);
}
function renderAstro() {
  if (!AS || state.tab !== "astro") return;
  asSync();
  const v = asState.view;
  $("#asItemsBox").classList.toggle("hidden", v !== "items");
  $("#asZonesBox").classList.toggle("hidden", v !== "zones");
  $("#asWishBox").classList.toggle("hidden", v !== "wish");
  if (v === "zones") renderAsZones();
  else if (v === "wish") renderAsWish();
  else renderAsItems();
}
function renderAsItems() {
  const s = asState, qs = prepQuery(s.q);
  const base = qs ? searchAll(AS.items, qs).found : AS.items;
  const active = AS_FILTERS.filter(f => f.on(s));
  const counts = {}, found = [];
  let all = 0;
  for (const x of base) {
    if (!active.every(f => f.test(x, s))) continue;
    counts[x.grp] = (counts[x.grp] || 0) + 1; all++;
    if (!s.grp || x.grp === s.grp) found.push(x);
  }
  found.sort(asSorter(s.sort, !!qs));
  $("#asGroups").innerHTML = `<button data-g="">${esc(t("all"))} <small>${all}</small></button>` + AS_GROUPS.map(g =>
    `<button data-g="${g}" class="${counts[g] ? "" : "zero"}">${esc(asGroupName(g))} <small>${counts[g] || 0}</small></button>`).join("");
  setOn($("#asGroups"), b => b.dataset.g === s.grp);
  $("#asFCount").textContent = active.length ? `(${active.length})` : "";
  $("#asNote").textContent = t("ast.note", {n: found.length, total: AS.items.length});
  $("#asList").innerHTML = found.map(asCard).join("") || `<div class="empty catempty">${esc(t("nothing_found"))}
    <div class="chips"><button data-asreset>${esc(t("reset_all"))}</button></div></div>`;
}
function asCard(x) {
  const n = asInv(x), want = asMarks.want.has(x.id), got = asMarks.found.has(x.id);
  const times = x.times.size === 1 ? (x.times.has("n") ? "🌙" : "☀") : "";
  const where = [...x.zones.map(z => AS.zoneById.get(z).code), x.anyZone && !x.zones.length ? t("ast.any_zone") : ""].filter(Boolean).join(" · ");
  const sub = [asGroupName(x.grp), x.excl ? t("ast.excl_s") : "", AS.ranks[x.rank]].filter(Boolean).join(" · ");
  const line2 = [where, times, x.best ? t("ast.up_to", {p: pct(x.best)}) : ""].filter(Boolean).join(" · ");
  return `<div class="catcard ascard q${x.rank}${got ? " got" : ""}" data-as="${x.id}">${asIcon(x)}
    <div class="ct"><button type="button" class="cn">${esc(x.name)}</button>${n ? ` <span class="have">${esc(t("have", {n}))}</span>` : ""}${got ? ` <span class="have">✓ ${esc(t("ast.found_s"))}</span>` : ""}
      <div class="sub">${esc(sub)}</div><div class="sub">${esc(line2)}</div></div>
    <button type="button" class="aswant${want ? " on" : ""}" data-want="${x.id}" aria-pressed="${want}" title="${esc(t("ast.want"))}" aria-label="${esc(t("ast.want_x", {x: x.name}))}">${want ? "★" : "☆"}</button></div>`;
}

// ---- отметки «хочу найти» / «нашла»
function asToggle(set, id, on) {
  const s = asMarks[set];
  if (on === undefined) on = !s.has(id);
  if (on) s.add(id); else s.delete(id);
  if (set === "found" && on) asMarks.want.add(id);
  asSave();
}
document.addEventListener("click", e => {
  const w = e.target.closest("[data-want]");
  if (w) { e.stopPropagation(); asToggle("want", +w.dataset.want); asRefresh(); return; }
  const f = e.target.closest("[data-found]");
  if (f) {
    e.stopPropagation();
    const id = +f.dataset.found, on = !asMarks.found.has(id);
    asToggle("found", id, on);
    if (on) toast(t("ast.found_toast", {x: AS.byId.get(id).name}), () => { asToggle("found", id, false); asRefresh(); });
    asRefresh(); return;
  }
  const u = e.target.closest("[data-unwant]");
  if (u) { e.stopPropagation(); const id = +u.dataset.unwant; asMarks.want.delete(id); asMarks.found.delete(id); asSave(); asRefresh(); return; }
  if (e.target.closest("[data-asreset]")) { Object.assign(asState, {q: "", grp: "", zone: 0, time: "", excl: false, noInv: false, notFound: false, onlyWant: false}); $("#asSearch").value = ""; renderAstro(); return; }
  const isl = e.target.closest("[data-isl]");
  if (isl && AS) { e.stopPropagation(); openAsIsland(+isl.dataset.isl, isl.dataset.lv ? +isl.dataset.lv : null); return; }
  const it = e.target.closest("[data-asitem]");
  if (it && AS) { e.stopPropagation(); openAsItem(+it.dataset.asitem); return; }
  const c = e.target.closest("#asList [data-as]");
  if (c && !e.target.closest("[data-catclear]")) openAsItem(+c.dataset.as);
});
// перерисовать то, что открыто: список и окно
function asRefresh() {
  renderAstro();
  const d = $("#dlgBody .asdlg");
  if ($("#dlg").open && d) { if (d.dataset.item) openAsItem(+d.dataset.item); else if (d.dataset.island) openAsIsland(+d.dataset.island, +d.dataset.lv); }
}

// ---- окно предмета: все места по зонам
const asMarkBtns = x => {
  const want = asMarks.want.has(x.id), got = asMarks.found.has(x.id);
  return `<div class="asmarks"><button class="${want ? "on" : ""}" data-want="${x.id}" aria-pressed="${want}">${want ? "★" : "☆"} ${esc(t("ast.want"))}</button>
    <button class="${got ? "on" : ""}" data-found="${x.id}" aria-pressed="${got}">✓ ${esc(t("ast.found"))}</button>
    ${x.cat ? `<button class="linkbtn" data-ascat="${x.cat}">${esc(t("ast.to_catalog"))}</button>` : ""}</div>`;
};
function asIslBtns(ids, lv) {
  return ids.map(i => `<button class="linkbtn" data-isl="${i}"${lv != null ? ` data-lv="${lv}"` : ""}>${esc(asIsl(i).name)}</button>`).join(esc(t("list_sep")));
}
function openAsItem(id) {
  const x = AS.byId.get(id);
  const n = asInv(x);
  const rows = [dlgHead(asIcon(x).replace(' loading="lazy"', ""), "q" + x.rank, x.name, x.name !== x.en ? x.en : ""),
    `<div class="asdlg" data-item="${x.id}"><p>${esc([asGroupName(x.grp), AS.ranks[x.rank], x.excl ? t("ast.excl_long") : ""].filter(Boolean).join(" · "))}</p>`];
  if (n) rows.push(`<p><b>${esc(t("you_have", {n}))}</b></p>`);
  rows.push(asMarkBtns(x));
  const byZone = new Map();
  x.w.forEach(w => { const k = w.z || 0; if (!byZone.has(k)) byZone.set(k, []); byZone.get(k).push(w); });
  for (const [z, ws] of [...byZone].sort((a, b) => (a[0] || 99) - (b[0] || 99))) {
    const zone = z ? AS.zoneById.get(z) : null;
    // руда: по одному камню на строку (точки обычной и богатой руды дают одинаковый шанс за удар)
    const seen = new Set();
    const lines = ws.filter(w => { if (w.how !== "ore" && w.how !== "ore_rich") return true; const k = w.rock + ":" + w.i; if (seen.has(k)) return false; seen.add(k); return true; })
      .map(w => `<li>${asHow(w, x)}${w.i && w.i.length ? `<br><span class="asisls">${asIslBtns(w.i, w.how === "flower" ? w.q[0] : null)}</span>` : ""}</li>`);
    rows.push(`<div><h3>${esc(zone ? zone.name : t("ast.any_zone_long"))}</h3>${zone && zone.unlock ? `<p class="empty"><small>🔒 ${esc(zone.unlock)}</small></p>` : ""}<ul class="aswhere">${lines.join("")}</ul></div>`);
  }
  if (x.w.some(w => w.p)) rows.push(`<p class="empty"><small>${esc(t("ast.chance_note"))}</small></p>`);
  rows.push(`</div>`);
  openDialog(rows.join(""));
}

// ---- окно островка: что на нём при выбранном уровне
function asIslandItems(i) {
  const out = [];
  for (const x of AS.items) for (const w of x.w) if (w.i && w.i.includes(i)) out.push({x, w});
  return out;
}
function openAsIsland(id, lv) {
  const isl = asIsl(id), zone = AS.zoneById.get(isl.zone), P = asLevelP(isl);
  if (lv == null) lv = 0;
  lv = Math.min(lv, isl.q.length - 1);
  const all = asIslandItems(id);
  const head = dlgHead(`<span class="asislic" aria-hidden="true">🏝</span>`, "q0", isl.name, zone.name);
  const lvBtns = isl.q.length > 1 ? `<div class="fseg aslv" role="group" aria-label="${esc(t("ast.level"))}">${isl.q.map((_, q) =>
    `<button data-isl="${id}" data-lv="${q}" class="${q === lv ? "on" : ""}" aria-pressed="${q === lv}">${esc(t("ast.lv_name", {n: q, x: t("ast.lv" + Math.min(q, 3))}))} · ${pct(P[q] * 100)}</button>`).join("")}</div>`
    : `<p>${esc(t("ast.lv_fixed"))}</p>`;
  const meta = [isl.cats.map(c => AS.cats[c]).join(" · "), isl.visits ? t("ast.unlock_visits", {n: isl.visits}) : "",
    isl.pity && isl.q.length > 2 ? t("ast.pity", {n: isl.pity}) : ""].filter(Boolean);
  const rowsFor = (list, fn) => list.length ? `<div class="asirows">${list.map(fn).join("")}</div>` : "";
  const itemRow = (x, txt) => `<div class="asirow${asMarks.found.has(x.id) ? " got" : ""}">${asIcon(x)}<div><button class="linkbtn nm" data-asitem="${x.id}">${esc(x.name)}</button>${asMarks.want.has(x.id) ? " ★" : ""}<div class="flmeta">${txt}</div></div></div>`;
  const sec = [];
  for (const c of AS_CATS) {
    const list = all.filter(e => e.w.how === c);
    if (!list.length) continue;
    const by = new Map();
    list.forEach(({x, w}) => { if (!by.has(x.id)) by.set(x.id, {x, d: null, n: null, cond: null}); const r = by.get(x.id); r[w.t] = asAt(w.p, lv); if (w.if) r.cond = w.if; });
    const rows = [...by.values()].sort((a, b) => b.x.rank - a.x.rank || b.x.excl - a.x.excl || cmp(a.x.name, b.x.name));
    sec.push(`<div><h3>${esc(AS.cats[c])} <small class="empty">${rows.length}</small></h3>${rowsFor(rows, r => itemRow(r.x,
      [r.d != null ? `☀ ${pct(r.d)}` : `☀ —`, r.n != null ? `🌙 ${pct(r.n)}` : `🌙 —`].join(" · ")
      + (r.cond ? ` <span class="ascond">⚑ ${esc(t("ast.need_hab", {x: AS.hab[r.cond.habitat]}))}</span>` : "")))}</div>`);
  }
  const fl = all.filter(e => e.w.how === "flower" && e.w.q.includes(lv) && e.x.kind === "flower");
  if (fl.length) sec.push(`<div><h3>${esc(asGroupName("flower"))}</h3>${rowsFor(fl, ({x}) => itemRow(x, esc(t("ast.flower_here"))))}</div>`);
  const ore = all.filter(e => (e.w.how === "ore" || e.w.how === "ore_rich"));
  if (ore.length) {
    const z = zone.ore;
    const rocks = [...new Map([...z.ore, ...z.ore_rich].map(r => [r.rock, r])).values()];
    sec.push(`<div><h3>${esc(asGroupName("ore"))}</h3>${rocks.map(r => `<p><b>${esc(AS.rock[r.rock])}</b> <span class="empty">· ${esc(t("ast.hits", {n: r.hits}))}</span><br>${
      r.drops.map(d => `<button class="linkbtn" data-asitem="${d.id}">${esc(AS.byId.get(d.id).name)}</button> ${pct(d.p)}`).join(esc(t("list_sep")))}</p>`).join("")}</div>`);
  }
  const sp = all.filter(e => e.w.how === "specialty");
  if (sp.length) sec.push(`<div><h3>${esc(asGroupName("specialty"))}</h3>${rowsFor(sp, ({x}) => itemRow(x, esc(AS.kinds[x.kind] || "")))}</div>`);
  if (isl.seeds.length) {
    const box = isl.seeds[Math.min(lv, isl.seeds.length - 1)];
    sec.push(`<div><h3>${esc(t("ast.seedbox_h"))}</h3><p>${box.map(d => AS.byId.get(d.id) ? `<button class="linkbtn" data-asitem="${d.id}">${esc(AS.byId.get(d.id).name)}</button> ×${d.n}` : `${esc(AS.extra[d.id] || "")} ×${d.n}`).join(esc(t("list_sep")))}</p></div>`);
  }
  openDialog(`${head}<div class="asdlg" data-island="${id}" data-lv="${lv}"><p>${esc(meta.join(" · "))}</p>${lvBtns}${sec.join("")}
    <p class="empty"><small>${esc(t("ast.island_note"))}</small> <a href="${PETITHUB}" target="_blank" rel="noopener">${esc(t("ast.petithub"))}</a></p></div>`);
}

// ---- зоны: островки зоны
function renderAsZones() {
  const z = AS.zoneById.get(asState.zoneSel) || AS.zones[0];
  const wanted = new Set([...asMarks.want].filter(i => !asMarks.found.has(i)));
  $("#asZoneInfo").innerHTML = `<p>${esc(t("ast.zone_info", {g: z.galaxy, n: z.islands.length}))}${z.unlock ? `<br>🔒 ${esc(z.unlock)}` : z.entry ? ` ${esc(t("ast.zone_entry"))}` : ""}</p>`;
  $("#asIslands").innerHTML = z.islands.map(i => {
    const isl = asIsl(i), items = asIslandItems(i), ids = [...new Set(items.map(e => e.x.id))];
    const P = asLevelP(isl), wn = ids.filter(x => wanted.has(x)).length;
    const top = ids.map(x => AS.byId.get(x)).filter(x => x.grp !== "seed").sort((a, b) => b.rank - a.rank || b.excl - a.excl).slice(0, 12);
    return `<div class="flcard asisl" data-isl="${i}">
      <div class="asislhead"><button type="button" class="linkbtn nm" data-isl="${i}">${esc(isl.name)}</button>${wn ? ` <span class="have">★ ${wn}</span>` : ""}</div>
      <div class="flmeta">${esc(isl.cats.map(c => AS.cats[c]).join(" · "))}</div>
      <div class="flmeta">${esc(isl.q.length > 1 ? isl.q.map((_, q) => `${t("ast.lv_short", {n: q})} ${pct(P[q] * 100)}`).join(" · ") : t("ast.lv_fixed"))}${isl.visits ? ` · 🔒 ${esc(t("ast.unlock_visits", {n: isl.visits}))}` : ""}</div>
      <div class="flsrc">${top.map(x => `<img src="/gicon/${encodeURIComponent(x.icon)}?v=${AS.ver}" alt="${esc(x.name)}" title="${esc(x.name)}" loading="lazy">`).join("")}</div>
      <div class="flmeta">${esc(t("ast.isl_count", {n: ids.length}))}</div></div>`;
  }).join("");
}

// ---- «хочу найти»: что осталось и куда ехать
function asWishRoute(ids) {
  const zones = AS.zones.map(z => {
    const cover = ids.filter(id => AS.byId.get(id).w.some(w => w.z === z.id));
    // жадный подбор островков: каждый следующий закрывает больше всего ещё не закрытых предметов
    const left = new Set(cover.filter(id => AS.byId.get(id).w.some(w => w.z === z.id && w.i))), plan = [];
    while (left.size) {
      let best = null;
      for (const i of z.islands) {
        const got = [...left].filter(id => AS.byId.get(id).w.some(w => w.z === z.id && w.i && w.i.includes(i)));
        if (got.length && (!best || got.length > best.got.length)) best = {i, got};
      }
      if (!best) break;
      best.got.forEach(id => left.delete(id));
      plan.push(best);
    }
    const box = cover.filter(id => AS.byId.get(id).w.some(w => w.z === z.id && w.how === "src"));
    return {z, cover, plan, box};
  }).filter(r => r.cover.length).sort((a, b) => b.cover.length - a.cover.length || a.plan.length - b.plan.length);
  const any = ids.filter(id => AS.byId.get(id).anyZone && !AS.byId.get(id).zones.length);
  return {zones, any};
}
function asCondShort(x, z, i) {
  const ws = x.w.filter(w => w.z === z && (!i || (w.i && w.i.includes(i))));
  const out = [];
  const times = new Set(ws.map(w => w.t).filter(Boolean));
  if (times.size === 1) out.push(times.has("n") ? "🌙" : "☀");
  const fl = ws.find(w => w.how === "flower");
  if (fl && !fl.q.includes(0)) out.push(t("ast.lv_short", {n: fl.q[0]}));
  const p = ws.filter(w => w.p).map(w => w.p);
  if (p.length) {
    const lo = Math.max(...p.map(v => v[0])), hi = Math.max(...p.map(v => v[v.length - 1]));
    out.push(hi >= lo * 3 ? t("ast.better_lv2", {a: pct(lo), b: pct(hi)}) : pct(hi));
  }
  if (ws.some(w => w.if)) out.push("⚑");
  return out.join(" ");
}
function renderAsWish() {
  const want = [...asMarks.want].filter(id => AS.byId.has(id));
  const open = want.filter(id => !asMarks.found.has(id)), done = want.filter(id => asMarks.found.has(id));
  const chip = id => { const x = AS.byId.get(id); return `<span class="aschip">${asIcon(x)}<button class="linkbtn" data-asitem="${id}">${esc(x.name)}</button>
    <button class="sm" data-found="${id}" title="${esc(t("ast.found"))}" aria-label="${esc(t("ast.found_x", {x: x.name}))}">✓</button>
    <button class="sm x" data-unwant="${id}" title="${esc(t("ast.unwant"))}" aria-label="${esc(t("ast.unwant_x", {x: x.name}))}">✕</button></span>`; };
  if (!open.length) {
    $("#asWish").innerHTML = `<p class="empty">${esc(t("ast.wish_empty"))}</p><button class="sm" data-asview="items">${esc(t("ast.view.items"))} →</button>`;
  } else {
    const r = asWishRoute(open);
    const zoneHtml = r.zones.map((zr, k) => `<div class="flcard asroute${k === 0 ? " ok" : ""}">
      <div class="asislhead"><b>${esc(zr.z.name)}</b> <span class="have">${esc(t("ast.covers", {n: zr.cover.length, total: open.length}))}</span>${k === 0 ? ` <span class="crb mk">${esc(t("ast.best_zone"))}</span>` : ""}</div>
      ${zr.z.unlock ? `<p class="flmeta">🔒 ${esc(zr.z.unlock)}</p>` : ""}
      <ol class="asplan">${zr.plan.map(p => `<li><button class="linkbtn nm" data-isl="${p.i}">${esc(asIsl(p.i).name)}</button>${asIsl(p.i).visits ? ` <small class="empty">🔒 ${esc(t("ast.unlock_visits", {n: asIsl(p.i).visits}))}</small>` : ""}
        <div class="flmeta">${p.got.map(id => `${esc(AS.byId.get(id).name)} <span class="ascnd">${esc(asCondShort(AS.byId.get(id), zr.z.id, p.i))}</span>`).join(esc(t("list_sep")))}</div></li>`).join("")}</ol>
      ${zr.box.length ? `<p class="flmeta">🎁 ${esc(t("ast.box_items", {x: zr.box.map(id => AS.byId.get(id).name).join(t("list_sep"))}))}</p>` : ""}</div>`).join("");
    const anyHtml = r.any.length ? `<p class="flmeta">${esc(t("ast.any_items", {x: r.any.map(id => AS.byId.get(id).name).join(t("list_sep"))}))}</p>` : "";
    $("#asWish").innerHTML = `<div class="aschips">${open.map(chip).join("")}</div>
      <h3 class="flsp">${esc(t("ast.route_h"))}</h3><p class="empty"><small>${esc(t("ast.route_note"))}</small></p>
      <div class="flcards">${zoneHtml}</div>${anyHtml}`;
  }
  $("#asDone").innerHTML = done.length ? `<details><summary>${esc(t("ast.done_h", {n: done.length}))}</summary><div class="aschips">${done.map(id => {
    const x = AS.byId.get(id);
    return `<span class="aschip got">${asIcon(x)}<button class="linkbtn" data-asitem="${id}">${esc(x.name)}</button><button class="sm" data-found="${id}" title="${esc(t("ast.not_found"))}" aria-label="${esc(t("ast.not_found_x", {x: x.name}))}">↶</button></span>`;
  }).join("")}</div></details>` : "";
}
document.addEventListener("click", e => {
  const v = e.target.closest("[data-asview]"); if (v) asSetView(v.dataset.asview);
  const c = e.target.closest("[data-ascat]");
  if (c) { e.stopPropagation(); asOpenCatalog(+c.dataset.ascat); }
  const g = e.target.closest("[data-goastro]");
  if (g) { e.stopPropagation(); asOpenFromCatalog(+g.dataset.goastro); }
});
// каталог ↔ Астровояж
async function asOpenCatalog(id) {
  if (!CAT) await loadCatalog();
  const x = CAT && CAT.byId.get(id);
  if (x) openCatItem(x);
}
async function asOpenFromCatalog(id) {
  // окно закрывается через history.back() (см. openDialog) — ждём его, иначе «Назад» снимет запись новой вкладки
  const back = new Promise(ok => { addEventListener("popstate", ok, {once: true}); setTimeout(ok, 300); });
  $("#dlg").close();
  await back;
  switchTab("astro");
  await loadAstro();
  if (AS && AS.byId.has(id)) openAsItem(id);
}
