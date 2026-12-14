"""build/catalog/catalog.json: каталог всех живых предметов игры для вкладки «Каталог».

Входы: build/{database,tags,recipes,prices,gifts,compost,datamine}/ (сборщики update_data.sh), data/game/clothing.json
(tools/import_clothing.py), датамайн vendor/CozyGameData (BIdCfg, BItemCfg, BSourceCfg, BRecipeCfg, BCropPlantCfg …),
cache/starcove_ids.json — «живость» мебели, инструментов и прочего, чего нет в build/database.
Иконки, которых нет ни в data/game/icons, ни в build/icons, качаются со starcove (128px) в build/icons.
Запуск: build_catalog.py [--offline]
"""
import collections
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from build_items_db import CRE_TYPE, norm
from common import BUILD, CACHE, GAME, dump, excel, load, out_dir, textmap, vkey
from icons import SC, get, save_png

OUT = out_dir("catalog")
ICONS = out_dir("icons")

KINDS = {
    "creature": ("Creatures", "Существа"), "crop": ("Crops", "Урожай"), "fruit": ("Fruits", "Фрукты"),
    "flower": ("Flowers", "Цветы"), "seed": ("Seeds", "Семена"), "plant": ("Plants & saplings", "Растения и саженцы"),
    "material": ("Materials", "Материалы"), "ingredient": ("Food ingredients", "Продукты"), "dish": ("Dishes", "Блюда"),
    "farming": ("Fertilizers & composter", "Удобрения и компостер"), "furniture": ("Furniture", "Мебель"),
    "clothing": ("Clothing", "Одежда"), "tool": ("Tools & handhelds", "Инструменты и предметы в руках"),
    "learn": ("Inspo & recipe cards", "Карты идей и рецепты"), "other": ("Other", "Прочее"),
}
DB_KIND = {"Crop": "crop", "Fruit": "fruit", "Flower": "flower", "Seeds": "seed", "Crop Plant": "plant",
           "Flower Plant": "plant", "Sapling": "plant", "Material": "material", "Food Ingredient": "ingredient",
           "Mushroom": "ingredient", "Foraged Vegetable": "ingredient", "Dish": "dish", "Fertilizer": "farming",
           "Composter": "farming"}
SUB_RU = {
    "Fruit Crop": "Фруктовая культура", "Vegetable Crop": "Овощная культура", "Grain Crop": "Зерновая культура",
    "Tree Fruit": "Фрукт с дерева", "Bush Fruit": "Ягода с куста", "Hybrid Flower": "Гибридный цветок",
    "Flower": "Цветок", "Quest Flower": "Цветок для задания", "Wood": "Древесина", "Ore": "Руда", "Sap": "Смола",
    "Beach Find": "Находка на пляже", "Gemstone": "Самоцвет", "Crafting Material": "Материал для DIY",
    "Shop Ingredient": "Продукт из магазина", "Branch": "Ветка", "Bamboo Shoot": "Побег бамбука", "Mushroom": "Гриб",
    "Crop Seeds": "Семена культур", "Flower Seeds": "Семена цветов", "Plant Seeds": "Семена растений",
    "Fertilizer": "Удобрение", "Composter": "Компостер", "Seedling": "Росток", "Fruiting Plant": "Плодоносящий куст",
    "Withered Plant": "Увядшее растение", "Flower Plant": "Цветочное растение", "Flower Bud": "Бутон", "Tree": "Дерево",
    "Shrub": "Кустарник", "Wild Plant": "Дикое растение", "Dish": "Блюдо", "Miracle Dish": "Чудо-блюдо",
    "Freshwater Fish": "Речная рыба", "Saltwater Fish": "Морская рыба", "Seafood": "Морепродукты",
}
CLOTHING_SUB = {"player": ("Player clothing", "Одежда Планетянина"), "neighbor": ("Neighbor clothing", "Одежда соседа"),
                "appearance": ("Appearance", "Внешность")}
HABITAT_RU = {"InlandRiver": "Река", "Sea": "Море", "IntertidalZone": "Приливная зона", "Air": "В воздухе",
              "Trees": "Деревья", "Meadow": "Луг", "Flowers": "Цветы", "Highlake": "Горное озеро",
              "Lowlake": "Равнинное озеро", "Bushland": "Кусты", "Ore": "Рядом с рудой", "Falldown": "Под водопадом",
              "Crop": "Рядом с посевами", "Cliff": "Скалы"}
