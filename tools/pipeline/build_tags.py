"""Cooking tag membership from the live_1.0 client datamine -> build/tags/{client_tags,client_items,client_recipes,tags}.json.

BinOutput: Json/NewTag/TagStructure_EntityTag.json, Json/NewTag/Data/EntityTag/TagUIData.json,
Json/Entities/TagToIdMappingCfg.json (sparse checkout, see tools/update_data.sh).
"""
import json
from collections import defaultdict
from pathlib import Path

from common import BINOUT, VENDOR as V, out_dir

HERE = out_dir("tags")


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def text_hash(key):
    h = 0
    for b in key.encode("utf-8"):
        h = (h * 31 + b) & 0xFFFFFFFF
    return h


TM = load(V / "TextMap/TextMapEN.json")
IDS = {}
for row in load(V / "ExcelBinOutput/BIdCfg.json"):
    IDS[row["id"]] = row  # duplicate ids: last wins (README)
ITEMS = {}
for row in load(V / "ExcelBinOutput/BItemCfg.json"):
    ITEMS[row["id"]] = row
RECIPES = load(V / "ExcelBinOutput/BCookRecipeCfg.json")
TREE = {int(k): v for k, v in load(BINOUT / "NewTag/TagStructure_EntityTag.json")["AllNodes"].items()}
T2ID = {int(k): v["idList"] for k, v in load(BINOUT / "Entities/TagToIdMappingCfg.json").items()}
UI = list(load(BINOUT / "NewTag/Data/EntityTag/TagUIData.json").values())[0]
BY_NAME = {v["TagName"]: k for k, v in TREE.items()}


def nm(i):
    r = IDS.get(i)
    s = TM.get(str(r["textid_name"])) if r else None
    return s.replace("\u2011", "-").replace("&shy;", "") if s else f"#{i}"


def tag_en(tid):
    ui = UI.get(str(tid)) or {}
    key = ((ui.get("nameInGame") or {}).get("textId") or "").strip()
    return TM.get(str(text_hash(key))) if key else None


FOOD = {k: v for k, v in TREE.items() if v["TagName"].startswith("食材")}
# English labels used by petitplanet.wiki recipe bucket / the app for slot tags
WIKI_LABEL = {"食材_荤菜": "Meat (Type)", "食材_海胆": "Sea Urchin (Type)", "食材_虾": "Shrimp", "食材_品阶": None,
              "食材_百香果": "Passion Fruit", "食材_肉": "Meat", "食材_蛋": "Egg", "食材_奶": "Milk", "食材_芒果": "Mango"}


def ancestors(tid):
    out = []
    while tid in TREE and TREE[tid]["ParentId"] in TREE:
        tid = TREE[tid]["ParentId"]
        out.append(tid)
    return out


def direct_tags(i):
    row = IDS.get(i, {})
    toks = set()
    for f in ("tag_ingredients", "tag_type", "tag_showtype", "tag_property"):
        toks |= {t.strip() for t in (row.get(f) or "").split(",") if t.strip()}
    return {BY_NAME[t] for t in toks if t in BY_NAME and t.startswith("食材")}


def closure(i):
    s = set()
    for t in direct_tags(i):
        s.add(t)
        s |= set(ancestors(t))
    return s


def rank(i):
    return ITEMS.get(i, {}).get("rank")


QUAL = {"食材_紫色": "Rare", "食材_金色": "Stellar"}


def label(tagname):
    if tagname in WIKI_LABEL and WIKI_LABEL[tagname]:
        return WIKI_LABEL[tagname]
    tid = BY_NAME[tagname]
    return tag_en(tid) or TREE[tid]["EnumName"]


def slot_expr(expr):
    """'食材_紫色&食材_小麦|食材_紫色&食材_鱼' -> list of alternatives, each {tags:[...], quality}"""
    alts = []
    for alt in expr.split("|"):
        parts = alt.split("&")
        q = [QUAL[p] for p in parts if p in QUAL]
        alts.append({"tags": [p for p in parts if p not in QUAL], "quality": q[0] if q else None})
    return alts


