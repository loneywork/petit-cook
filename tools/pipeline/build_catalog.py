"""build/catalog/catalog.json: каталог всех живых предметов игры для вкладки «Каталог».

Входы: build/{database,tags,recipes,prices,gifts,compost,datamine}/ (сборщики update_data.sh), data/game/clothing.json
(tools/import_clothing.py), датамайн vendor/CozyGameData (BIdCfg, BItemCfg, BSourceCfg, BRecipeCfg, BCropPlantCfg …),
cache/starcove_ids.json — «живость» мебели, инструментов и прочего, чего нет в build/database.
Иконки, которых нет ни в data/game/icons, ни в build/icons, качаются со starcove (128px) в build/icons.
Каталог не зависит от языка: имена, описания и подписи — в data/game/i18n/<lang>.json (build_i18n.py), «как получить» —
список токенов, текст из них собирает сервер (i18n.py). build/catalog/subs.json — откуда брать перевод подкатегорий.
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
    "creature": "Creatures", "crop": "Crops", "fruit": "Fruits", "flower": "Flowers", "seed": "Seeds",
    "plant": "Plants & saplings", "material": "Materials", "ingredient": "Food ingredients", "dish": "Dishes",
    "farming": "Fertilizers & composter", "furniture": "Furniture", "clothing": "Clothing",
    "tool": "Tools & handhelds", "learn": "Inspo & recipe cards", "other": "Other",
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
SHOP_SOURCES = {"Glenn's Goods": {102}, "Loomix Mart": {141, 252}, "Galactic Bazaar Prize Kiosk": {161},
                "Neighbor Wardrobe": {200}, "Giftarium": {151}}
NOT_ITEM_TYPES = {500, 501}
SKIP_NAME = re.compile(r"\bTest\b|Placeholder|\(Deprecated\)|Dummy|\[test\]", re.I)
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


SUBS = {}  # подкатегория (EN) → откуда перевод: {"tag": zh} | {"bag": id} | {"ru": текст}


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
        SUBS.setdefault("Path", {"ru": "Дорожка"})
        return "Path"
    for zh in split(r.get("tag_showtype"))[::-1] + split(r.get("tag_type"))[:1]:
        if tag(zh):
            SUBS.setdefault(tag(zh, "en"), {"tag": zh})
            return tag(zh, "en")
    en, _ = bags.get(bag, (None, None))
    if en:
        SUBS.setdefault(en, {"bag": bag})
    return en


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
            if sub in SUB_RU:
                SUBS.setdefault(sub, {"ru": SUB_RU[sub]})
            elif zh and tag(zh):
                SUBS.setdefault(sub, {"tag": zh})
            elif x["type"] in SUB_RU:
                sub = x["type"]
                SUBS.setdefault(sub, {"ru": SUB_RU[sub]})
        else:
            kind = DB_KIND.get(x["category"], "other")
            sub = x["type"]
            SUBS.setdefault(sub, {"ru": SUB_RU.get(sub)})
        out.append({"id": x["id"], "ids": x["game_ids"][1:], "en": x["name"], "kind": kind, "sub": sub, "_db": x})
    for c in clothing.values():
        covered.add(c["id"])
        sub = CLOTHING_SUB.get(c["kind"], (c["kind"], c["kind"]))
        SUBS.setdefault(sub[0], {"ru": sub[1]})
        out.append({"id": c["id"], "en": c["en"], "kind": "clothing", "sub": sub[0], "slot": c.get("slot"), "_cl": c})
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
        groups[k] = e = {"id": i, "ids": [], "en": en, "kind": kind, "sub": sub_of(r, it["bagtype"], bags)}
        out.append(e)
    return out


def shop_offers(ents):
    """prices.json shop (по EN-имени) → предложения по id: строка BStoreCfg → itemid; без строки — по имени.
    Запись: {shop: EN-название магазина, price, cur: id валюты, page: ключ страницы, sec: EN-раздел}."""
    prices = load(BUILD / "prices/prices.json")
    row_item = {r["id"]: r.get("itemid") for r in excel("BStoreCfg")}
    cur_id = {}
    for r in IDS.values():
        if r.get("type") == 99:
            cur_id.setdefault(name(r["id"], EN), r["id"])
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
            rec = {"shop": off["shop"], "price": off["price"], "cur": cur_id.get(off["currency"], off["currency"]),
                   "page": off.get("page"), "sec": o.get("section") if off is o else None}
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
    """Предмет → токены ["chop"|"shake", [id дерева…]] (BTreeCfg.drop1 — рубка, drop2 → BTreeShackedDropCfg)."""
    pools = collections.defaultdict(set)
    for r in excel("BRandomPoolCfg"):
        pools[r["id"]].add(r["configid"])
    shake = collections.defaultdict(set)
    for r in excel("BTreeShackedDropCfg"):
        shake[r["id"]] |= pools.get(r["drop"], set())
    res = collections.defaultdict(lambda: collections.defaultdict(list))
    seen = collections.defaultdict(set)
    for r in excel("BTreeCfg"):
        tree = name(r["id"])
        if r["id"] >= 100000 or not tree or SKIP_NAME.search(name(r["id"], EN)):
            continue
        for act, items in (("chop", pools.get(r.get("drop1"), set())), ("shake", shake.get(r.get("drop2"), set()))):
            for i in items:
                if tree not in seen[(i, act)]:
                    seen[(i, act)].add(tree)
                    res[i][act].append(r["id"])
    return {i: [[act, ids] for act, ids in v.items()] for i, v in res.items()}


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


def fits(tags, nm, slot):
    if "alternatives" not in slot:
        return nm == slot.get("item")
    return any(set(a["tags"]) <= tags and (not a["quality"] or QUALITY_TAG[a["quality"]] in tags)
               for a in slot["alternatives"])


def creature_where(it):
    """{area: ключ среды обитания, region/time/weather: хэш TextMap, season: [ключи]}."""
    def tx(key):
        return jh(key) if key and RU.get(jh(key)) else None
    area = (it.get("area") or "").rsplit("Habitat_", 1)[-1]
    w = {"area": area or None, "region": tx(it.get("galaxy")), "time": tx(it.get("appeartime")),
         "weather": tx(it.get("appearweather")),
         "season": [s for s in (it.get("appearseason") or "").split(";") if s] or None}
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
    ref = lambda i: by_id[i]["id"] if i in by_id else None  # noqa: E731
    forbid = {r["id"]: r["iskey"] for r in excel("BForbiddenActionsCfg")}
    shops, prices = shop_offers(ents)
    gifts = load(BUILD / "gifts/gifts.json")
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
        i, it = e["id"], ITEM.get(e["id"], {})
        e.pop("_db", None)
        cl = e.pop("_cl", None)
        if not e.get("ids"):
            e.pop("ids", None)
        e["rank"] = it.get("rank", 0)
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

        # как получить: токены ["src", id BSourceCfg] | ["cook", посуда, категория, уровень] | ["recipe", id блюда] |
        # ["diy"] | ["chop"|"shake", [id дерева]] | ["grow", [id семян]] | ["pick", [id растения]] | ["box", id, выбор]
        get, offers = [], shops.get(i, [])
        skip = set().union(*(SHOP_SOURCES.get(o["shop"], set()) for o in offers)) if offers else set()
        srcs = (cl or {}).get("sources", []) if cl else it.get("sourceid", [])
        get += [["src", sid] for sid in dict.fromkeys(srcs) if sid not in skip]
        if e["kind"] == "dish" and (d := dish_by_id.get(i)):
            get.append(["cook", d.get("kitchenware"), d["category"], d.get("cook_level")])
            if d.get("how_to_get"):
                get.append(["recipe", i])
            if d.get("recipe_id") in by_id:
                e["recipe_card"] = ref(d["recipe_id"])
            get = [g for g in get if g != ["src", 129]]
        if (rc := diy_by_out.get(i)):
            e["diy"] = {"card": rc["id"], "mats": [[m["item"], m["qty"]] for m in rc["materials"]]}
            get = [g for g in get if g != ["src", 150]]
            get.append(["diy"])
        if e["kind"] == "learn":
            out = card_of.get(i) or dish_by_card.get(i)
            if out and (t := ref(out)):
                e["teaches"] = t
            if out in dish_by_id and dish_by_id[out].get("how_to_get"):
                get.append(["recipe", out])
        lk = links.get(i, {})
        for rel in ("seed", "plant", "grows", "harvest"):
            vals = [ref(v) for v in lk.get(rel, []) if v in by_id and by_id[v]["id"] != i]
            vals = list(dict.fromkeys(vals))
            if vals:
                e[rel] = vals
        get += trees.get(i, [])
        if e.get("seed"):
            get = [g for g in get if g != ["src", 122]]
            get.append(["grow", e["seed"]])
        elif e.get("plant") and e["kind"] != "plant":
            get.append(["pick", e["plant"]])
        for b, choose in boxes.get(i, []):
            if b in by_id and b != i:
                get.append(["box", by_id[b]["id"], int(choose)])
        e["get"] = [g for n, g in enumerate(get) if g not in get[:n]]
        if offers:
            e["shop"] = [{k: v for k, v in o.items() if v not in (None, "")} for o in offers]

        # существа: где и когда
        if e["kind"] == "creature":
            e["where"] = creature_where(it)

        # подарки: gift {ok, bond} или {ok, r: код причины}; react — EN-имена соседей ("+" — есть и любимый тег)
        if cl:
            e["gift"] = {"ok": bool(cl.get("giftable")), "r": cl.get("gift_reason")}
            e["trade_in"] = {"ok": bool(cl.get("can_trade_in")), "tokens": cl.get("trade_in_tokens"),
                             "r": cl.get("trade_in_reason")}
        else:
            mask = forbid.get(it.get("forbiddenactionsid"), 0)
            info = gifts["item_info"].get(e["en"]) or {}
            if mask >> 10 & 1 or e["kind"] in ("learn", "other") and not info.get("favor_group"):
                e["gift"] = {"ok": False}
            else:
                e["gift"] = {"ok": True, "bond": info.get("base_bond")}
        if e["gift"]["ok"] and (rx := gifts["item_reactions"].get(e["en"])):
            react = {}
            for k in ("love", "like", "dislike"):
                v = [n.split(" (")[0] + ("+" if "also has" in n else "") for n in rx.get(k, [])]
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
        stats[e["kind"]] += 1

    got, miss = fetch_icons(ents, offline)
    ents.sort(key=lambda e: (list(KINDS).index(e["kind"]), e.get("sub") or "", e["en"]))
    clean = [{k: v for k, v in e.items() if v not in (None, [], {}, "")} for e in ents]
    meta = {"version": vkey(), "count": len(clean), "kinds": {k: {"en": v, "count": stats[k]} for k, v in KINDS.items()},
            "schema": SCHEMA}
    dump(OUT / "catalog.json", {"meta": meta, "items": clean}, indent=None, separators=(",", ":"))
    dump(OUT / "subs.json", {k: v for k, v in SUBS.items() if v and any(v.values())})
    cov = sum(1 for e in clean if e.get("get") or e.get("shop"))
    print("catalog:", len(clean), f"how-to-get {cov}/{len(clean)} ({100 * cov / len(clean):.1f}%)",
          f"icons {sum(1 for e in clean if e.get('icon'))} (downloaded {got}, missing {miss})", dict(stats))


SCHEMA = {
    "id": "игровой id (BIdCfg); ids — другие id того же предмета", "en": "EN-название (ключ в приложении)",
    "kind": "ключ из meta.kinds", "sub": "подкатегория (EN, перевод — i18n s/sub)", "slot": "слот одежды (EN)",
    "rank": "BItemCfg.rank (название — i18n rank)", "icon": "файл в data/game/icons", "sell": "цена продажи (монетки)",
    "stars": "цена существа за 1/2/3 звезды", "greenmarket": "диапазон цен на Гринмаркете [min, max]",
    "get": "как получить: токены [вид, …] (см. build_catalog.py, текст — i18n.catalog_get)",
    "shop": "[{shop: EN, price, cur: id валюты, page: ключ, sec: EN-раздел}]",
    "diy": "{card: id карты, mats: [[id, n]]} — рецепт верстака", "recipe_card": "id карты рецепта блюда",
    "teaches": "id того, чему учит карта", "seed/plant/grows/harvest": "[id] связи посадок",
    "where": "существа: {area: ключ, region/time/weather: хэш TextMap, season: [ключи]}",
    "gift": "{ok, bond} или {ok, r: код причины}", "react": "{love, like, dislike}: EN-имена соседей (+ — есть и любимый тег)",
    "trade_in": "одежда: {ok, tokens, r: код причины}", "cook": "сколько вышедших рецептов принимают предмет",
    "compost": "{n, p, k, score}", "diy_uses": "в скольких рецептах верстака нужен",
}

if __name__ == "__main__":
    main()