SEASON_RU = {"AllSeason": "Весь год", "Spring": "Весна", "Summer": "Лето", "Autumn": "Осень", "Winter": "Зима"}
SHOP_RU = {"Glenn's Goods": "Магазин Гленна", "Loomix Mart": "Люмикс-стор",
           "Galactic Bazaar Prize Kiosk": "Галактический базар", "Neighbor Wardrobe": "Соседский гардероб",
           "Spring Revel shop (event)": "Лавка Праздника весны (событие)",
           "Festive Tassel shop (event)": "Магазин праздничных кисточек (событие)", "Giftarium": "Регалиум"}
PAGE_RU = {"daily rotation": "ежедневный ассортимент", "fixed": "всегда в продаже", "event": "событие",
           "rotation": "ротация", "daily crop seeds": "семена дня"}
SHOP_SOURCES = {"Glenn's Goods": {102}, "Loomix Mart": {141, 252}, "Galactic Bazaar Prize Kiosk": {161},
                "Neighbor Wardrobe": {200}, "Giftarium": {151}}
NOT_ITEM_TYPES = {500, 501}
SKIP_NAME = re.compile(r"\bTest\b|Placeholder|\(Deprecated\)|Dummy|\[test\]", re.I)
KITCHEN_RU = {"Cooking Pot": "кастрюля", "Oven": "духовка", "Blender": "блендер"}
DISH_CAT_RU = {"Simple": "простое", "Signature": "фирменное", "Banquet": "банкетное", "Secret": "секретное",
               "Freestyle": "«по вдохновению»", "Miracle Feast": "чудо-пир", "Mysterious": "неудачное"}
QUALITY_TAG = {"Rare": "Premium", "Stellar": "Prime"}
UNRELEASED = "Not on Miracle Parade"

EN, RU = textmap("EN"), textmap("RU")
IDS = {r["id"]: r for r in excel("BIdCfg")}
ITEM = {r["id"]: r for r in excel("BItemCfg")}
TAGS = load(BUILD / "datamine/tags.json")


def jh(s):
    h = 0
    for b in s.strip().encode():
        h = (h * 31 + b) & 0xFFFFFFFF
    return str(h)


def name(i, lang=RU):
    return norm(lang.get(str(IDS.get(i, {}).get("textid_name")), ""))


def tag(zh, lang="ru"):
    return ((TAGS.get(zh) or {}).get("name") or {}).get(lang)


def split(s):
    return [x for x in (s or "").split(",") if x]


def bag_names():
    return {r["bagtypeid"]: (EN.get(str(r["textid_bagtypename"])), RU.get(str(r["textid_bagtypename"])))
            for r in excel("BBagTypeCfg")}


def extra_kind(t, bag):
    """Вид для записей вне build/database (только starcove): по BIdCfg.type и BItemCfg.bagtype."""
    if t in (19, 300) or bag == 26:
        return "learn"
    if bag in (2, 4, 28, 100) or t in (9, 800, 205) or 901 <= (t or 0) <= 909:
        return "furniture"
    if bag in (6, 30, 22, 101) or t in (10, 59, 80, 203):
        return "tool"
    return "other"


def sub_of(r, bag, bags):
    if bag == 100:
        return "Path", "Дорожка"
    for zh in split(r.get("tag_showtype"))[::-1] + split(r.get("tag_type"))[:1]:
        if tag(zh):
            return tag(zh, "en"), tag(zh)
    en, ru = bags.get(bag, (None, None))
    return en, (ru[:1].upper() + ru[1:]) if ru else ru


