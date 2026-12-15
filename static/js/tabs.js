// petit-helper: компостер, подарки, меню на весь инвентарь, одежда, разбор.
"use strict";

// ---- компостер: «Заложить эту партию» → итог с «Отменить» и «Подобрать ещё партию» (следующий план — только по кнопке)
let compostPlan = null, compostDone = null, compostTimer = 0;
const CP_KEYS = ["#cpSize", "#cpKeep", "#cpNoRare", "#cpProtect"];
function initCompost() {
  CP_KEYS.forEach(id => { if (id in cpSaved) $(id)[$(id).type === "checkbox" ? "checked" : "value"] = cpSaved[id]; });
  setOn($("#fert"), b => b.dataset.t === state.compostTarget);
  CP_KEYS.forEach(id => $(id).onchange = () => { compostDone = null; saveCompostSettings(); loadCompost(); });
}
$("#fert").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  state.compostTarget = b.dataset.t;
  setOn($("#fert"), x => x === b);
  saveCompostSettings();
  compostDone = null; loadCompost();
};
function saveCompostSettings() {
  const o = {target: state.compostTarget};
  CP_KEYS.forEach(id => { o[id] = $(id).type === "checkbox" ? $(id).checked : $(id).value; });
  localStorage.setItem("compost", JSON.stringify(o));
}
const r1 = x => Math.round(x * 10) / 10;
const hm = minutes => { const h = Math.floor(minutes / 60), m = minutes % 60; return m ? t("time_hm", {h, m}) : t("time_h", {h}); };
const pickName = p => label(p.name) !== p.name ? label(p.name) : p.loc || p.name;
async function loadCompost() {
  $("#cpFarmNote").innerHTML = `${esc(t("farm_note", {n: state.farmLevel}))} <button class="sm linkbtn" data-goto="settings">${esc(t("change"))}</button>`;
  if (compostDone) {
    const c = compostDone;
    $("#cpResult").innerHTML = `<div class="cpdone"><p class="status ok">${esc(t("cp_done_sum", {n: c.n, x: c.names, bags: c.bags, time: hm(c.minutes)}))}</p>
      <button id="cpUndo">${esc(t("undo"))}</button> <button class="primary" id="cpNext">${esc(t("cp_next"))}</button></div>`;
    $("#cpUndo").onclick = () => undoHistory(c.id);
    $("#cpNext").onclick = () => { compostDone = null; loadCompost(); };
    return;
  }
  const inv = inventory();
  if (!Object.keys(inv).length) { $("#cpResult").innerHTML = pasteFirst(); return; }
  let res;
  try {
    res = await api("/compost", {
      inventory: inv, target: state.compostTarget, size: Math.min(50, Math.max(1, +$("#cpSize").value || 50)),
      keep: Math.max(0, +$("#cpKeep").value || 0), no_rare: $("#cpNoRare").checked, protect_food: $("#cpProtect").checked,
      level: +state.level || null, missing_neighbors: state.missingNeighbors, farm_level: state.farmLevel});
  } catch (e) { failBox($("#cpResult"), e, loadCompost); return; }
  if (compostDone) return;
  compostPlan = res;
  const tg = state.compostTarget, ib = res.inventory_by_bar;
  const head = `<p>${esc(t("cp_inv", {y: ib.yield, v: ib.vigor, m: ib.maturity}))}
    ${res.protected ? esc(t("cp_protected", {n: res.protected})) : ""}</p>`;
  if (!res.picks.length) {
    $("#cpResult").innerHTML = head + `<p class="status warn">${esc(t("cp_none", {x: t("bar." + tg)}))}</p>`;
    return;
  }
  $("#cpResult").innerHTML = head + `
    <div class="cp-list">${res.picks.map(p => `<div class="it"><img src="${iconUrl(p.name)}" alt="" onerror="this.style.visibility='hidden'">
      <span title="${esc(p.name)}"><b>×${p.count}</b> ${esc(pickName(p))} <span class="empty">· ${esc(t("ck." + p.kind))}</span></span></div>`).join("")}</div>
    <p>${t("cp_put", {n: res.count, bags: esc(t("bags_n", {n: res.bags})), time: esc(hm(res.minutes))})}
      (${esc(t("cp_weight", {w: r1(res.score)}) + (res.bags < res.cap ? t("cp_to_cap", {cap: t("bags_n", {n: res.cap}), goal: res.score_goal}) : t("cp_cap")))})</p>
    <p>${t("cp_expected", {a: esc(t("fert.yield")), y: res.shares.yield, b: esc(t("fert.vigor")), v: res.shares.vigor,
                           c: esc(t("fert.maturity")), m: res.shares.maturity, n: res.expected})}
      <span class="empty">N ${r1(res.totals.vigor)} · P ${r1(res.totals.maturity)} · K ${r1(res.totals.yield)}</span></p>
    ${!res.bonus_ok ? `<p class="status warn">${esc(t("cp_nobonus"))}</p>` : ""}
    ${res.farm_level < res.unlock_level ? `<p class="status warn">${esc(t("cp_locked", {n: res.unlock_level}))}</p>` : ""}
    <button class="primary" id="cpDone">${esc(t("cp_do"))}</button>`;
  const btn = $("#cpDone");
  // защита от двойного нажатия: кнопка доступна через секунду после показа плана
  if (Date.now() - (loadCompost.lastDone || 0) < 1000) { btn.disabled = true; setTimeout(() => { btn.disabled = false; }, 1000); }
  btn.onclick = () => {
    if (btn.disabled || compostDone) return;
    btn.disabled = true;
    const plan = compostPlan, picks = [];
    plan.picks.forEach(p => { for (let i = 0; i < p.count; i++) picks.push(p.name); });
    const names = plan.picks.slice(0, 4).map(p => `${pickName(p)} ×${p.count}`).join(t("list_sep")) + (plan.picks.length > 4 ? "…" : "");
    const id = pushHistory({k: "compost", n: plan.count}, picks);
    compostDone = {id, n: plan.count, bags: plan.bags, minutes: plan.minutes, names};
    loadCompost.lastDone = Date.now();
    clearTimeout(compostTimer);
    compostTimer = setTimeout(() => { if (compostDone && compostDone.id === id) { compostDone = null; if (state.tab === "compost") loadCompost(); } }, 60000);
    recalc(); loadCompost();
  };
}