def main():
    # 1. per-tag membership straight from the client lookup table (already hierarchy-expanded)
    tags = {}
    check = {}
    for tid, node in sorted(FOOD.items(), key=lambda kv: kv[1]["TagName"]):
        members = sorted(T2ID.get(tid, []))
        derived = sorted(i for i in IDS if tid in closure(i))
        check[node["TagName"]] = {"lookup_only": [nm(i) for i in set(members) - set(derived)],
                                  "tree_only": [nm(i) for i in set(derived) - set(members)]}
        tags[node["TagName"]] = {
            "tag_id": tid, "enum": node["EnumName"], "display_name_en": tag_en(tid),
            "parent": TREE[node["ParentId"]]["TagName"] if node["ParentId"] in TREE else None,
            "children": [TREE[c]["TagName"] for c in node["Children"] if c in TREE],
            "member_ids": members,
            "members": [nm(i) for i in members],
        }
    # 2. recipe slots
    recipes = []
    for r in RECIPES:
        slots = []
        for n in range(1, 5):
            if r.get(f"ingredientsid{n}"):
                slots.append({"slot": n, "item_id": r[f"ingredientsid{n}"], "item": nm(r[f"ingredientsid{n}"])})
            elif r.get(f"ingredientstype{n}"):
                slots.append({"slot": n, "expr": r[f"ingredientstype{n}"], "alternatives": [
                    {"tags": [label(t) for t in a["tags"]], "quality": a["quality"]} for a in slot_expr(r[f"ingredientstype{n}"])]})
        if slots:
            recipes.append({"id": r["cookrecipeid"], "name": TM.get(str(r["textid_cookrecipename"])),
                            "cookwaretype": r.get("cookwaretype"), "category": r.get("category"), "slots": slots})
    # 3. per-item view
    items = {}
    for i in sorted({i for t in FOOD for i in T2ID.get(t, [])}):
        ts = sorted(TREE[t]["TagName"] for t in FOOD if i in T2ID.get(t, []))
        items[nm(i)] = {"id": i, "rank": rank(i), "tags": ts, "tags_en": sorted({label(t) for t in ts if label(t)}),
                        "direct": sorted(TREE[t]["TagName"] for t in direct_tags(i))}
    (HERE / "client_tags.json").write_text(json.dumps(tags, ensure_ascii=False, indent=1))
    (HERE / "client_items.json").write_text(json.dumps(items, ensure_ascii=False, indent=1))
    (HERE / "client_recipes.json").write_text(json.dumps(recipes, ensure_ascii=False, indent=1))
    (HERE / "lookup_vs_tree.json").write_text(json.dumps({k: v for k, v in check.items() if v["lookup_only"] or v["tree_only"]}, ensure_ascii=False, indent=1))
    print("tags", len(tags), "items", len(items), "recipes", len(recipes))
    build_app_tags(recipes)