def collect():
    """Живые записи: build/database (предметы и существа), data/game/clothing.json, остальное — starcove."""
    bags = bag_names()
    db = load(BUILD / "database/items.json") + load(BUILD / "database/creatures.json")
    clothing = load(GAME / "clothing.json")
    out, covered = [], set()
    for x in db:
        covered.update(x["game_ids"])
        if x.get("category") in ("Aquatic Creatures", "Shore-Dwellers", "Land Creatures"):
            kind = "creature"
            sub = x.get("subtype") or x["type"]
            zh = {v: k for k, v in CRE_TYPE.items()}.get(sub)
            sub_ru = SUB_RU.get(sub) or (tag(zh) if zh else None) or SUB_RU.get(x["type"])
        else:
            kind = DB_KIND.get(x["category"], "other")
            sub, sub_ru = x["type"], SUB_RU.get(x["type"], x["type"])
        out.append({"id": x["id"], "ids": x["game_ids"][1:], "en": x["name"], "ru": x["name_ru"], "kind": kind,
                    "sub_en": sub, "sub": sub_ru, "_db": x})
    for c in clothing.values():
        covered.add(c["id"])
        sub = CLOTHING_SUB.get(c["kind"], (c["kind"], c["kind"]))
        out.append({"id": c["id"], "en": c["en"], "ru": c["ru"], "kind": "clothing", "sub_en": sub[0], "sub": sub[1],
                    "slot": c.get("slot"), "_cl": c})
    groups = {}
    for i in sorted(load(CACHE / "starcove_ids.json")["ids"]):
        r, it = IDS.get(i), ITEM.get(i)
        if i in covered or not r or not it or r.get("type") in NOT_ITEM_TYPES or it.get("bagtype") in (None, 5):
            continue
        en, ru = name(i, EN), name(i)
        if not en or SKIP_NAME.search(en):
            continue
        kind = extra_kind(r.get("type"), it["bagtype"])
        k = (kind, en, ru)
        if k in groups:
            groups[k]["ids"].append(i)
            continue
        sub_en, sub_ru = sub_of(r, it["bagtype"], bags)
        groups[k] = e = {"id": i, "ids": [], "en": en, "ru": ru, "kind": kind, "sub_en": sub_en, "sub": sub_ru}
        out.append(e)
    return out


def rank_names():
    return {r.get("rank", 0): RU.get(str(r["textid_name"])) for r in excel("BChangeClothesRankCfg")}


def shop_offers(ents):
    """prices.json shop (по EN-имени) → предложения по id: строка BStoreCfg → itemid; без строки — по имени."""
    prices = load(BUILD / "prices/prices.json")
    row_item = {r["id"]: r.get("itemid") for r in excel("BStoreCfg")}
    cur_ru = {name(r["id"], EN): name(r["id"]) for r in IDS.values() if r.get("type") == 99}
    sec_ru = {}
    by_name = collections.defaultdict(list)
    for e in ents:
        by_name[e["en"]].append(e)
    res = collections.defaultdict(list)
    for nm, o in prices["shop"].items():
        for off in [o] + o.get("other_offers", []):
            iid = row_item.get(off.get("store_row"))
            targets = [e for e in by_name.get(nm, []) if iid is None or iid == e["id"] or iid in e.get("ids", [])]
            if not targets and iid is not None:
                targets = by_name.get(nm, [])[:1]
            sec = o.get("section") if off is o else None
            if sec and sec not in sec_ru:
                sec_ru[sec] = next((RU[h] for h, v in EN.items() if v == sec and h in RU), sec)
            page = " · ".join(p for p in (PAGE_RU.get(off.get("page"), off.get("page")), sec_ru.get(sec)) if p)
            rec = {"shop": SHOP_RU.get(off["shop"], off["shop"]), "price": off["price"],
                   "cur": cur_ru.get(off["currency"], off["currency"]), "page": page, "_shop": off["shop"]}
            for e in targets:
                if rec not in res[e["id"]]:
                    res[e["id"]].append(rec)
    return res, prices


def plant_links():
    """Семя → что вырастает и что даёт; обратные ссылки для урожая, цветов, фруктов."""
    grow = {r["id"]: r["growingid"] for r in excel("BTreePlantCfg")}
    tree_fruit = {r["id"]: r["fruitid"] for r in excel("BTreeCfg") if r.get("fruitid")}
    flower = {r["id"]: r["dropid"] for r in excel("BFlowerDropCfg") if r.get("dropid")}
    for r in excel("BFlowerDropCfg"):
        if r.get("budid"):
            grow.setdefault(r["budid"], r["id"])
    links = collections.defaultdict(lambda: collections.defaultdict(list))

    def add(a, rel, b):
        if b not in links[a][rel]:
            links[a][rel].append(b)

    for r in excel("BCropPlantCfg"):
        s = r["seedid"]
        for p in r.get("stageseedlingidlist", [])[:1]:
            add(s, "grows", p)
        for f in r.get("fruitidlist", []):
            add(s, "harvest", f)
            add(f, "seed", s)
    for r in excel("BCropFruitCfg"):
        add(r["fruitplantid"], "harvest", r["fruititemid"])
        add(r["fruititemid"], "plant", r["fruitplantid"])
    for r in excel("BItemUseCfg"):
        if r.get("effecttype") not in ("ITEM_USE_EFFECT_PLANT_TREE_SEEDLING", "ITEM_USE_EFFECT_PLANT_FIXED_SEEDLING"):
            continue
        s, p, seen = r["id"], int(r["effectparams"]), set()
        while p and p not in seen:
            seen.add(p)
            add(s, "grows", p)
            if p in tree_fruit:
                add(s, "harvest", tree_fruit[p])
                add(tree_fruit[p], "seed", s)
                add(tree_fruit[p], "plant", p)
            if p in flower:
                add(s, "harvest", flower[p])
                add(flower[p], "seed", s)
            p = grow.get(p)
    for p, f in flower.items():
        add(p, "harvest", f)
        add(f, "plant", p)
    for p, f in tree_fruit.items():
        add(p, "harvest", f)
        add(f, "plant", p)
    return links


