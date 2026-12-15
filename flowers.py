"""Вкладка «Цветы»: данные data/game/flowers.json на языке интерфейса и распознавание скриншотов с цветочными растениями
(режим «Объекты», панель посадки, рюкзак). Механика и что в ней точно/предположено — research/flowers/REPORT.md."""
import json
from pathlib import Path

import i18n
import petit_cook as pc
from recognize import SEEDLING, detect_tab

ROOT = Path(__file__).parent
F = json.loads((ROOT / "data" / "game" / "flowers.json").read_text(encoding="utf-8"))
VARIANT = {v["flower"]: v for v in F["variants"]}
STAGES = ("plant", "bud", "seedling", "seed", "flower")
# id предмета → (id цветка, стадия)
BY_ID = {v[k]: (v["flower"], k) for v in F["variants"] for k in STAGES if v.get(k)}
BY_NAME = {n: BY_ID[it["id"]] for n, it in pc.ITEMS.items() if it["id"] in BY_ID}
# Раскладка грядки (research/flowers/layouts.py): ряд «A B A B…», пустой ряд, ряд «B A B A…» — лучшая или почти лучшая во
# всех моделях появления ростка; мест для ростка на 10 клеток (шанс 1, модель «пара», соседство по сторонам): эта схема,
# одиночные грядки 2×10 и 2×5 с пустым кольцом
LAYOUT = {"rows": ["ABABAB", "......", "BABABA", "......"], "per10": 5.0, "per10_2x10": 4.6, "per10_2x5": 4.3}
_CACHE = {}


def colors(lang, cs):
    return [{"k": c, "name": i18n.g(lang, "fc", c) or c} for c in cs]


def data(lang):
    """Всё для раздела одним JSON: виды, цвета со стадиями, пары, правила. Мутации урожая (Сияющие) — в crops.py."""
    if lang in _CACHE:
        return _CACHE[lang]
    n = lambda i: i18n.name_id(lang, i) if i else None  # noqa: E731
    variants = []
    for v in F["variants"]:
        e = {k: v.get(k) for k in ("flower", "plant", "bud", "seedling", "seed", "species", "rank", "sell", "gen")}
        e.update(hybrid=bool(v.get("hybrid")), colors=colors(lang, v.get("colors", [])), mut=v.get("mut", []),
                 name=n(v["flower"]), rank_name=i18n.rank(lang, v.get("rank", 0)),
                 names={k: n(v.get(k)) for k in STAGES if v.get(k)})
        # EN-имена стадий — ключи инвентаря приложения (по ним считаем, что у пользователя есть)
        e["en"] = {k: i18n.g("en", "n", v[k]) for k in STAGES if v.get(k)}
        variants.append(e)
    out = {"species": [{"id": s["id"], "name": n(s["id"]) or s["en"], "variants": s["variants"]} for s in F["species"]],
           "variants": variants, "pairs": F["pairs"], "rules": F["rules"],
           "colors": {c["k"]: c["name"] for c in colors(lang, sorted({c for v in F["variants"] for c in v.get("colors", [])}))},
           "layout": LAYOUT, "seedling_name": i18n.t(lang, "fl.seedling"),
           "breeding_src": i18n.g(lang, "src", 183), "dig_src": i18n.g(lang, "src", 121),
           "meta": {"pairs_source": F["meta"]["pairs_source"], "pairs_fetched": F["meta"]["pairs_fetched"]}}
    if len(_CACHE) >= 3:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[lang] = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode()
    return _CACHE[lang]


def flower_of(name):
    """EN-имя предмета → {flower, stage} или None (не цветок). Общая иконка ростка — {stage: seedling, flower: None}."""
    if name == SEEDLING:
        return {"flower": None, "stage": "seedling"}
    f = BY_NAME.get(pc.canonical(name))
    return {"flower": f[0], "stage": f[1]} if f else None


def scan(im, db, flower_db):
    """→ (вид снимка: build | hotbar | inventory | None, ячейки по порядку). Квадратные ячейки — «Объекты» (вся база:
    там и мебель, и еда) или панель посадки (только цветы); иначе — кружки рюкзака."""
    kind, cells = pc.scan_squares(im, db, flower_db)
    if not kind:
        tab = detect_tab(im)
        if tab == "clothing":
            return None, []
        cells = pc.scan_image(im, db)
        kind = "inventory" if cells else None
        for i, c in enumerate(cells):
            c["row"], c["col"] = i // 4, i % 4  # в рюкзаке 4 столбца
    for c in cells:
        # ростки всех цветов нарисованы одинаково: в базе «Объектов» это 40 одинаковых шаблонов — сводим к одному
        if (f := flower_of(c["name"])) and f["stage"] == "seedling":
            c["name"], c["sure"] = SEEDLING, True
        c["flower"] = flower_of(c["name"])
        # неуверенная ячейка — цветок, только если и второй кандидат цветок (иначе это мебель/материал, похожий на семена)
        if c["flower"] and not c["sure"] and not all(flower_of(n) for n in c["candidates"][:2]):
            c["flower"] = None
        # семена в «Объектах» и на панели посадки не бывают: неуверенные «семена» там — мебель с похожей иконкой
        if c["flower"] and c["flower"]["stage"] == "seed" and kind != "inventory" and not c["sure"]:
            c["flower"] = None
    return kind, cells

