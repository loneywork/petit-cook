"""Decode cooking recipes from the live_1.0 client datamine (vendor/CozyGameData, read-only) -> build/recipes/datamine_recipes.json."""
import json

from common import VENDOR, out_dir

RAW = out_dir("recipes")

TAG = {
    "水果": "Fruit", "蔬菜": "Vegetable", "谷物": "Grain", "稻米": "Rice", "小麦": "Wheat", "玉米": "Corn",
    "荤菜": "Meat (Type)", "素菜": "Produce", "鱼": "Fish", "淡水鱼": "Freshwater Fish", "海鱼": "Saltwater Fish",
    "海鲜": "Seafood", "蟹": "Crab", "虾": "Shrimp", "龙虾": "Lobster", "贝类": "Shellfish", "海胆": "Sea Urchin (Type)",
    "鲜花": "Flower", "蘑菇": "Mushroom", "番茄": "Tomato", "土豆": "Potato", "辣椒": "Pepper", "甜瓜": "Melon",
    "胡萝卜": "Carrot", "大蒜": "Garlic", "黄瓜": "Cucumber", "卷心菜": "Cabbage", "菠萝": "Pineapple", "蓝莓": "Blueberry",
    "草莓": "Strawberry", "茄子": "Eggplant", "火龙果": "Dragon Fruit", "百香果": "Passion Fruit",
    "黄色水果": "Yellow Fruit", "红色水果": "Red Fruit", "绿色水果": "Green Fruit", "蓝色水果": "Blue Fruit",
    "绿色蔬菜": "Green Vegetable", "红色蔬菜": "Red Vegetable", "黄色蔬菜": "Yellow Vegetable",
}
QTAG = {"紫色": "Rare", "金色": "Stellar"}
WARE = {2: "Cooking Pot", 4: "Oven", 5: "Blender"}
RANK = {1: "Uncommon", 2: "Rare", 3: "Stellar"}
DISH_TYPE = {"主食": "Main Dish", "烧烤": "Grilled Dish", "汤羹": "Soup", "炖菜": "Stew", "炒菜": "Stir-Fry",
             "炸物": "Fried Food", "甜点": "Dessert", "饮品": "Drink", "神秘菜肴": "Mysterious"}
MEAT_KIND = {"荤菜": "Meat", "素菜": "Veggie", "荤素菜": "Mixed"}
TASTE = {"甜": "Sweet", "咸": "Savory"}


def load(name):
    return json.loads((VENDOR / "ExcelBinOutput" / f"{name}.json").read_text())


