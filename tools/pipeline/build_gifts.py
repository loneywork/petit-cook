"""build/gifts/gifts.json from the live_1.0 datamine (vendor/CozyGameData, read-only).

Sources (ExcelBinOutput): BNpcEmotionCfg (gameplay prefs), BNpcLabelCfg + BLabelColumnCfg (Starcove labels),
BNpcCfg (names, birthdays), BIdCfg (names + tag_* columns), BItemCfg (rank), BItemFavorCfg (base Bond),
BNpcSpecialSourceCfg (secret recipe / BFF outfit), BFavorLevelCfg (level exp). Text: TextMapEN/RU/CHS.
"""
import json
from collections import defaultdict

from common import CACHE, EXCEL as X, VENDOR as VD, load as load_json, out_dir

ROOT = out_dir("gifts")
WIKI = load_json(CACHE / "wiki_names.json")  # frozen petitplanet.wiki names (old app names) for app_name_aliases


def load(name):
    return json.loads((X / f"{name}.json").read_text(encoding="utf-8"))


EN = json.loads((VD / "TextMap/TextMapEN.json").read_text(encoding="utf-8"))
RU = json.loads((VD / "TextMap/TextMapRU.json").read_text(encoding="utf-8"))
CHS = json.loads((VD / "TextMap/TextMapCHS.json").read_text(encoding="utf-8"))

# Tag ids used in BNpcEmotionCfg.tag / BNpcLabelCfg.labelsource (labelstyle 1). The id dictionary itself is not in
# ExcelBinOutput; each id was decoded by aligning Starcove label order (orderindex) with the in-game label lists and
# checked for consistency across neighbours (see REPORT.md). rule = (BIdCfg column(s), CHS value) or a type rule.
T, S, M, ST, FM = "tag_type", "tag_showtype", "tag_material", "tag_style", "tag_foodmaterials"
TAGS = {
    20: ("Aquatic Creature", "Aquatic Creature", "水生生物", ("types", {7, 50})),
    21: ("Shore-Dweller", "Shore-Dweller", "赶海生物", ("types", {26})),
    32: ("Butterfly", "Butterfly", "蝴蝶", ((T, S), "蝴蝶")),
    33: ("Beetle", "Beetle", "甲虫", ((T, S), "甲虫")),
    34: ("Flower", "Flower", "花", ((T, S), "花")),
    54: ("Tree Fruit", "Tree Fruit", "树生水果", ((S,), "水果")),
    20016: ("Red", "Red", "红色", (("tag_color",), "红色")),
    20020: ("Blue", "Blue", "蓝色", (("tag_color",), "蓝色")),
    20021: ("Purple", "Purple", "紫色", (("tag_color",), "紫色")),
    20022: ("Black", "Black", "黑色", (("tag_color",), "黑色")),
    20024: ("White", "White", "白色", (("tag_color",), "白色")),
    20025: ("Multicolor", "Multicolor", "彩色", (("tag_color",), "彩色")),
    242481332: ("Yellow", "Yellow", "黄色", (("tag_color",), "黄色")),
    583365340: ("Green", "Green", "绿色", (("tag_color",), "绿色")),
    1494237850: ("Teal", "Teal", "青色", (("tag_color",), "青色")),
    1571314128: ("Brown", "Brown", "棕色", (("tag_color",), "棕色")),
    1088018162: ("Orange", "Orange", "橙色", (("tag_color",), "橙色")),
    20027: ("Natural Fiber", "Natural Fiber", "藤草", ((M,), "藤草")),
    20029: ("Wood", "Wood", "木制", ((M,), "木制")),
    20033: ("Plastic", "Plastic", "塑料", ((M,), "塑料")),
    20034: ("Glass", "Glass", "玻璃", ((M,), "玻璃")),
    20035: ("Metal", "Metal", "金属", ((M,), "金属")),
    1322850354: ("Stone", "Stone (Material)", "石制", ((M,), "石制")),
    721186218: ("Bamboo", "Bamboo (Material)", "竹制", ((M,), "竹制")),
    778805171: ("Yarn", "Yarn (Material)", "毛线", ((M,), "毛线")),
    958023880: ("Romantic", "Romantic", "浪漫", ((ST,), "浪漫")),
    27321528: ("Sporty", "Sporty", "运动", ((ST,), "运动")),
    1547059850: ("Classic", "Classic", "古典", ((ST,), "古典")),
    30020: ("Desk", "Desk", "书桌", ((T,), "书桌")),
    30023: ("Bookshelf", "Bookshelf", "书架", ((T,), "书架")),
    30050: ("Fridge", "Fridge", "冰箱", ((T,), "冰箱")),
    30060: ("Bathtub", "Bathtub", "浴缸", ((T,), "浴缸")),
    30079: ("Plushie", "Plushie", "玩偶", ((T,), "玩偶")),
    1528694001: ("Street Decor", "Street Decor", "街道装饰", ((T, S), "街道装饰")),
    1804759615: ("Farm Decor", "Farm Decor", "农牧装饰", ((T, S), "农牧装饰")),
    2146247943: ("Water Feature", "Water Feature", "水景", ((T, S), "水景")),
    36761318: ("Study Supplies", "Study Supplies", "学术用品", ((T,), "学术用品")),
    784656847: ("Dress", "Dress", "连衣裙", ((T, S), "连衣裙")),
    194689530: ("Slippers", "Slippers", "拖鞋", ((T, S), "拖鞋")),
    331871480: ("Headwear", "Headwear", "头戴物", ((S,), "头戴物")),
    1410674724: ("Glasses", "Glasses", "眼镜", ((T,), "眼镜")),
    1605788176: ("Contains Fruit", "Contains Fruit", "含水果", ((FM,), "含水果")),
    540710551: ("Contains Tomato", "Contains Tomato", "含番茄", ((FM,), "含番茄")),
    1974432427: ("Contains Seafood", "Contains Seafood", "含海鲜", ((FM,), "含海鲜")),
    388911016: ("Pepper", "Pepper (Type)", "辣椒", ((T,), "辣椒")),
    88152312: ("Pineapple", "Pineapple", "菠萝", ((T,), "菠萝")),
    1471186601: ("Grilled Dish", "Grilled Dish", "烧烤", ((S,), "烧烤")),
    997066593: ("Stew", "Stew", "炖菜", ((S,), "炖菜")),
    1368036611: ("Dessert", "Dessert", "甜点", ((S,), "甜点")),
    1309208687: ("Meat Dish", "Meat Dish", "荤菜", ((S,), "荤菜")),
    1755289241: ("Vegetarian Dish", "Veggie", "素菜", ((S,), "素菜")),
    933641493: ("Drink", "Drink", "饮品", ((S,), "饮品")),
    1617856128: ("Mysterious Dish", "Mysterious Dish", "神秘菜肴", ((S,), "神秘菜肴")),
    120795024: ("Fertilizer", "Fertilizer", "肥料", ("types", {81})),
}