// ---- подарки
let giftDay = "", lastGiftPlan = [];
function fmtBirthday(b) {
  const m = /^(\d\d)-(\d\d)$/.exec(b || "");
  return m ? new Intl.DateTimeFormat(LOCALE, {day: "numeric", month: "long", timeZone: "UTC"}).format(Date.UTC(2000, +m[1] - 1, +m[2])) : b;
}
const cookableDish = name => lastResult && lastResult.all.find(d => d.name === name && canCook(d));
function renderGiftPlan(plan) {
  lastGiftPlan = plan;
  const done = plan.filter(e => state.gifted[e.neighbor] === giftDay).length;
  $("#giftDay").textContent = t("gp_note", {a: done, b: plan.length});
  $("#giftPlan").innerHTML = plan.map((e, i) => {
    const c = e.choice, gifted = state.gifted[e.neighbor] === giftDay;
    const img = c && c.icon ? `<img src="${iconUrl(c.name)}" alt="">` : `<span class="noimg"></span>`;
    const what = c ? `${c.verdict === "love" ? "❤" : "👍"} ${esc(c.loc || label(c.name))}${c.cook ? ` <small>${esc(t("cook_first"))}</small>` : ""}${
        c.why && c.why.length ? ` <small>· ${esc(list(c.why))}</small>` : ""}` : `<span class="empty">${esc(t("nothing_fits"))}</span>`;
    const dish = c && c.cook ? cookableDish(c.name) : null;
    const btn = gifted ? `<button class="sm" data-ungift="${i}">${esc(t("gifted_undo"))}</button>`
      : !c ? "" : c.cook ? (dish ? `<button class="sm primary" data-gift="${i}">${esc(t("gift_cook_btn"))}</button>` : `<button class="sm" data-gift="${i}">${esc(t("gift_btn"))}</button>`)
      : `<button class="sm primary" data-gift="${i}">${esc(t("gift_btn"))}</button>`;
    return `<div class="pl ${gifted ? "done" : ""}">${img}<div class="txt"><div class="who">${e.birthday_today ? "🎂 " : ""}${esc(e.loc || e.neighbor)}</div>
      <div class="what">${what}</div></div>${btn}</div>`;
  }).join("");
}
$("#giftPlan").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.gift !== undefined) {
    const p = lastGiftPlan[+b.dataset.gift], c = p.choice;
    const dish = c.cook ? cookableDish(c.name) : null;
    // одна запись журнала: подарок (и блюдо, если его сначала приготовили)
    const picks = dish ? dish.picks.map(x => x.name) : c.cook ? [] : [c.name];
    b.disabled = true;
    state.gifted[p.neighbor] = giftDay; saveGifted();
    const id = pushHistory({k: "gift", nb: p.neighbor, x: c.name, day: giftDay, cooked: !!dish}, picks);
    toast(t(dish ? "gift_cook_toast" : "gift_toast", {nb: p.loc || p.neighbor, x: c.loc || label(c.name)}), () => undoHistory(id));
    recalc();
  } else if (b.dataset.ungift !== undefined) {
    const p = lastGiftPlan[+b.dataset.ungift];
    const h = [...state.history].reverse().find(x => x.h && x.h.k === "gift" && x.h.nb === p.neighbor && x.h.day === giftDay);
    if (h) undoHistory(h.id);
    else { delete state.gifted[p.neighbor]; saveGifted(); recalc(); }
  }
};
// ответ /gifts для текущего инвентаря (сбрасывается в recalc); нужен и каталогу («ещё можно приготовить для …»)
let giftsData = null;
async function fetchGifts() {
  giftsData = await api("/gifts", {
    inventory: inventory(), level: +state.level || null, missing_neighbors: state.missingNeighbors,
    gifted: Object.keys(state.gifted).filter(n => state.gifted[n] === giftDay)});
  return giftsData;
}
async function loadGifts() {
  const inv = inventory();
  if (!Object.keys(inv).length) { $("#giftList").innerHTML = pasteFirst(); $("#giftPlan").innerHTML = ""; return; }
  let res;
  try { res = await fetchGifts(); } catch (e) { failBox($("#giftList"), e, loadGifts); return; }
  if (res.day !== giftDay && giftDay) { giftDay = res.day; return loadGifts(); }
  giftDay = res.day;
  renderGiftPlan(res.plan);
  const chip = (x, cls, cook) => `<span class="ing ${cls}" title="${esc(x.name)}">${
      x.dish ? `<img src="/dish?name=${encodeURIComponent(x.name)}" alt="" onerror="this.remove()">` : (x.icon ? `<img src="${iconUrl(x.name)}" alt="">` : "")
    }${esc(x.loc || label(x.name))}${x.count ? ` ×${x.count}` : ""}${cook ? ` <small>${esc(t("to_cook"))}</small>` : ""}${
      x.why && x.why.length ? ` <small>· ${esc(list(x.why))}</small>` : ""}</span>`;
  const block = (title, items) => items ? `<div><h4>${esc(title)}</h4><div class="chips">${items}</div></div>` : "";
  $("#giftList").innerHTML = res.neighbors.map(n => {
    const love = n.love_have.map(x => chip(x, "love")).join("") + n.love_cook.map(x => chip(x, "love", true)).join("");
    const like = n.like_have.slice(0, 12).map(x => chip(x, "like")).join("") + n.like_cook.slice(0, 8).map(x => chip(x, "like", true)).join("");
    const bad = n.dislike_have.slice(0, 10).map(x => chip(x, "bad")).join("");
    const empty = !love && !like ? `<div class="empty">${esc(t("gn_empty"))}</div>` : "";
    const en = n.loc && n.loc !== n.name;
    return `<div class="nb">
      <div class="nm"${en && LANG !== "ru" ? ` title="${esc(n.name)}"` : ""}>${esc(n.loc || n.name)} ${en && LANG === "ru" ? `<small>${esc(n.name)}</small>` : ""}
        ${n.birthday ? `<small>· 🎂 ${esc(fmtBirthday(n.birthday))}</small>` : ""}</div>
      ${block(t("b.love"), love)}
      ${block(t("b.like"), like)}
      ${empty}
      ${block(t("b.bad"), bad)}
      <div class="pref">${esc(t("pref_love", {x: list(n.loves.map(l => l.loc || l.name)) || "—"}))}<br>
        ${esc(t("pref_like", {x: list(n.likes) || "—"}))}<br>${esc(t("pref_dislike", {x: list(n.dislikes) || "—"}))}</div>
    </div>`;
  }).join("") || `<div class="empty">${esc(t("gn_none"))} <button class="sm" data-goto="settings">${esc(t("tab.settings"))}</button></div>`;
}