def tree_drops():
    """Предмет → строки «Рубка/Встряхивание: «дерево»» (BTreeCfg.drop1 — рубка, drop2 → BTreeShackedDropCfg)."""
    pools = collections.defaultdict(set)
    for r in excel("BRandomPoolCfg"):
        pools[r["id"]].add(r["configid"])
    shake = collections.defaultdict(set)
    for r in excel("BTreeShackedDropCfg"):
        shake[r["id"]] |= pools.get(r["drop"], set())
    res = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in excel("BTreeCfg"):
        tree = name(r["id"])
        if r["id"] >= 100000 or not tree or SKIP_NAME.search(name(r["id"], EN)):
            continue
        for act, items in (("Рубка", pools.get(r.get("drop1"), set())), ("Встряхивание", shake.get(r.get("drop2"), set()))):
            for i in items:
                if tree not in res[i][act]:
                    res[i][act].append(tree)
    return {i: [f"{act}: " + ", ".join(f"«{t}»" for t in trees) for act, trees in v.items()] for i, v in res.items()}


def box_sources():
    """Предмет → наборы/сундуки (BItemUseCfg + BRandomPoolCfg), из которых он выпадает."""
    pools = collections.defaultdict(set)
    for r in excel("BRandomPoolCfg"):
        pools[r["id"]].add(r["configid"])
    res = collections.defaultdict(list)
    for r in excel("BItemUseCfg"):
        et = r.get("effecttype")
        if et not in ("ITEM_USE_EFFECT_OPEN_RANDOM_BOX", "ITEM_USE_EFFECT_OPEN_N_CHOOSE_K_BOX"):
            continue
        pool = int(str(r["effectparams"]).split(",")[0])
        for i in pools.get(pool, ()):
            res[i].append((r["id"], et.endswith("CHOOSE_K_BOX")))
    return res


def dish_source(r, nb_ru):
    h = r.get("how_to_get") or ""
    nb = lambda n: nb_ru.get(n, n)  # noqa: E731
    if m := re.match(r"Chef Level (\d+)", h):
        return f"Изучается самостоятельно с {m.group(1)} уровня готовки («Изучение блюда» или «По вдохновению»)"
    if h.startswith("Freestyle"):
        return "Готовка «По вдохновению» (с 3 уровня готовки)"
    if h.startswith("Failed cooking"):
        return "Получается при неудачной готовке"
    if h.startswith("Spoiled"):
        return "В это превращается любое блюдо, когда истекает срок хранения"
    if h == "Known from the start":
        return "Рецепт известен с самого начала игры"
    if m := re.match(r"Taught by Manna: reward for (\d+) win", h):
        return f"Рецепт от Манны: награда за {m.group(1)} побед в её мини-игре"
    if m := re.match(r"Taught by (\w+) \(Bond Level (\d+)", h):
        return f"Рецепт от соседа {nb(m.group(1))} на {m.group(2)} уровне доверия"
    if m := re.match(r"(?:Taught by (\w+) \(Neighbor Event Reward\)|Neighbor Event Reward \(petitplanet\.wiki: (\w+)\))", h):
        return f"Рецепт — награда за событие соседа {nb(m.group(1) or m.group(2))}"
    if m := re.match(r"Birthday letter from (\w+)", h):
        return f"Рецепт придёт в письме от {nb(m.group(1))} на ваш день рождения"
    if m := re.match(r"Memo Task Reward: quest '(.+)'", h):
        return f"Рецепт — награда за задание из блокнота «{m.group(1)}»"
    if m := re.match(r"Event (.+?): quest '(.+)'", h):
        return f"Рецепт — событие «{m.group(1)}», задание «{m.group(2)}»"
    if m := re.match(r"Miracle Feast: chance to get instead of any (.+?) dish", h):
        return "Может выпасть вместо обычного блюда того же типа (чудо-пир, с 4 уровня готовки)"
    return None