# BIdCfg.type -> BItemFavorCfg.tag_type group (inferred from type contents; see mechanics.md)
GROUP_BY_TYPE = {20: "服装", 9: "家具", 66: "生物", 63: "生物", 7: "生物", 50: "生物", 26: "生物",
                 75: "作物果实", 8: "Diy素材"}
GROUP_EN = {"服装": "Clothing", "家具": "Furniture", "烹饪制造": "Cooked dish", "作物果实": "Crop/fruit",
            "生物": "Creature", "Diy素材": "DIY material"}
GIFT_TYPES = set(GROUP_BY_TYPE) | {204, 81, 77, 72, 69}
# app (petitplanet.wiki) name -> in-game name, where normalisation is not enough
MANUAL_ALIASES = {"Tomato & Shoot Borscht": "Tomato & Bamboo Shoot Borscht",
                  "Dreamy Seabreeze Lobster Stew": "Seabreeze Lobster Stew"}
SKIP_WORDS = ("Test ", "(Deprecated)", "(Obsolete)", "Dummy Handheld", "_Drinkable", "Placeholder")


def ru_for(chs, en):
    for h, v in CHS.items():
        if v == chs and EN.get(h) == en and RU.get(h):
            return RU[h]
    for h, v in EN.items():
        if v == en and RU.get(h):
            return RU[h]
    return None