// ---- меню на весь инвентарь: можно отметить одну строку («✓ ×N») или всё меню
let lastMenu = null;
$("#menuBtn").onclick = () => {
  const p = $("#menuPanel");
  if (!p.classList.contains("hidden")) { p.classList.add("hidden"); return; }
  p.classList.remove("hidden"); loadMenu();
};
$("#menuMax").onchange = loadMenu;
async function loadMenu() {
  const inv = inventory(), panel = $("#menuPanel");
  if (!Object.keys(inv).length) { panel.innerHTML = `<div class="empty">${esc(t("menu_paste"))}</div>`; return; }
  let res;
  try {
    res = await api("/menu", {
      inventory: inv, level: +state.level || null, missing_neighbors: state.missingNeighbors, kitchen: state.kitchen,
      only_learned: state.onlyLearned, learned: [...state.learned], max_same: +$("#menuMax").value || null});
  } catch (e) { failBox(panel, e, loadMenu); return; }
  lastMenu = res;
  if (!res.count) { panel.innerHTML = `<div class="empty">${esc(t("menu_none"))}</div>`; return; }
  panel.innerHTML = `<div><b>${esc(t("menu_head", {n: res.count, s: res.strength}))}</b>
      <span class="empty">${esc(t("menu_note"))}</span></div>
    ${res.dishes.map((d, i) => `<div class="menu-row">${d.icon ? `<img src="/dish?name=${encodeURIComponent(d.name)}" alt="">` : "<span></span>"}
      <b class="cnt">×${d.count}</b><div class="mn"><b>${esc(d.loc || d.name)}</b> <span class="empty">· ${esc(d.kitchen || "")} · ${esc(t("strength", {n: d.strength}))}</span>
      <div class="chips">${picksHtml(d.picks[0])}</div>${d.count > 1 && JSON.stringify(d.picks[0]) !== JSON.stringify(d.picks[d.count - 1]) ? `<small class="empty">${esc(t("menu_varies"))}</small>` : ""}</div>
      <button class="sm cook" data-mrow="${i}" title="${esc(t("menu_row_title"))}">✓ ×${d.count}</button></div>`).join("")}
    <div><button class="primary" id="menuDone">${esc(t("menu_done"))}</button> <button id="menuClose">${esc(t("collapse"))}</button></div>`;
  $("#menuClose").onclick = () => panel.classList.add("hidden");
  $("#menuDone").onclick = () => {
    const picks = [];
    lastMenu.dishes.forEach(d => d.picks.forEach(p => p.forEach(x => picks.push(x.name))));
    $("#menuDone").disabled = true;
    const id = pushHistory({k: "menu", n: lastMenu.count}, picks);
    panel.classList.add("hidden");
    toast(t("menu_toast", {n: lastMenu.count}), () => undoHistory(id));
    recalc();
  };
}
$("#menuPanel").addEventListener("click", e => {
  const b = e.target.closest("[data-mrow]"); if (!b || !lastMenu) return;
  e.stopPropagation();
  const d = lastMenu.dishes[+b.dataset.mrow];
  b.disabled = true;
  const id = pushHistory({k: "dish", name: d.name, n: d.count}, d.picks.flat().map(x => x.name));
  toast(t("cooked_toast", {x: (d.loc || d.name) + (d.count > 1 ? ` ×${d.count}` : "")}), () => undoHistory(id));
  recalc();
});

