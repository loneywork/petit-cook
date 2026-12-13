"""Petit Planet: по скриншотам инвентаря показывает, какие блюда можно приготовить.

Данные — data/game/* (собираются tools/build_game_data.py из датамайна клиента live_1.0).
"""
import argparse
import itertools
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path


from recognize import DATA, IconDB, cell_patch, detect_tab, find_cells, imread, read_count, ring_color

GAME = DATA / "game"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


ITEMS = load(GAME / "items.json")
RECIPES = load(GAME / "recipes.json")
TAGS_RU_GAME = load(GAME / "tags_ru.json")
ALIASES = {a: n for n, v in ITEMS.items() for a in v.get("aliases") or []}

# русские имена: предметы и блюда из клиента; запасной словарь — tools/pipeline/build_ru.py
RU = {**(load(DATA / "ru_game.json") if (DATA / "ru_game.json").exists() else {}),
      **{n: v["ru"] for n, v in ITEMS.items() if v.get("ru")},
      **{r["name"]: r["ru"] for r in RECIPES if r.get("ru")}}


def ru(name):
    return RU.get(name, name)


QUALITY_TAG = {"Rare": "Premium", "Stellar": "Prime"}
QUALITY_RU = {"Rare": "редкое", "Stellar": "особое"}
TAG_RU = {
    "Fish": "рыба", "Freshwater Fish": "речная рыба", "Saltwater Fish": "морская рыба", "Seafood": "морепродукты",
    "Shrimp": "креветка", "Lobster": "лобстер", "Crab": "краб", "Shellfish": "моллюск", "Crayfish": "речной рак",
    "Sea Urchin (Type)": "морской ёж", "Hermit Crab (Type)": "рак-отшельник", "Fruit": "фрукт",
    "Red Fruit": "красный фрукт", "Yellow Fruit": "жёлтый фрукт", "Green Fruit": "зелёный фрукт", "Blue Fruit": "синий фрукт",
    "Vegetable": "овощ", "Red Vegetable": "красный овощ", "Yellow Vegetable": "жёлтый овощ",
    "Green Vegetable": "зелёный овощ", "Purple Vegetable": "фиолетовый овощ", "Grain": "зерновые", "Mushroom": "гриб",
    "Flower": "цветок", "Produce": "растительный продукт", "Meat (Type)": "мясное (рыба, морепродукты, мясо, яйца, молоко)",
    "Meat": "мясо", "Egg": "яйцо", "Milk": "молоко", "Bamboo Shoot": "побег бамбука",
}
KITCHEN_RU = {"Cooking Pot": "кастрюля", "Oven": "духовая печь", "Blender": "блендер"}
CATEGORY_RU = {"Simple": "простое", "Signature": "фирменное", "Banquet": "банкетное", "Secret": "секретное",
               "Freestyle": "«по вдохновению»", "Miracle Feast": "чудо-пир", "Mysterious": "неудачное"}
DISH_TYPE_RU = {"Drink": "напиток", "Dessert": "десерт", "Grilled Dish": "блюдо на гриле", "Main Dish": "основное блюдо",
                "Stir-Fry": "жаркое", "Soup": "суп", "Fried Food": "жареное", "Stew": "тушёное"}

# неуверенное распознавание: лучший кандидат далеко или второй почти так же близок (пороги — в recognize.py)
from recognize import MAX_DIST, MIN_RATIO  # noqa: E402 — пороги в масштабе расстояний recognize.py


def canonical(name):
    """Старые (бета/вики) имена → имена v1.0."""
    return name if name in ITEMS else ALIASES.get(name, name)


def is_food(name):
    v = ITEMS.get(name)
    return bool(v) and "Ingredients" in v["tags"]


def cook_key(name):
    v = ITEMS.get(name)
    return (tuple(v["tags"]), v["quality"]) if v else None


# ---------- распознавание ----------

def classify(db, patch, bg):
    res = db.match(patch, bg, top=3)
    names = [(d, canonical(n)) for d, n in res]
    d1, best = names[0]
    close = [n for d, n in names if d <= d1 * MIN_RATIO]
    sure = bool(d1 <= MAX_DIST) and (len(close) == 1 or len({cook_key(n) for n in close}) == 1)
    return {"name": best, "sure": sure, "candidates": [n for _, n in names]}


def scan_image(im, db, clothing=False):
    """Ячейки одного скриншота: название, количество, уверенность, кандидаты, рамка и сам образец.
    clothing=True — вкладка «Одежда»: db — база одежды, счётчиков на ячейках нет (каждая ячейка — одна вещь)."""
    out = []
    for x, y, r in find_cells(im):
        patch, bg = cell_patch(im, x, y, r), ring_color(im, x, y, r)
        out.append({**classify(db, patch, bg), "count": 1 if clothing else int(read_count(im, x, y, r)),
                    "box": (int(x), int(y), int(r)), "patch": patch, "bg": [float(v) for v in bg], "clothing": clothing})
    return out