def split(v):
    return {x.strip() for x in str(v).replace("，", ",").replace(";", ",").split(",") if x.strip()}


ids = {r["id"]: r for r in load("BIdCfg")}
items = {r["id"]: r for r in load("BItemCfg")}
favor = {(r["tag_type"], r["rank"]): r["favor"] for r in load("BItemFavorCfg")}


def name(i, lang=EN):
    return lang.get(str(ids.get(int(i), {}).get("textid_name", 0)))


def tags_of(r):
    out = set()
    cols = {k: split(v) for k, v in r.items() if k.startswith("tag_") and v}
    for tid, (label, _alias, _chs, rule) in TAGS.items():
        if rule[0] == "types":
            hit = r["type"] in rule[1]
        else:
            hit = any(rule[1] in cols.get(c, ()) for c in rule[0])
        if hit:
            out.add(tid)
    return out


def group_of(r):
    if "烹饪制造" in split(r.get("tag_ingredients", "")):
        return "烹饪制造"
    if r["type"] == 204:
        return "作物果实"
    return GROUP_BY_TYPE.get(r["type"])


# ---------- neighbours
npcs = {r["id"]: r for r in load("BNpcCfg")}
emo = defaultdict(dict)
for r in load("BNpcEmotionCfg"):
    emo[r["npcid"]][r["emotionid"]] = {"ids": [int(x) for x in str(r.get("id", "")).split(";") if x.strip()],
                                       "tags": [int(x) for x in str(r.get("tag", "")).split(";") if x.strip()]}
labels = defaultdict(list)
for r in load("BNpcLabelCfg"):
    labels[r["npcid"]].append(r)
special = {r["npcid"]: r for r in load("BNpcSpecialSourceCfg")}
EMO_NAME = {1: "love", 2: "like", 4: "dislike"}  # BLabelColumnCfg: 1 Loves, 2 Likes, 4 Dislikes, 100 About

WEB = {"Mors", "Mobai", "Glenn", "Elsasani", "Trixie"}
neighbors = {}
for nid, n in sorted(npcs.items()):
    nm = EN.get(str(n["textid_name"]))
    if n.get("identitytype") not in (1, 2) or not (n.get("birthmonth") or nid in labels):
        continue
    if n.get("identitytype") == 1 and nm not in WEB:
        continue
    e = emo.get(nid, {})

    def lab(emotion):
        lst = e.get(emotion, {"ids": [], "tags": []})
        return [name(i) for i in lst["ids"]] + [TAGS[t][1] if t in TAGS else f"?{t}" for t in lst["tags"]]

    starcove = []
    for r in sorted(labels.get(nid, []), key=lambda r: (r["labelemotion"], r["orderindex"])):
        if r["labelemotion"] not in EMO_NAME:
            continue
        s = int(r["labelsource"])
        starcove.append({"tier": EMO_NAME[r["labelemotion"]],
                         "label": name(s) if r["labelstyle"] == 2 else (TAGS[s][0] if s in TAGS else f"?{s}"),
                         "kind": "item" if r["labelstyle"] == 2 else "tag", "source_id": s,
                         "order": r["orderindex"], "unlockway": r.get("unlockway", 0)})
    sp = special.get(nid, {})
    active = bool(e)
    neighbors[nm] = {
        "id": nid, "name_ru": RU.get(str(n["textid_name"])),
        "birthday": f"{n['birthmonth']:02d}-{n['birthday']:02d}" if n.get("birthmonth") else None,
        "has_bond": n.get("identitytype") == 2, "gifts_active_1_0": active,
        "loves": lab(1), "likes": lab(2), "dislikes": lab(4),
        "loves_ru": [name(i, RU) for i in e.get(1, {}).get("ids", [])],
        "starcove_labels": starcove,
        "secret_recipe": (name(sp["cookrecipeid"]) or "").replace("Secret Recipe: ", "") or None if sp else None,
        "bff_outfit": name(sp["coupleoutfitsid"]) if sp.get("coupleoutfitsid") else None,
        "favortype": n.get("favortype"),
        "sources": ["datamine live_1.0: BNpcEmotionCfg" if active else "datamine: no BNpcEmotionCfg row",
                    "BNpcLabelCfg (Starcove)", "BNpcCfg (birthday)"],
    }
    if not active and starcove:
        neighbors[nm]["note"] = "Starcove labels exist but no BNpcEmotionCfg row: not giftable/unreleased in 1.0"
        neighbors[nm]["loves"] = [x["label"] for x in starcove if x["tier"] == "love"]
        neighbors[nm]["likes"] = [TAGS[x["source_id"]][1] if x["kind"] == "tag" and x["source_id"] in TAGS
                                  else x["label"] for x in starcove if x["tier"] == "like"]
        neighbors[nm]["dislikes"] = [TAGS[x["source_id"]][1] if x["kind"] == "tag" and x["source_id"] in TAGS
                                     else x["label"] for x in starcove if x["tier"] == "dislike"]
    if n.get("identitytype") == 1:
        neighbors[nm]["note"] = "Coordinator (identitytype 1): no Bond, no gift preferences"

