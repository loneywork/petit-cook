"""build/database/{items,creatures}.json: предметы и существа v1.0 из датамайна (BIdCfg + BItemCfg + TextMap).

Перенесено из research/database/{build_db,finalize}.py. «Живость» записи: страница на starcove (cache/starcove_ids.json)
или имя/id известно хоть одному сайту (cache/item_sources.json, последняя выгрузка); переименования бета-вики → 1.0
(найдены по похожести иконок) — cache/wiki_renames.json. Иконки здесь не трогаются (см. icons.py).
"""
import collections
import html
import re

from common import CACHE, dump, excel, load as load_json, out_dir, textmap

QUALITY = {0: "Common", 1: "Uncommon", 2: "Rare", 3: "Stellar", 4: "Stellar"}
WIKI_Q = {"common": "Common", "gray": "Common", "uncommon": "Uncommon", "green": "Uncommon", "rare": "Rare",
          "purple": "Rare", "stellar": "Stellar", "gold": "Stellar"}
SCOPE_BAGS = {1, 10, 11, 12, 13, 14, 15, 16, 23, 24, 27}
CREATURE_TYPES = {7, 50, 26, 66, 63}

# tag_type существ (кит.) -> тип на английском (как на вики, где совпадает)
CRE_TYPE = {
    "螃蟹": "Crab", "寄居蟹": "Hermit Crab", "虾": "Shrimp", "虾蛄": "Mantis Shrimp", "螯虾": "Crayfish",
    "龙虾": "Lobster", "贝壳": "Shellfish", "螺": "Sea Snail", "海胆": "Sea Urchin", "海星": "Starfish",
    "海鞘": "Sea Squirt", "珊瑚": "Coral", "沙蚕": "Sandworm", "深水虱": "Deep-Sea Isopod",
    "飞行甲虫": "Flying Beetle", "地面甲虫": "Ground Beetle", "树干甲虫": "Trunk Beetle", "甲虫": "Firefly",
    "蝴蝶": "Butterfly", "螳螂": "Mantis", "蜻蜓": "Dragonfly", "蜜蜂": "Bee", "飞蛾": "Moth", "蚂蚁": "Ant",
    "蜗牛": "Snail", "蜥蜴": "Gecko", "鼠妇": "Woodlouse", "马陆": "Millipede", "蚜虫": "Aphid",
}
# совместимость с update_data.creature_tags: крупные классы
SHORE_COARSE = {"Mantis Shrimp": "Shrimp", "Sea Snail": "Shellfish", "Sea Squirt": "Seafood", "Coral": "Seafood",
                "Sandworm": "Seafood", "Deep-Sea Isopod": "Seafood"}
CROP_SHOW = {"谷类作物": "Grain Crop", "蔬菜作物": "Vegetable Crop", "水果作物": "Fruit Crop"}
VARIANT = {"瘦弱果实": "Stunted", "一般果实": "Normal", "异形果实": "Strange", "巨大果实": "Plump",
           "奇特果实": "Dreamcrown", "变异颜色奇特果实": "Dreamcrown (color mutation)",
           "变异材质奇特果实": "Dreamcrown (material mutation)",
           "瘦弱果苗": "Stunted", "一般果苗": "Normal", "异形果苗": "Strange", "巨型果苗": "Plump",
           "奇特果苗": "Dreamcrown", "变异颜色奇特果苗": "Dreamcrown (color mutation)",
           "变异材质奇特果苗": "Dreamcrown (material mutation)"}
ING_TAG = {
    "鲜花": "Flower", "淡水鱼": "Freshwater Fish", "海鱼": "Saltwater Fish", "鱼": "Fish", "蟹": "Crab", "虾": "Shrimp",
    "龙虾": "Lobster", "贝类": "Shellfish", "海胆": "Sea Urchin", "海鲜": "Seafood", "蘑菇": "Mushroom",
    "红色蔬菜": "Red Vegetable", "黄色蔬菜": "Yellow Vegetable", "绿色蔬菜": "Green Vegetable",
    "紫色蔬菜": "Purple Vegetable", "红色水果": "Red Fruit", "黄色水果": "Yellow Fruit", "绿色水果": "Green Fruit",
    "蓝色水果": "Blue Fruit", "水果": "Fruit", "肉": "Meat", "蛋": "Egg", "奶": "Milk", "竹子": "Bamboo",
    "毒性": "Toxic",
}


def load(name):
    return excel(name)


def norm(s):
    s = html.unescape(s or "").replace("\u2011", "-").replace("\xad", "").replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


def key(s):
    return re.sub(r"[^a-z0-9]", "", norm(s).lower())