def main():
    en = json.loads((VENDOR / "TextMap" / "TextMapEN.json").read_text())
    ru = json.loads((VENDOR / "TextMap" / "TextMapRU.json").read_text())
    T = lambda h, m=en: (m.get(str(h)) or "").replace("\u00a0", " ") or None
    bid = {x["id"]: x for x in load("BIdCfg")}
    item = {x["id"]: x for x in load("BItemCfg")}
    buff = {x["id"]: x for x in load("BBuffCfg")}
    npc = {x["id"]: T(x["textid_name"]) for x in load("BNpcCfg")}
    src = {x["sourceid"]: T(x["textid_sourcedescription"]) for x in load("BSourceCfg")}
    cat = {c["id"]: T(c["textid_desc"]) for c in load("BCookRecipeCategoryCfg")}
    bff = {x["cookrecipeid"]: npc.get(x["npcid"]) for x in load("BNpcSpecialSourceCfg")}
    bday = {x["npcspecialgift"]: npc.get(x["npcid"]) for x in load("BNpcBirthdayGiftPoolCfg") if x.get("npcspecialgift")}
    neg = {x["id"]: WARE.get(x["cookwaretype"]) for x in load("BCookNegativeCategoryCfg")}
    pools = {}
    for r in load("BRandomPoolCfg"):
        if str(r.get("configid", ""))[:3] in ("211", "214"):
            pools.setdefault(r["configid"], set()).add((r["id"], r.get("name")))
    ultimate = {}
    for u in load("BCookUltimateDishCfg"):
        ultimate.setdefault(u["id"], {"tag": u["tag"], "by_chef_level": {}})["by_chef_level"][u["cheflevel"]] = u["cookcountprobstr"]
    name_of = lambda i: T(bid.get(i, {}).get("textid_name"))
    ru_of = lambda i: T(bid.get(i, {}).get("textid_name"), ru)

    def bname(b):
        x = buff.get(int(b))
        return T(x["textid_buffname"]) if x else f"buff:{b}"

    def bdesc(b):
        x = buff.get(int(b))
        return T(x.get("textid_buffdescription")) if x else None

    out = []
    for r in load("BCookRecipeCfg"):
        rid, iid = r["cookrecipeid"], r["itemid"]
        if not (str(rid)[:3] in ("211", "214") or iid == 2040002):
            continue
        slots = []
        for i in range(1, 5):
            t, fixed = r.get(f"ingredientstype{i}"), r.get(f"ingredientsid{i}")
            if fixed:
                slots.append({"raw": str(fixed), "alts": [{"item": name_of(fixed), "quality": None}]})
            elif t:
                alts = []
                for alt in t.split("|"):
                    parts = [p.removeprefix("食材_") for p in alt.split("&")]
                    q = next((QTAG[p] for p in parts if p in QTAG), None)
                    tags = [TAG.get(p, "?" + p) for p in parts if p not in QTAG]
                    alts.append({"tag": tags[0] if len(tags) == 1 else tags, "quality": q})
                slots.append({"raw": t, "alts": alts})
        it, b = item.get(iid, {}), bid.get(iid, {})
        show = (b.get("tag_showtype") or "").split(",")
        buffs = [{"buff_id": int(x), "effect": bname(x), "chance": int(p), "description": bdesc(x)}
                 for x, p in zip((r.get("buffidlist") or "").split("|") if r.get("buffidlist") else [],
                                 (r.get("buffproblist") or "").split("|"))]
        gifts = [{"buff_id": int(x), "effect": bname(x), "chance": int(p)}
                 for x, p in zip((r.get("givebuffidlist") or "").split("|") if r.get("givebuffidlist") else [],
                                 (r.get("givebuffproblist") or "").split("|"))]
        out.append({
            "recipe_id": rid, "item_id": iid,
            "name": name_of(iid), "recipe_text_name": T(r["textid_cookrecipename"]), "ru": ru_of(iid),
            "recipe_item_name": name_of(rid), "description": T(it.get("textid_itemdescribe")),
            "category_id": r["category"], "category": cat.get(r["category"]),
            "recipetype": r["recipetypestr"], "showtype": r.get("showtype"),
            "kitchenware": WARE.get(r["cookwaretype"]) or neg.get(iid), "cookwaretype": r["cookwaretype"],
            "chef_level": r.get("cheflevel"), "rank": r.get("rank"),
            "quality": RANK.get(it.get("rank")), "strength": it.get("powerrecovery"), "price": it.get("price"),
            "dynamic_price": not r.get("isnondynamicprice"),
            "dish_type": [DISH_TYPE.get(s, MEAT_KIND.get(s, s)) for s in show if s],
            "taste": [TASTE[t] for t in (r.get("tastetype") or "").split("|") if t in TASTE],
            "cook_time_s": r.get("cooktime"), "rot_time_s": r.get("rottime"),
            "slots": slots, "effects": buffs, "gift_effects": gifts,
            "effect_stacks_by_star": r.get("startobuffeffectcount"),
            "secret_npc": npc.get(r.get("secretnpcid")) if r.get("secretnpcid") else None,
            "bff_reward_of": bff.get(rid), "birthday_letter_from": bday.get(rid),
            "recipe_item_sources": [src.get(s) for s in item.get(rid, {}).get("sourceid") or []],
            "reward_pools": sorted([p, n] for p, n in pools.get(rid, ())),
            "upgrades_to": name_of(r["advancedishid"]) if r.get("advancedishid") else None,
            "miracle": ultimate.get(iid),
            "is_miracle": "奇迹菜" in (b.get("tag_type") or ""),
        })
    out.sort(key=lambda x: x["recipe_id"])
    (RAW / "datamine_recipes.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(len(out))


if __name__ == "__main__":
    main()