# ---------- items
by_name = defaultdict(list)
for i, r in ids.items():
    if r["type"] not in GIFT_TYPES or i not in items:
        continue
    nm = name(i)
    if not nm or any(w in nm for w in SKIP_WORDS):
        continue
    by_name[nm].append(r)

item_tags, item_info, reactions = {}, {}, {}
active_npcs = {nm: n for nm, n in neighbors.items() if n["gifts_active_1_0"]}
for nm, rows in sorted(by_name.items()):
    tids = set().union(*(tags_of(r) for r in rows))
    r0 = rows[0]
    rank = items[r0["id"]].get("rank")
    grp = group_of(r0)
    item_tags[nm] = sorted(TAGS[t][1] for t in tids)
    item_info[nm] = {"ids": [r["id"] for r in rows], "name_ru": name(r0["id"], RU), "type": r0["type"],
                     "rank": rank, "favor_group": GROUP_EN.get(grp),
                     "base_bond": favor.get((grp, rank)) if grp and rank else None,
                     "in_game_tags": sorted(TAGS[t][0] for t in tids)}
    rid = {r["id"] for r in rows}
    react = {"love": [], "like": [], "dislike": []}
    for n_name, n in active_npcs.items():
        e = emo[n["id"]]
        if rid & set(e.get(1, {}).get("ids", [])):
            react["love"].append(n_name)
            continue
        dis = rid & set(e.get(4, {}).get("ids", [])) or tids & set(e.get(4, {}).get("tags", []))
        lik = tids & set(e.get(2, {}).get("tags", []))
        if dis:
            react["dislike"].append(n_name + (" (also has a liked tag)" if lik else ""))
        elif lik:
            react["like"].append(n_name)
    if any(react.values()):
        reactions[nm] = react


def norm(s):
    return s.replace("\u2011", "-").replace("\u00a0", " ").casefold().strip()


by_norm = {norm(k): k for k in item_tags}
aliases = {}
for f, key in (("items", "name"), ("creatures", "name"), ("dishes", "page_name")):
    for row in WIKI[f]:
        n = row.get(key)
        if not n or n in item_tags:
            continue
        target = MANUAL_ALIASES.get(n) or by_norm.get(norm(n))
        if target:
            aliases[n] = target

out = {
    "meta": {"source": "vendor/CozyGameData live_1.0 " + json.loads((VD / "version.json").read_text())["dataBranch"]
             + f" d{json.loads((VD / 'version.json').read_text())['dataRevision']}",
             "tag_ids": {str(k): {"label_en": v[0], "wiki_alias": v[1], "chs": v[2],
                                  "label_ru": ru_for(v[2], v[0]),
                                  "rule": (f"BIdCfg.type in {sorted(v[3][1])}" if v[3][0] == "types"
                                           else f"BIdCfg.{'|'.join(v[3][0])} contains '{v[3][1]}'")}
                         for k, v in TAGS.items()},
             "base_bond_table": {f"{GROUP_EN[g]} rank {r}": f for (g, r), f in sorted(favor.items())}},
    "neighbors": neighbors,
    "item_tags": item_tags,
    "item_info": item_info,
    "item_reactions": reactions,
    "app_name_aliases": aliases,
}
(ROOT / "gifts.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print("neighbors", len(neighbors), "items", len(item_tags), "with reactions", len(reactions))