# app/wiki slot label -> (client tag | item id, rule)
APP_TAGS = {
    "Produce": ("食材_素菜", "In-game label 'Produce' (tag Ingredients_Vegetarian). Children: Vegetable (incl. Mushroom, Bamboo), Grain, Fruit, Flower."),
    "Meat (Type)": ("食材_荤菜", "In-game label 'Meat' (tag Ingredients_Meat). Children: Fish, Seafood, Freshwater Catch (empty), Meat item, Egg, Milk."),
    "Fish": ("食材_鱼", "Fish = Freshwater Fish + Saltwater Fish + fish tagged only 'Fish'. Poisonous and trophy fish carry no fish tag."),
    "Freshwater Fish": ("食材_淡水鱼", "Client tag 淡水鱼 (EnumName is the swapped 'MarineFish', display 'Freshwater Fish')."),
    "Saltwater Fish": ("食材_海鱼", "Client tag 海鱼 (EnumName is the swapped 'FreshwaterFish', display 'Saltwater Fish')."),
    "Seafood": ("食材_海鲜", "Crab + Shrimp + Shellfish + Lobster + Sea Urchin + items tagged only 'Seafood' (starfish, sea squirt, sea cactus/pineapple, Giant Isopod, Sand Striker)."),
    "Shrimp": ("食材_虾", "Display name 'Shrimp & Lobster' but lobsters are NOT members (Lobster is a sibling tag); includes mantis shrimps and Deep-Sea Clawed Lobster."),
    "Lobster": ("食材_龙虾", "All 'Lobster'/'Spiny Lobster' creatures plus the Crayfish-type ones (True/Blue/Neptune/Spiny Blind Lobster, Langoustine). Not Deep-Sea Clawed Lobster (Shrimp), not Ornate Rock Lobster (no cooking tags)."),
    "Crayfish": ("食材_鳌虾", "Tag exists (display 'Crayfish') but no item carries it and no recipe uses it. Wiki 'Lobster / Crayfish' slots are plain Lobster slots in the client."),
    "Crab": ("食材_蟹", "All crabs including hermit crabs. Red Egg Crab is poisonous and has no crab tag."),
    "Hermit Crab (Type)": ("食材_蟹", "No such client tag. Hermit crabs carry 食材_蟹 (Crab); wiki 'Crab / Hermit Crab (Type)' slots are plain Crab slots."),
    "Shellfish": ("食材_贝类", "Oysters, cockles, scallops, abalones, Razor Clam, Melo Melo."),
    "Sea Urchin (Type)": ("食材_海胆", "Display name 'Sea Urchin'."),
    "Fruit": ("食材_水果", "All fruit incl. Plum, Avocado, Apple, Mango, Cactus Fruit and every crop variant. Colour tags are a separate branch and do not imply Fruit by themselves."),
    "Red Fruit": ("食材_红色水果", "Colour is per variant, not per crop."),
    "Yellow Fruit": ("食材_黄色水果", "Colour is per variant, not per crop."),
    "Green Fruit": ("食材_绿色水果", "Colour is per variant, not per crop."),
    "Blue Fruit": ("食材_蓝色水果", "Colour is per variant, not per crop."),
    "Vegetable": ("食材_蔬菜", "All vegetable crops and variants + Mushrooms + Bamboo Shoot."),
    "Red Vegetable": ("食材_红色蔬菜", "Colour is per variant."),
    "Yellow Vegetable": ("食材_黄色蔬菜", "Colour is per variant."),
    "Green Vegetable": ("食材_绿色蔬菜", "Colour is per variant; includes Bamboo Shoot."),
    "Purple Vegetable": ("食材_紫色蔬菜", "Not used by any recipe. Not a quality tag."),
    "Grain": ("食材_谷物", "Wheat + Rice + Corn, all variants."),
    "Mushroom": ("食材_蘑菇", "Also counts as Vegetable and Produce."),
    "Flower": ("食材_鲜花", "All cut flowers."),
    **{c: (t, f"Crop tag: every variant (Stunted/normal/Strange/Plump/Dreamcrown/<Colour> Crown) of {c}.") for c, t in [
        ("Wheat", "食材_小麦"), ("Rice", "食材_稻米"), ("Corn", "食材_玉米"), ("Tomato", "食材_番茄"), ("Potato", "食材_土豆"),
        ("Cabbage", "食材_卷心菜"), ("Pepper", "食材_辣椒"), ("Cucumber", "食材_黄瓜"), ("Carrot", "食材_胡萝卜"),
        ("Eggplant", "食材_茄子"), ("Garlic", "食材_大蒜"), ("Melon", "食材_甜瓜"), ("Pineapple", "食材_菠萝"),
        ("Strawberry", "食材_草莓"), ("Dragon Fruit", "食材_火龙果"), ("Blueberry", "食材_蓝莓"), ("Passion Fruit", "食材_百香果")]},
    **{n: (i, "Specific-item slot (BCookRecipeCfg.ingredientsidN): only this exact item id; it has no variants.") for n, i in [
        ("Meat", 2000050), ("Egg", 2000051), ("Milk", 2000052), ("Bamboo Shoot", 30268), ("Apple", 30161),
        ("Plum", 30169), ("Avocado", 30265), ("Mango", 30266), ("Cactus Fruit", 30267)]},
}
SRC_TAG = ["BinOutput/Json/Entities/TagToIdMappingCfg.json (gameplayTag -> idList, hierarchy-expanded)",
           "BinOutput/Json/NewTag/TagStructure_EntityTag.json (TagId/ParentId/Children)",
           "ExcelBinOutput/BIdCfg.json:tag_ingredients (direct tags)",
           "BinOutput/Json/NewTag/Data/EntityTag/TagUIData.json nameInGame.textId -> TextMap/TextMapEN.json"]
SRC_ITEM = ["ExcelBinOutput/BCookRecipeCfg.json:ingredientsid1..4", "ExcelBinOutput/BIdCfg.json", "ExcelBinOutput/BItemCfg.json"]


def clean(names):
    return sorted({n for n in names if "(Placeholder)" not in n})