// ---- одежда
async function loadClothing() {
  const inv = inventory();
  const cl = Object.fromEntries(Object.entries(inv).filter(([n]) => n.startsWith("cloth:")));
  let res;
  try { res = await api("/clothing", {inventory: cl}); } catch (e) { failBox($("#clList"), e, loadClothing); return; }
  const have = res.unlock_have, need = res.unlock_need;
  $("#clNote").textContent = res.items.length ? t("cl_note", {n: res.items.length}) : "";
  $("#clUnlock").innerHTML = `<div><b>${esc(t("cl_unlock", {have, need}))}</b>
      <span class="empty">${esc(t("cl_unlock_note"))}</span></div>
    ${have < need ? `<div>${esc(t("cl_need", {n: need - have}))}</div>` : `<div style="color:var(--ok)">${esc(t("cl_done"))}</div>`}
    ${res.items.length ? `<div>${t("cl_total", {n: res.tokens_total, m: res.tokens_spare})}</div>` : ""}`;
  if (!res.items.length) { $("#clList").innerHTML = `<div class="empty">${esc(t("cl_none2"))} <button class="pick sm">${esc(t("pick_files"))}</button></div>`; return; }
  $("#clList").innerHTML = `<table class="tri"><thead><tr><th>${esc(t("th.item"))}</th><th>${esc(t("th.trade"))}</th><th>${esc(t("th.nb"))}</th></tr></thead><tbody>
    ${res.items.map(r => {
      const trade = r.can_trade_in
        ? `<span class="rec rec-${r.trade_uncertain ? "keep" : "sell"}">${esc(t("tokens_n", {n: r.tokens}))}</span>${r.trade_uncertain ? `<span class="sub">${esc(t("trade_unsure"))}</span>` : ""}`
        : `<span class="rec rec-keep">${esc(t("no"))}</span><span class="sub">${esc(r.paid ? t("paid_item") : (r.trade_reason || ""))}</span>`;
      const nb = r.neighbor_versions.length
        ? r.neighbor_versions.map(v => `<span class="rec rec-gift">${esc(t("yes") + (v.token_price ? t("nb_price_s", {n: v.token_price}) : ""))}</span>
            <span class="sub">${esc(t("sizes_s", {x: v.sizes.join("/")}) + (v.sizes.length && !v.sizes.includes("L") ? t("not_for_L") : "") + (r.counts_for_unlock ? t("in_counter") : ""))}</span>`).join("")
        : `<span class="sub">${esc(t("no_nb"))}</span>`;
      return `<tr><td>${r.icon ? `<img src="${iconUrl(r.name)}" alt="">` : ""}<b>${esc(r.loc)}</b>${r.count > 1 ? ` ×${r.count}` : ""}
          <div class="sub">${esc([r.slot, r.rarity, ...(r.sources || [])].filter(Boolean).join(" · "))}</div></td>
        <td>${trade}</td><td>${nb}</td></tr>`;
    }).join("")}</tbody></table>`;
}