def merge_shots(shots):
    """Одна ячейка может попасть на два скриншота при прокрутке: объединяем пары (название, количество) как мультимножества."""
    merged = {}
    for shot in shots:
        for key, k in Counter(shot).items():
            merged[key] = max(merged.get(key, 0), k)
    inv = Counter()
    for (name, cnt), k in merged.items():
        inv[name] += cnt * k
    return inv


def recognize(paths, db):
    shots, unsure = [], []
    for p in paths:
        im = imread(p)
        if im is None:
            sys.exit(f"не открыть {p}")
        cells = scan_image(im, db) if detect_tab(im) != "clothing" else []
        if not cells:
            print(f"{p}: не нашёл ячеек инвентаря", file=sys.stderr)
        shots.append([(c["name"], c["count"]) for c in cells if c["sure"]])
        unsure += [(p, c["name"], c["candidates"][1:], c["count"]) for c in cells if not c["sure"]]
    return merge_shots(shots), unsure


# ---------- рецепты ----------

def fits(name, slot):
    """Подходит ли предмет в слот. Качество в слоте — точное (Stellar не идёт в Rare-слот)."""
    if "item" in slot:
        return name == slot["item"]
    v = ITEMS.get(name)
    if not v:
        return False
    tags = set(v["tags"])
    return any(all(t in tags for t in a["tags"]) and (not a["quality"] or QUALITY_TAG[a["quality"]] in tags)
               for a in slot.get("alts", []))


def recipe_source(r):
    """Как получить рецепт — по-русски."""
    h = r.get("how_to_get") or ""
    cat = CATEGORY_RU.get(r["category"], "")
    if m := re.match(r"Chef Level (\d+)", h):
        return (f"{cat.capitalize()} блюдо — сам изучаешь с {m.group(1)} уровня готовки: в посуде выбери неизученный "
                f"рецепт → «Изучение блюда» (или положи эти ингредиенты в режиме «По вдохновению»)")
    if h.startswith("Freestyle"):
        return "Готовка «По вдохновению» (открывается с 3 уровня готовки): положи подходящие продукты"
    if h.startswith("Failed cooking"):
        return "Получается при неудачной готовке — если ингредиенты не подходят ни под один рецепт"
    if h.startswith("Spoiled"):
        return "В это превращается любое блюдо, когда истекает срок хранения"
    if h == "Known from the start":
        return "Известен с самого начала игры"
    if m := re.match(r"Taught by Manna: reward for (\d+) win", h):
        return f"Манна: награда за {m.group(1)} побед в её мини-игре (особые занятия с соседом)"
    if m := re.match(r"Taught by (\w+) \(Bond Level (\d+)", h):
        return f"Научит сосед {ru(m.group(1))} на {m.group(2)} уровне дружбы (лучшие друзья)"
    if m := re.match(r"(?:Taught by (\w+) \(Neighbor Event Reward\)|Neighbor Event Reward \(petitplanet\.wiki: (\w+)\))", h):
        return f"Награда за событие соседа {ru(m.group(1) or m.group(2))}"
    if m := re.match(r"Birthday letter from (\w+)", h):
        return f"Придёт в письме от {ru(m.group(1))} на твой день рождения"
    if m := re.match(r"Memo Task Reward: quest '(.+)'", h):
        return f"Награда за задание из блокнота «{m.group(1)}»"
    if m := re.match(r"Event (.+?): quest '(.+)'", h):
        return f"Событие «{m.group(1)}», задание «{m.group(2)}»"
    if m := re.match(r"PuffPost letter '(.+?)' from (.+?) \(", h):
        return f"Письмо «{m.group(1)}» от {m.group(2)} в почте"
    if m := re.match(r"Miracle Feast: chance to get instead of any (.+?) dish", h):
        return (f"Может выпасть вместо любого блюда типа «{DISH_TYPE_RU.get(m.group(1), m.group(1))}» "
                f"(с 4 уровня готовки; шанс растёт с уровнем и числом приготовлений)")
    return h or "Источник пока неизвестен"


def recipes():
    out = []
    for r in RECIPES:
        out.append({**r, "source": recipe_source(r), "neighbor": r.get("teacher"),
                    "freestyle": r["category"] == "Freestyle", "hidden_slots": not r["slots"]})
    return out


def assign(slots, inv):
    """Подбор предметов в слоты; сначала самые узкие слоты, внутри — самое дешёвое и обильное."""
    order = sorted(range(len(slots)), key=lambda i: sum(1 for n in inv if fits(n, slots[i])))
    left = dict(inv)
    pick = [None] * len(slots)

    def go(k):
        if k == len(order):
            return True
        i = order[k]
        cands = sorted((n for n, c in left.items() if c > 0 and fits(n, slots[i])),
                       key=lambda n: (ITEMS[n]["quality"] if n in ITEMS else 0, -left[n]))
        for n in cands:
            left[n] -= 1
            pick[i] = n
            if go(k + 1):
                return True
            left[n] += 1
        return False

    return pick if go(0) else None


def times(slots, inv):
    inv, n = dict(inv), 0
    while n < 99 and (p := assign(slots, inv)):
        for x in p:
            inv[x] -= 1
        n += 1
    return n