def item_category(r, it, name):
    """(category, type, variant) для предмета из BIdCfg/BItemCfg."""
    t, tag, show = r.get("type"), r.get("tag_type") or "", r.get("tag_showtype") or ""
    prop = r.get("tag_property") or ""
    parts = tag.split(",")
    bag = it.get("bagtype")
    if t in (75, 204) and len(parts) == 2 and parts[1] in VARIANT:
        return "Crop", CROP_SHOW.get(show, show or "Fruit Crop"), VARIANT[parts[1]]
    if t == 204:
        if r["id"] < 2000000:
            return "Fruit", "Tree Fruit", None
        return "Dish", "Miracle Dish" if "奇迹菜" in tag else "Dish", None
    if t == 8:
        if "花" in parts:
            return "Flower", "Hybrid Flower" if "杂交花" in prop else "Flower", None
        if name.endswith(" Flower"):
            return "Flower", "Quest Flower", None
        if "木材" in tag:
            return "Material", "Wood", None
        if "矿产" in tag:
            return "Material", "Ore", None
        if "树胶" in tag:
            return "Material", "Sap", None
        if "沙滩生物" in tag:
            return "Material", "Beach Find", None
        if "宝石基石" in tag:
            return "Material", "Gemstone", None
        if "食材_原料" in tag:
            return "Food Ingredient", "Shop Ingredient", None
        return "Material", "Crafting Material", None
    if t == 6 and "树枝" in tag:
        return "Material", "Branch", None
    if t == 15:
        return "Material", "Ore Deposit", None
    if t == 69:
        return ("Foraged Vegetable", "Bamboo Shoot", None) if "竹" in (r.get("tag_ingredients") or "") \
            else ("Mushroom", "Mushroom", None)
    if t == 72:
        return "Seeds", "Crop Seeds", None
    if t == 77:
        return "Seeds", "Flower Seeds" if "花朵" in tag else "Plant Seeds", None
    if t == 81:
        return "Fertilizer", "Fertilizer", None
    if t == 801:
        return "Composter", "Composter", None
    if t in (73, 74, 76):
        v = VARIANT.get(parts[1]) if len(parts) == 2 else None
        return "Crop Plant", {73: "Seedling", 74: "Fruiting Plant", 76: "Withered Plant"}[t], v
    if t == 27:
        return "Flower Plant", "Flower Bud" if tag == "花" else "Flower Plant", None
    if t in (1, 3, 32, 77) and bag == 13:
        return "Sapling", {1: "Tree", 3: "Wild Plant", 32: "Shrub"}.get(t, "Sapling"), None
    if t == 5:
        return "Fruit", "Bush Fruit", None
    return "Misc", tag or str(t), None


def entities():
    en = textmap("EN")
    ru = textmap("RU")
    ids = {r["id"]: r for r in load("BIdCfg")}
    items = {}
    for r in load("BItemCfg"):
        items[r["id"]] = r
    sets = {i: norm(en.get(str(r["textid_name"]), "")) for i, r in ids.items() if r.get("type") == 500}
    sc = set(load_json(CACHE / "starcove_ids.json")["ids"])
    out = []
    for i, it in items.items():
        bag = it.get("bagtype")
        r = ids.get(i)
        if bag not in SCOPE_BAGS or not r:
            continue
        raw_name = en.get(str(r.get("textid_name")), "")
        name = norm(raw_name)
        if not name or re.search(r"\bTest\b|Placeholder|\(Deprecated\)|Dummy", name):
            continue
        icon_asset = (it.get("tooltableicon") or it.get("icon") or "").rsplit("/", 1)[-1]
        icon_id = int(m.group(1)) if (m := re.match(r"(\d+)_", icon_asset)) else i
        e = {"id": i, "name": name, "name_raw": raw_name, "name_ru": norm(ru.get(str(r.get("textid_name")), "")),
             "dm_type": r.get("type"), "tag_type": r.get("tag_type"), "tag_showtype": r.get("tag_showtype"),
             "tag_ingredients": r.get("tag_ingredients"), "bag": bag, "rank": it.get("rank", 0),
             "quality": QUALITY[it.get("rank", 0)], "price": it.get("price"), "icon_asset": icon_asset,
             "icon_id": icon_id, "set": sets.get(it.get("setid")), "setid": it.get("setid"),
             "live_starcove": i in sc}
        if r.get("type") in CREATURE_TYPES:
            t = r["type"]
            if t in (7, 50):
                e["category"], e["type"] = "Aquatic Creatures", "Freshwater Fish" if t == 7 else "Saltwater Fish"
                e["size"] = {"小型鱼": "Small", "中型鱼": "Medium", "大型鱼": "Large"}.get(r.get("subtypename"))
            elif t == 26:
                base = (r.get("tag_type") or "").split(",")[0]
                e["category"], e["subtype"] = "Shore-Dwellers", CRE_TYPE.get(base)
                e["type"] = SHORE_COARSE.get(e["subtype"], e["subtype"])
            else:
                base = (r.get("tag_type") or "").split(",")[0]
                e["category"], e["subtype"] = "Land Creatures", CRE_TYPE.get(base)
                e["type"] = e["subtype"]
            e["kind"] = "creature"
            e["special"] = None if e["set"] else "quest/event variant (not in Omnidex sets)"
        else:
            e["category"], e["type"], e["variant"] = item_category(r, it, name)
            e["kind"] = "item"
        out.append(e)
    return out