def fits(tags, nm, slot):
    if "alternatives" not in slot:
        return nm == slot.get("item")
    return any(set(a["tags"]) <= tags and (not a["quality"] or QUALITY_TAG[a["quality"]] in tags)
               for a in slot["alternatives"])


def creature_where(it):
    def tx(key):
        v = RU.get(jh(key)) if key else None
        return v
    area = (it.get("area") or "").rsplit("Habitat_", 1)[-1]
    w = {"area": HABITAT_RU.get(area, area or None), "region": tx(it.get("galaxy")), "time": tx(it.get("appeartime")),
         "weather": tx(it.get("appearweather")),
         "season": ", ".join(SEASON_RU.get(s, s) for s in (it.get("appearseason") or "").split(";") if s) or None}
    return {k: v for k, v in w.items() if v}


def fetch_icons(ents, offline):
    live = set(load(CACHE / "starcove_ids.json")["ids"])
    todo = [e for e in ents if not e.get("icon") and e["id"] in live]
    if not todo:
        return 0, 0
    if offline:
        print(f"catalog icons: {len(todo)} без иконки (offline, пропущено)")
        return 0, len(todo)
    versions = list(dict.fromkeys([load(CACHE / "starcove_ids.json")["version"], vkey()]))

    def one(e):
        ids = [e["id"]]
        asset = (ITEM.get(e["id"], {}).get("tooltableicon") or "").rsplit("/", 1)[-1]
        if (m := re.match(r"(\d+)_", asset)) and int(m.group(1)) not in ids:
            ids.append(int(m.group(1)))
        for v in versions:
            for i in ids:
                time.sleep(0.25)
                if data := get(SC.format(v, i)):
                    save_png(data, ICONS / f"{e['id']}.png")
                    return True
        return False

    with ThreadPoolExecutor(2) as ex:
        ok = list(ex.map(one, todo))
    for e, k in zip(todo, ok):
        if k:
            e["icon"] = f"{e['id']}.png"
    return sum(ok), len(ok) - sum(ok)


