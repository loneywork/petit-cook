// Поиск с ранжированием: точное название → начало названия/слова → основа слова (рус.) → опечатка → подкатегория → «как получить».
// Объект поиска должен иметь поля _n/_ne (название на языке интерфейса и EN), _nw (слова названий), _t/_tw (подкатегория, вид…),
// _x/_xw (как получить, место, магазин…) — см. indexFields().
"use strict";

// NFKC (полноширинные и полуширинные знаки → обычные), нижний регистр, ё→е, катакана→хирагана,
// без диакритики у латиницы (é→e, ế→e; кириллица, кана и тайский не трогаются), без кавычек и скобок
function normQ(s) {
  return String(s ?? "").normalize("NFKC").toLowerCase().replace(/ё/g, "е")
    .replace(/[\u30a1-\u30f6]/g, c => String.fromCharCode(c.charCodeAt(0) - 0x60)).normalize("NFD").replace(/([a-z])[\u0300-\u036f]+/g, "$1").normalize("NFC")
    .replace(/[«»"“”„'’‘`()[\]{}:;,.!?№・、。「」『』（）【】〈〉＜＞!?]/g, " ").replace(/[-–—_/\\+×]/g, " ").replace(/\s+/g, " ").trim();
}
const words = s => s ? s.split(" ") : [];
// письменности без пробелов между словами: ищем по подстроке
const NOSPACE = /[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff\uac00-\ud7af\u0e00-\u0e7f]/;
const RU_END = /(ами|ями|ого|его|ому|ему|ыми|ими|иях|ах|ях|ой|ей|ую|юю|ая|яя|ое|ее|ые|ие|ый|ий|ов|ев|ам|ям|ом|ем|а|я|у|ю|ы|и|е|о|ь)$/;
function stem(w) {
  if (/[а-я]/.test(w)) { const s = w.replace(RU_END, ""); return s.length >= 4 && s !== w ? s : ""; }
  if (/^[a-z]+$/.test(w)) { const s = w.replace(/(ies|es|s)$/, m => m === "ies" ? "y" : ""); return s.length >= 4 && s !== w ? s : ""; }
  return "";
}
// короткая основа (3 буквы) у русских слов из 4–5 букв: «рыбы» → «рыб» (ищется только в начале слов из 4+ букв)
function shortStem(w) {
  if (w.length < 4 || w.length > 5 || !/^[а-я]+$/.test(w)) return "";
  const s = w.replace(RU_END, "");
  return s.length === 3 ? s : "";
}
// расстояние Дамерау — Левенштейна не больше 1
function lev1(a, b) {
  if (a === b) return true;
  const la = a.length, lb = b.length;
  if (Math.abs(la - lb) > 1) return false;
  let i = 0;
  while (i < la && i < lb && a[i] === b[i]) i++;
  if (la === lb) return a.slice(i + 1) === b.slice(i + 1) || (a[i] === b[i + 1] && a[i + 1] === b[i] && a.slice(i + 2) === b.slice(i + 2));
  return la > lb ? a.slice(i + 1) === b.slice(i) : a.slice(i) === b.slice(i + 1);
}

// опечатка соседней клавишей (QWERTY / ЙЦУКЕН) вероятнее случайной замены
const KB_ROWS = ["qwertyuiop", "asdfghjkl", "zxcvbnm", "йцукенгшщзх", "фывапролдж", "ячсмитьбю"];
const KB = {};
KB_ROWS.forEach((r, y) => [...r].forEach((c, x) => { KB[c] = [y % 3, x, y < 3 ? 0 : 1]; }));
function nearKeys(a, b) {
  if (a.length !== b.length) return false;
  const i = [...a].findIndex((c, k) => c !== b[k]);
  const p = KB[a[i]], q = KB[b[i]];
  return !!p && !!q && p[2] === q[2] && Math.abs(p[0] - q[0]) <= 1 && Math.abs(p[1] - q[1]) <= 1;
}

// поля поиска объекта: names — названия (интерфейс, EN), tags — подкатегория/вид, extra — «как получить», место…
function indexFields(o, names, tags, extra) {
  o._n = normQ(names[0]); o._ne = normQ(names[1] || "");
  o._nw = [...new Set(words(o._n).concat(words(o._ne)))];
  o._t = normQ(tags.filter(Boolean).join(" ")); o._tw = words(o._t);
  o._x = normQ(extra.filter(Boolean).join(" ")); o._xw = [...new Set(words(o._x))];
  return o;
}

// запрос → слова с основами и синонимами (I18N.syn: слово → [слова])
// ключи синонимов нормализуются как запрос (ё/е, катакана/хирагана, полноширинные знаки)
let SYN = null;
function prepQuery(q) {
  const n = normQ(q);
  if (!n) return null;
  if (!SYN) SYN = Object.fromEntries(Object.entries((window.I18N && I18N.syn) || {}).map(([k, v]) => [normQ(k), v]));
  const syn = SYN;
  const synOf = w => (syn[w] || syn[stem(w)] || []).map(normQ).filter(s => s && s !== w);
  // фраза целиком из синонимов («christmas tree»)
  const whole = n.includes(" ") ? synOf(n) : [];
  return {q: n, words: words(n).map(w => ({w, st: stem(w), ss: shortStem(w), ns: NOSPACE.test(w),
    syn: synOf(w).map(s => ({w: s, st: stem(s), ns: NOSPACE.test(s)}))})), whole};
}

// слово названия = основа + окончание («клубника» для основы «клубник», «strawberry» для «strawberry»)
const formOf = (t, st) => t.startsWith(st) && t.length <= st.length + 3;
// короткая основа — только у слов с той же основой («рыба», «рыбы» для «рыб»; не «пакет» для «пак»)
const shortForm = (t, ss) => t.length >= 4 && t.startsWith(ss) && t.replace(RU_END, "") === ss;
function wordScore(o, a) {
  const {w, st, ss, ns} = a;
  if (o._n === w || o._ne === w) return [100];
  if (o._nw.includes(w)) return [o._n.startsWith(w + " ") || o._ne.startsWith(w + " ") ? 90 : 85];
  if (o._n.startsWith(w) || o._ne.startsWith(w)) return [80];
  if (st && [o._n, o._ne].some(n => n && !n.includes(" ") && formOf(n, st))) return [75];
  if (o._nw.some(t => t.startsWith(w))) return [60];
  if (st && (o._n.startsWith(st) || o._ne.startsWith(st))) return [55];
  if (st && o._nw.some(t => t.startsWith(st))) return [50];
  if (ss && o._nw.some(t => shortForm(t, ss))) return [o._n.startsWith(ss) || o._ne.startsWith(ss) ? 49 : 47];
  if (ns && (o._n.includes(w) || o._ne.includes(w))) return [40];
  if (o._tw.some(t => t.startsWith(w) || (st && t.startsWith(st)) || (ss && shortForm(t, ss)))) return [25];
  if (w.length >= 4) {
    const ts = o._nw.filter(t => Math.abs(t.length - w.length) <= 1 && lev1(t, w));
    if (ts.length) {
      const near = ts.find(t => nearKeys(t, w)), t = near || ts[0];
      // исправленное слово — всё название или его начало: выше составных имён
      const bonus = o._n === t || o._ne === t ? 5 : o._n.startsWith(t + " ") || o._ne.startsWith(t + " ") ? 3 : 0;
      return [(near ? 22 : 20) + bonus, t];
    }
  }
  if (ns && o._t.includes(w)) return [18];
  if (w.length >= 3 && o._xw.some(t => t.startsWith(st || w))) return [15];
  if (w.length >= 5 && (o._n.includes(w) || o._ne.includes(w))) return [12];
  if (ns && o._x.includes(w)) return [8];
  return [0];
}

// подходящие объекты с оценкой (o._s); найденные только по опечатке — лишь если без опечаток ничего нет
function searchAll(items, qs) {
  const exact = [], typo = [];
  let best = null;
  for (const o of items) {
    const r = scoreItem(o, qs);
    if (!r.score) continue;
    o._s = r.score;
    if (r.typo) { typo.push(o); if (!best || r.score > best.s) best = {s: r.score, w: r.typo}; } else exact.push(o);
  }
  return exact.length ? {found: exact, typo: null} : {found: typo, typo: best && best.w};
}

// {score, typo: [запрос, найдено] | null}; 0 — объект не подходит (каждое слово запроса должно найтись)
function scoreItem(o, qs) {
  if (!qs) return {score: 1, typo: null};
  let total = 0, typo = null;
  for (const a of qs.words) {
    let [s, ty] = wordScore(o, a);
    for (const b of a.syn) {
      const [s2] = wordScore(o, b);
      if (s2 * 0.8 > s) { s = s2 * 0.8; ty = null; }
    }
    if (!s) {
      const alt = qs.whole.length && Math.max(...qs.whole.map(w => wordScore(o, {w, st: "", ns: NOSPACE.test(w)})[0])) * 0.8;
      return alt ? {score: alt, typo: null} : {score: 0, typo: null};
    }
    if (ty) typo = [a.w, ty];
    total += s;
  }
  return {score: total, typo};
}