def merge_by_name(ents):
    """Одинаковые имена (квестовые копии, разные id одного предмета) -> одна запись, остальные id в game_ids."""
    groups = collections.defaultdict(list)
    for e in ents:
        groups[(e["kind"], e["name"])].append(e)
    res = []
    for (_, _), g in groups.items():
        g.sort(key=lambda e: (not e["live_starcove"], e.get("special") is not None, e["setid"] is None, e["id"]))
        p = dict(g[0])
        p["game_ids"] = [e["id"] for e in g]
        res.append(p)
    return res


BAGS = {1: "Creatures", 10: "Crop Seeds", 11: "Crop Plants", 12: "Plant Seeds", 13: "Plant Saplings", 14: "Food",
        15: "Farming Backpack", 16: "Flower Seeds", 23: "Composter", 24: "Flower Plant", 27: "Materials"}
SRC_ORDER = ["petitplanet.wiki", "fextralife", "gamenavi", "petitplanetrecipes", "petitplanetwiki.net", "petitorial",
             "miracleparade"]


def main():
    ents = merge_by_name(entities())
    src = load_json(CACHE / "item_sources.json")
    by_src_name = {s: set(v["keys"]) for s, v in src.items()}
    by_src_id = {s: set(v["ids"]) for s, v in src.items()}
    for e in ents:
        ids, k = set(e["game_ids"]), key(e["name"])
        e["sources"] = ["datamine"] + (["starcove"] if e["live_starcove"] else [])
        e["sources"] += [s for s in SRC_ORDER if ids & by_src_id.get(s, set()) or k in by_src_name.get(s, set())]
    dropped = sorted(e["name"] for e in ents if len(e["sources"]) == 1 and e["category"] != "Misc")
    ents = [e for e in ents if len(e["sources"]) > 1 and e["category"] != "Misc"]
    by_key = {key(e["name"]): e for e in ents}
    for old, new in load_json(CACHE / "wiki_renames.json").items():
        if key(new) in by_key:
            e = by_key[key(new)]
            e["renamed_from"] = old
            if "petitplanet.wiki" not in e["sources"]:
                e["sources"].insert(2 if e["live_starcove"] else 1, "petitplanet.wiki")

    out = {"creature": [], "item": []}
    for e in ents:
        aliases = [e["name_raw"]] if e["name_raw"] != e["name"] else []
        if e.get("renamed_from"):
            aliases.append(e["renamed_from"])
        rec = {"name": e["name"], "aliases": aliases, "name_ru": e["name_ru"], "category": e["category"],
               "type": e["type"], "quality": e["quality"], "group": e["set"], "sources": e["sources"],
               "id": e["id"], "game_ids": e["game_ids"], "icon_id": e["icon_id"], "icon_asset": e["icon_asset"],
               "inventory_tab": BAGS.get(e["bag"], e["bag"]), "sell_price": e["price"], "on_starcove": e["live_starcove"]}
        for f in ("subtype", "variant", "size"):
            if e.get(f) and (f != "subtype" or e[f] != e["type"]):
                rec[f] = e[f]
        out[e["kind"]].append(rec)
    order = {"Aquatic Creatures": 0, "Land Creatures": 1, "Shore-Dwellers": 2}
    out["creature"].sort(key=lambda x: (order.get(x["category"], 9), x["group"] or "~", x["name"]))
    out["item"].sort(key=lambda x: (x["category"] or "~", x["type"] or "", x["name"]))
    d = out_dir("database")
    dump(d / "creatures.json", out["creature"])
    dump(d / "items.json", out["item"])
    dump(d / "dropped_datamine_only.json", dropped)
    print("items", len(out["item"]), "creatures", len(out["creature"]), "datamine-only (excluded)", len(dropped))


if __name__ == "__main__":
    main()