// ---- разбор инвентаря
let lastTriage = null;
$("#triFilter").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  state.triFilter = b.dataset.f;
  setOn($("#triFilter"), x => x === b);
  renderTriage();
};
async function loadTriage() {
  const inv = inventory();
  if (!Object.keys(inv).length) { $("#triList").innerHTML = pasteFirst(); return; }
  try {
    lastTriage = await api("/triage", {inventory: inv, level: +state.level || null, missing_neighbors: state.missingNeighbors,
      only_learned: state.onlyLearned, learned: [...state.learned]});
  } catch (e) { failBox($("#triList"), e, loadTriage); return; }
  renderTriage();
}
function renderTriage() {
  if (!lastTriage) return;
  const rows = lastTriage.items.filter(r => !state.triFilter || r.rec === state.triFilter);
  const total = lastTriage.items.reduce((a, r) => a + r.value, 0);
  // одна колонка «Совет»: рекомендация и пояснение, остальное (блюда, соседи, мастерская…) — под «Ещё»
  $("#triList").innerHTML = `<p class="empty" style="margin:0 0 8px">${esc(t("tri_total", {n: lastTriage.items.length, v: total}))}</p>
    <table class="tri"><thead><tr><th>${esc(t("th.item"))}</th><th>${esc(t("th.advice"))}</th><th class="num">${esc(t("th.price"))}</th></tr></thead><tbody>
    ${rows.map(r => {
      const more = [r.cook.length ? t("tri_cook", {x: list(r.cook.slice(0, 3))}) : "", r.likes.length ? t("tri_likes", {x: list(r.likes.slice(0, 3))}) : "",
        r.diy ? t("tri_diy", {n: r.diy}) : "", r.compost ? t("tri_compost", {x: r.compost}) : "",
        r.aleo.length ? t("tri_aleo", {x: list(r.aleo)}) : ""].filter(Boolean).join(" · ");
      return `<tr><td>${r.icon ? `<img src="${iconUrl(r.name)}" alt="">` : ""}<b>${esc(r.loc || r.name)}</b> ×${r.count}</td>
        <td><span class="rec rec-${r.rec}">${esc(t("rec." + r.rec))}</span><span class="sub">${esc(r.rec_text)}</span>
          ${r.rec === "compost" ? `<button class="sm linkbtn" data-goto="compost">${esc(t("to_compost"))}</button>` : ""}
          ${more ? `<details class="trimore"><summary>${esc(t("th.more"))}</summary><span class="sub">${esc(more)}</span></details>` : ""}</td>
        <td class="num">${r.value ? esc(num(r.value)) : "—"}</td></tr>`;
    }).join("")}</tbody></table>`;
}