def main():
    offline = "--offline" in sys.argv
    ents = collect()
    by_id = {}
    for e in ents:
        for i in [e["id"]] + e.get("ids", []):
            by_id.setdefault(i, e)
    ref = lambda i: {"id": by_id[i]["id"], "ru": by_id[i]["ru"]} if i in by_id else None  # noqa: E731
    ranks = rank_names()
    forbid = {r["id"]: r["iskey"] for r in excel("BForbiddenActionsCfg")}
    sources = {r["sourceid"]: RU.get(str(r["textid_sourcedescription"])) for r in excel("BSourceCfg")}
    shops, prices = shop_offers(ents)
    gifts = load(BUILD / "gifts/gifts.json")
    nb_ru = {k: v["name_ru"] for k, v in gifts["neighbors"].items()}
    compost = {x["id"]: x for x in load(BUILD / "compost/compost.json")["items"]}
    client_items = load(BUILD / "tags/client_items.json")
    links = plant_links()
    boxes = box_sources()
    trees = tree_drops()

    diy_by_out, diy_uses = {}, collections.Counter()
    for r in load(BUILD / "datamine/recipes_diy.json"):
        if r["output"] not in by_id:
            continue
        diy_by_out.setdefault(r["output"], r)
        for m in {m["item"] for m in r["materials"]}:
            diy_uses[m] += 1
    card_of = {}
    for r in load(BUILD / "datamine/recipes_diy.json"):
        card_of.setdefault(r["id"], r["output"])

    client_rec = {r["id"]: r for r in load(BUILD / "tags/client_recipes.json")}
    recipes = load(BUILD / "recipes/recipes.json")
    released = [(r, client_rec[r["recipe_id"]]["slots"]) for r in recipes
                if UNRELEASED not in (r.get("notes") or "") and r.get("recipe_id") in client_rec]
    dish_by_id = {r["game_id"]: r for r in recipes if r.get("game_id")}
    dish_by_card = {r["recipe_id"]: r["game_id"] for r in recipes if r.get("recipe_id") and r.get("game_id")}

    icons_have = {p.name for p in (GAME / "icons").glob("*.png")} | {p.name for p in ICONS.glob("*.png")}
    stats = collections.Counter()
    for e in ents:
        i, it, r = e["id"], ITEM.get(e["id"], {}), IDS.get(e["id"], {})
        x, cl = e.pop("_db", None), e.pop("_cl", None)
        if not e.get("ids"):
            e.pop("ids", None)
        rank = it.get("rank", 0)
        e["rank"], e["rarity"] = rank, ranks.get(rank)
        icon = (cl or {}).get("icon") or f"{i}.png"
        e["icon"] = icon if icon in icons_have else None
        sellable = (prices["item_meta"].get(e["en"]) or {}).get("sellable", True)
        e["sell"] = it.get("price") if sellable else None
        if e["en"] in prices["creatures"] and e["kind"] == "creature":
            s = prices["creatures"][e["en"]]
            e["stars"] = [s["1"], s["2"], s["3"]]
        for g in prices["greenmarket"].values():
            if gr := g["grades"].get(e["en"]):
                e["greenmarket"] = [gr["min"], gr["max"]]

        # как получить
        get, offers = [], shops.get(i, [])
        skip = set().union(*(SHOP_SOURCES.get(o["_shop"], set()) for o in offers)) if offers else set()
        if cl:
            get += [s for s in cl.get("sources", []) if s not in {sources.get(k) for k in skip}]
        else:
            for sid in it.get("sourceid", []):
                if sid not in skip and sources.get(sid) and sources[sid] not in get:
                    get.append(sources[sid])
        if e["kind"] == "dish" and (d := dish_by_id.get(i)):
            cook = ", ".join(p for p in (KITCHEN_RU.get(d.get("kitchenware")), DISH_CAT_RU.get(d["category"]) and
                                         f"{DISH_CAT_RU[d['category']]} блюдо",
                                         d.get("cook_level") and f"ур. готовки {d['cook_level']}") if p)
            get.append(f"Готовка: {cook}" if cook else "Готовка")
            if s := dish_source(d, nb_ru):
                get.append(s)
            if d.get("recipe_id") in by_id:
                e["recipe_card"] = ref(d["recipe_id"])
            get = [g for g in get if g != sources.get(129)]
        if (rc := diy_by_out.get(i)):
            e["diy"] = {"card": ref(rc["id"]) or {"id": rc["id"], "ru": f"Карта идей: {e['ru']}"},
                        "mats": [{"id": m["item"], "ru": (by_id.get(m["item"]) or {}).get("ru") or (m["name"] or {}).get("ru"),
                                  "n": m["qty"]} for m in rc["materials"]]}
            get = [g for g in get if g != sources.get(150)]
            get.append("Верстак (DIY): " + ", ".join(f"{m['ru']} ×{m['n']}" for m in e["diy"]["mats"]))
        if e["kind"] == "learn":
            out = card_of.get(i) or dish_by_card.get(i)
            if out and (t := ref(out)):
                e["teaches"] = t
            if out in dish_by_id and (s := dish_source(dish_by_id[out], nb_ru)):
                get.append(s)
        lk = links.get(i, {})
        for rel in ("seed", "plant", "grows", "harvest"):
            vals = [ref(v) for v in lk.get(rel, []) if v in by_id and by_id[v]["id"] != i]
            vals = [v for n, v in enumerate(vals) if v not in vals[:n]]
            if vals:
                e[rel] = vals
        get += trees.get(i, [])
        if e.get("seed"):
            get = [g for g in get if g != sources.get(122)]
            get.append("Вырастить из: " + ", ".join(f"«{v['ru']}»" for v in e["seed"]))
        elif e.get("plant") and e["kind"] != "plant":
            get.append("Собрать с растения: " + ", ".join(f"«{v['ru']}»" for v in e["plant"]))
        for b, choose in boxes.get(i, []):
            if b in by_id and b != i:
                get.append(("Можно выбрать в наборе" if choose else "Может выпасть из") + f" «{by_id[b]['ru']}»")
        e["get"] = list(dict.fromkeys(get))
        if offers:
            e["shop"] = [{k: v for k, v in o.items() if k != "_shop" and v not in (None, "")} for o in offers]

        # существа: где и когда
        if e["kind"] == "creature":
            e["where"] = creature_where(it)

        # подарки
        if cl:
            e["gift"] = {"ok": bool(cl.get("giftable")), "why": cl.get("gift_reason")}
            e["trade_in"] = {"ok": bool(cl.get("can_trade_in")), "tokens": cl.get("trade_in_tokens"),
                             "why": cl.get("trade_in_reason")}
        else:
            mask = forbid.get(it.get("forbiddenactionsid"), 0)
            info = gifts["item_info"].get(e["en"]) or {}
            if mask >> 10 & 1 or e["kind"] in ("learn", "other") and not info.get("favor_group"):
                e["gift"] = {"ok": False, "why": "Игра не даёт подарить этот предмет соседу"}
            else:
                bond = info.get("base_bond")
                e["gift"] = {"ok": True, "why": "Можно подарить соседу" + (f": +{bond} к доверию" if bond else "")}
        if e["gift"]["ok"] and (rx := gifts["item_reactions"].get(e["en"])):
            react = {}
            for k in ("love", "like", "dislike"):
                v = [nb_ru.get(n.split(" (")[0], n.split(" (")[0]) + (" (есть и любимый тег)" if "also has" in n else "")
                     for n in rx.get(k, [])]
                if v:
                    react[k] = v
            if react:
                e["react"] = react

        # готовка, компост, верстак
        tags = set((client_items.get(e["en"]) or {}).get("tags_en", []))
        if n := sum(1 for _, slots in released if any(fits(tags, e["en"], s) for s in slots)):
            e["cook"] = n
        c = compost.get(i) or next((compost[j] for j in e.get("ids", []) if j in compost), None)
        if c:
            e["compost"] = {"n": c["n"], "p": c["p"], "k": c["k"], "score": c["score"]}
        if n := sum(diy_uses[j] for j in [i] + e.get("ids", [])):
            e["diy_uses"] = n
        if d := norm(RU.get(str(it.get("textid_itemdescribe")), "")):
            e["desc"] = d
        stats[e["kind"]] += 1

    got, miss = fetch_icons(ents, offline)
    ents.sort(key=lambda e: (list(KINDS).index(e["kind"]), e.get("sub") or "", e["ru"] or e["en"]))
    clean = [{k: v for k, v in e.items() if v not in (None, [], {}, "")} for e in ents]
    meta = {"version": vkey(), "count": len(clean), "kinds": {k: {"en": v[0], "ru": v[1], "count": stats[k]}
                                                             for k, v in KINDS.items()},
            "rarity": ranks, "schema": SCHEMA}
    dump(OUT / "catalog.json", {"meta": meta, "items": clean}, indent=None, separators=(",", ":"))
    cov = sum(1 for e in clean if e.get("get") or e.get("shop"))
    print("catalog:", len(clean), f"how-to-get {cov}/{len(clean)} ({100 * cov / len(clean):.1f}%)",
          f"icons {sum(1 for e in clean if e.get('icon'))} (downloaded {got}, missing {miss})", dict(stats))


SCHEMA = {
    "id": "игровой id (BIdCfg); ids — другие id того же предмета", "en/ru": "названия", "kind": "ключ из meta.kinds",
    "sub_en/sub": "подкатегория", "slot": "слот одежды", "rank/rarity": "BItemCfg.rank и его название",
    "icon": "файл в data/game/icons", "sell": "цена продажи (монетки)", "stars": "цена существа за 1/2/3 звезды",
    "greenmarket": "диапазон цен на Гринмаркете [min, max]", "get": "как получить (строки RU)",
    "shop": "[{shop, price, cur, page}]", "diy": "{card, mats:[{id, ru, n}]} — рецепт верстака",
    "recipe_card": "карта рецепта блюда", "teaches": "чему учит карта", "seed/plant/grows/harvest": "[{id, ru}] связи посадок",
    "where": "существа: {area, region, time, weather, season}", "gift": "{ok, why}", "react": "{love, like, dislike}: соседи",
    "trade_in": "одежда: {ok, tokens, why}", "cook": "сколько вышедших рецептов принимают предмет",
    "compost": "{n, p, k, score}", "diy_uses": "в скольких рецептах верстака нужен", "desc": "описание RU",
}

if __name__ == "__main__":
    main()