def slot_text(slot):
    if "item" in slot:
        return ru(slot["item"]).lower()
    parts = []
    for a in slot["alts"]:
        words = " + ".join(TAG_RU.get(t) or ru(t).lower() for t in a["tags"])
        parts.append(f"{words} [{QUALITY_RU[a['quality']]}]" if a["quality"] else words)
    return " или ".join(parts)


def missing_slots(slots, inv):
    """Слоты, которые не заполнить: ищем наибольшее подмножество слотов, которое заполняется."""
    n = len(slots)
    for size in range(n, -1, -1):
        for keep in itertools.combinations(range(n), size):
            if assign([slots[i] for i in keep], inv):
                return [slots[i] for i in range(n) if i not in keep]
    return slots


def blocked(r, level, missing_neighbors):
    if not r.get("released", True):
        return "пока не вышло в игре (есть только в файлах клиента)"
    if level and r["level"] and r["level"] > level:
        return f"нужен {r['level']} уровень готовки"
    if r["neighbor"] and r["neighbor"] in missing_neighbors:
        return f"учит сосед {ru(r['neighbor'])}, его у тебя нет"
    return None


def cook(inv, level=None, missing_neighbors=()):
    """Статус всех рецептов: можно ли приготовить, чего не хватает, что мешает получить рецепт."""
    food = {canonical(n): c for n, c in inv.items() if c > 0}
    out = []
    for r in recipes():
        st = {"recipe": r, "blocked": blocked(r, level, set(missing_neighbors)), "picks": None, "times": 0, "missing": []}
        if r["slots"]:
            if p := assign(r["slots"], food):
                st["picks"], st["times"] = p, times(r["slots"], food)
            else:
                st["missing"] = missing_slots(r["slots"], food)
        out.append(st)
    out.sort(key=lambda t: -(t["recipe"]["strength"] or 0))
    return out


def can_almost(status):
    usable = [t for t in status if not t["blocked"] and t["recipe"]["slots"]]
    can = [(t["recipe"], t["picks"], t["times"]) for t in usable if t["picks"]]
    almost = [(t["recipe"], t["missing"][0]) for t in usable if not t["picks"] and len(t["missing"]) == 1]
    return can, almost


# ---------- командная строка ----------

SHOT_DIRS = [Path.home() / "Изображения" / "Screenshots", Path.home() / "Pictures" / "Screenshots",
             Path.home() / "Изображения", Path.home() / "Рабочий стол"]


def recent_screens(minutes=20):
    now = time.time()
    found = []
    for d in SHOT_DIRS:
        if d.is_dir():
            found += [p for p in d.glob("*.png") if now - p.stat().st_mtime < minutes * 60]
    return sorted(set(found), key=lambda p: p.stat().st_mtime)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("screens", nargs="*", type=Path,
                    help="скриншоты вкладок инвентаря (по умолчанию — снятые за последние 20 минут)")
    ap.add_argument("--level", type=int, help="твой уровень готовки (скрыть рецепты выше)")
    ap.add_argument("--add", action="append", default=[], metavar="НАЗВАНИЕ=N",
                    help="добавить то, чего нет на скриншотах (например Meat=3)")
    ap.add_argument("--inventory", action="store_true", help="показать распознанный инвентарь")
    a = ap.parse_args()

    screens = a.screens or recent_screens()
    if not screens:
        sys.exit("Нет скриншотов: сделай Print Screen вкладок инвентаря или укажи файлы.")
    print("Скриншоты:", ", ".join(p.name for p in screens), "\n")
    inv, unsure = recognize(screens, IconDB())
    for s in a.add:
        n, _, c = s.partition("=")
        inv[canonical(n.strip())] += int(c or 1)

    if a.inventory:
        print("Инвентарь:")
        for n, c in sorted(inv.items(), key=lambda t: ru(t[0])):
            print(f"  {ru(n)} ×{c}" + ("" if is_food(n) else "  (не еда)"))
        print()
    if unsure:
        print("Не распознал уверенно (в расчёт не вошли, можно добавить через --add):")
        for p, best, alt, c in unsure:
            print(f"  {p.name}: похоже на {ru(best)} ×{c} (или {', '.join(map(ru, alt))})")
        print()

    can, almost = can_almost(cook(inv, a.level))

    def head(r):
        lv = f", ур. {r['level']}" if r["level"] else ""
        st = f", сила {r['strength']}" if r["strength"] else ""
        return f"{ru(r['name'])} [{KITCHEN_RU.get(r['kitchen'], r['kitchen'])}{lv}{st}]"

    print(f"Можно приготовить ({len(can)}; ×N — сколько раз хватит, если готовить только это блюдо):")
    for r, p, n in can:
        print(f"  {head(r)} ×{n}")
        print(f"      {' + '.join(map(ru, p))}")
    print(f"\nНе хватает одного ингредиента ({len(almost)}):")
    for r, slot in almost:
        print(f"  {head(r)} — нужен: {slot_text(slot)}")


if __name__ == "__main__":
    main()