def build_app_tags(recipes):
    used = defaultdict(set)  # app label -> qualities used in client recipes
    for r in recipes:
        for s in r["slots"]:
            for a in s.get("alternatives", []):
                for t in a["tags"]:
                    used[t].add(a["quality"])
            if "item" in s:
                used[s["item"]].add(None)
    rare = set(T2ID[BY_NAME["食材_紫色"]])
    gold = set(T2ID[BY_NAME["食材_金色"]])
    out = {}
    for label_, (ref, rule) in APP_TAGS.items():
        if isinstance(ref, int):
            ids_ = [ref]
            entry = {"client_item_id": ref, "members": [nm(ref)], "member_ids": ids_, "rule": rule,
                     "accepts_higher_quality": None, "accepts_variants": False,
                     "source": "Glenn's Goods (BStoreCfg groups 3090-3092, price 10, 10/day)" if ref >= 2000050 else
                     ("Bamboo tree 50270 (BTreeCfg.fruitid)" if ref == 30268 else "fruit tree (BSourceCfg 142/143)"),
                     "sources": SRC_ITEM + (["ExcelBinOutput/BStoreCfg.json", "ExcelBinOutput/BStorePageCfg.json", "ExcelBinOutput/BNpcCfg.json (id 3 = Glenn)"] if ref >= 2000050 else []),
                     "confidence": "high"}
            if ref in (2000050, 2000051, 2000052):
                entry["also_member_of"] = ["Meat (Type)"]
                entry["note"] = "Item tag 食材_%s exists but recipes reference the item id directly." % {2000050: "肉", 2000051: "蛋", 2000052: "奶"}[ref]
        else:
            tid = BY_NAME[ref]
            ids_ = sorted(i for i in T2ID.get(tid, []) if "(Placeholder)" not in nm(i))
            entry = {"client_tag": ref, "client_tag_id": tid, "in_game_label": tag_en(tid),
                     "members": clean(nm(i) for i in ids_), "member_ids": ids_, "rule": rule,
                     "accepts_higher_quality": True, "accepts_variants": True,
                     "sources": SRC_TAG, "confidence": "high"}
            q = {}
            if "Rare" in used.get(label_, ()) or label_ in ("Produce", "Meat (Type)"):
                q["Rare"] = clean(nm(i) for i in ids_ if i in rare)
            if "Stellar" in used.get(label_, ()) or label_ in ("Produce", "Meat (Type)"):
                q["Stellar"] = clean(nm(i) for i in ids_ if i in gold)
            if q:
                entry["quality_slots"] = q
                entry["quality_rule"] = ("'Rare X' slot = 食材_紫色&X (Premium tag), 'Stellar X' = 食材_金色&X (Prime tag). "
                                         "The two quality tags are siblings and no item has both, so a Stellar item does NOT "
                                         "satisfy a Rare slot and vice versa (data-level; matcher code not in dump).")
            if label_ in ("Crayfish", "Hermit Crab (Type)"):
                entry["accepts_higher_quality"] = None
                entry["confidence"] = "high"
        entry["used_in_client_recipes"] = sorted(q or "none" for q in used.get(label_, ())) or None
        out[label_] = entry
    out["_rules"] = {
        "slot_syntax": "BCookRecipeCfg.ingredientstypeN: '|' = OR between alternatives, '&' = AND (quality tag & category). ingredientsidN = exact item id. Every slot takes one item (sizeminN is always 1).",
        "hierarchy": "An item fits a category slot if it carries that tag or any descendant tag (TagToIdMappingCfg is already expanded; verified identical to own closure over BIdCfg.tag_ingredients + TagStructure_EntityTag).",
        "no_quality_slot": "Accepts every quality (Common..Stellar) and every variant carrying the tag.",
        "rare_slot": "Requires tag 食材_紫色 (in-game 'Premium'): exactly the Rare-rank items. Stellar items carry 食材_金色 instead.",
        "stellar_slot": "Requires tag 食材_金色 (in-game 'Prime'): Dreamcrown/<Colour> Crown crops and Stellar creatures. Stellar flowers (Starlace Bellflower, Champagne Canna, Frostwhite Winter Adonis) lack it; no recipe asks for a Stellar flower.",
        "untagged": "Poisonous creatures carry only 食材_毒性 and trophy fish/Ornate Rock Lobster carry no 食材 tag: they fit no category slot.",
        "cookware_ingredientstype": {{"煮锅": "Cooking Pot", "烤箱": "Oven", "榨汁机": "Blender"}[w["cookwarename"]]: [label(t) for t in w["ingredientstype"].split(",")]
                                     for w in load(V / "ExcelBinOutput/BCookWareCfg.json")},
        "cookware_ingredientstype_note": "BCookWareCfg.ingredientstype; exact gameplay meaning (freestyle filter vs. display) not confirmed.",
        "snapshot": json.loads((V / "version.json").read_text()).get("build"),
    }
    (HERE / "tags.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
