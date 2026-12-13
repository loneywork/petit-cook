"""build/prices/{prices,coverage}.json from the live_1.0 datamine in vendor/CozyGameData (authoritative, read-only).

Miracle Parade (dish range estimates, creature sell cross-check; cache/mp_*.json, refreshed by fetch_web.py --with-web)
and petitplanet.wiki (frozen names/qualities: cache/wiki_*.json) come from tools/pipeline/cache/.
"""
import json
import math
import re
import struct
from collections import defaultdict
from pathlib import Path

from common import CACHE, EXCEL as CZ, VENDOR, out_dir

HERE = out_dir("prices")


def load(p):
    return json.loads(Path(p).read_text())


def eng(o):
    if isinstance(o, dict):
        if "eng" in o and ("jpn" in o or "chs" in o or len(o) == 1):
            return o["eng"]
        return {k: eng(v) for k, v in o.items()}
    if isinstance(o, list):
        return [eng(x) for x in o]
    return o


def f32(x):
    return struct.unpack("f", struct.pack("f", x))[0]


def star_price(base, mult):
    return math.floor(base * f32(mult) + 0.5)


def norm(s):
    return re.sub(r"[\s\u2010-\u2015\-]+", " ", s.replace("&shy;", "")).strip().lower()


tm = load(VENDOR / "TextMap/TextMapEN.json")
version = load(VENDOR / "version.json")
ids = {x["id"]: x for x in load(CZ / "BIdCfg.json")}
items = {x["id"]: x for x in load(CZ / "BItemCfg.json")}
forbid = {x["id"]: x["iskey"] for x in load(CZ / "BForbiddenActionsCfg.json")}
recipes = load(CZ / "BCookRecipeCfg.json")
cook_star = load(CZ / "BCookStarCfg.json")
star_cfg = load(CZ / "BstarPriceCfg.json")
crop_trading = load(CZ / "BCropTradingCfg.json")
crop_range = {x["id"]: x for x in load(CZ / "BCropPriceRangeCfg.json")}
sale_rules = load(CZ / "BItemSaleRuleCfg.json")

mp_ds = lambda k: eng(load(CACHE / f"mp_ds_{k}.json"))
wiki_creatures = load(CACHE / "wiki_creature_prices.json")
WIKI = load(CACHE / "wiki_names.json")

CREATURE_TYPES = {7: "Freshwater Fish", 50: "Saltwater Fish", 26: "Shore-Dweller", 66: "Insect"}
ITEM_TYPES = {
    75: "Crop", 204: "Fruit/Food", 69: "Mushroom/Bamboo Shoot", 27: "Flower", 8: "Material",
    72: "Crop Seeds", 77: "Plant Seeds", 1: "Tree", 32: "Shrub", 3: "Wildgrass", 5: "Fruit",
    19: "Inspo Card", 300: "Recipe", 37: "Gift Box", 81: "Fertilizer", 203: "Cookware",
    59: "Handheld", 80: "Handheld", 18: "Drifting Star", 44: "Shooting Star", 62: "Planet Building",
    54: "Path", 74: "Crop Plant", 73: "Crop Seedling", 76: "Withered Plant", 808: "Spring Revel",
    202: "Consumable", 87: "Gift Box", 701: "Chest",
}
SKIP_TYPES = {110, 112, 101, 43, 29, None, 852, 904, 205, 801, 71, 13, 11, 10, 12, 25, 201}
GRADE_RE = re.compile(r"^(Stunted|Strange|Plump|Dreamcrown|\w+ Crown) ")
QUALITY = {None: "Common", 0: "Common", 1: "Uncommon", 2: "Rare", 3: "Stellar"}


def name_of(i):
    return tm.get(str(ids.get(i, {}).get("textid_name")))


def sellable(it):
    return not (forbid.get(it.get("forbiddenactionsid"), 0) & 16)


# ---------------- creatures ----------------
mult = {}
for r in star_cfg:
    mult[(r["idtype"], r.get("rank"))] = [r[f"level{i}"] for i in range(1, 7)]

wiki_c = {norm(x["name"]): x for x in wiki_creatures}
mp_c = {int(k): v for k, v in load(CACHE / "mp_critter_sell.json").items()}

creatures, creature_meta, creature_checks = {}, {}, {"mp_mismatch": [], "wiki_mismatch": []}
for i, it in items.items():
    t = ids.get(i, {}).get("idtype")
    if t not in CREATURE_TYPES or it.get("price") is None:
        continue
    n = name_of(i)
    if not n or not sellable(it) or "(Placeholder)" in n:
        continue
    prev = creature_meta.get(n)
    if prev and (prev["id"] in mp_c or (i not in mp_c and prev["base"] >= it["price"])):
        continue
    m = mult.get((t, it.get("rank")), mult[(t, None)])
    p = {str(s): star_price(it["price"], m[s - 1]) for s in (1, 2, 3)}
    p["MAX"] = None
    creatures[n] = p
    w = wiki_c.get(norm(n))
    creature_meta[n] = {
        "id": i, "type": CREATURE_TYPES[t],
        "quality": {"Gray": "Common", "Purple": "Rare", "Gold": "Stellar"}.get((w or {}).get("quality"), (w or {}).get("quality"))
        or {1: "Common", 2: "Rare", 3: "Stellar"}.get(it.get("rank"), "Common"),
        "base": it["price"],
    }
    trio = [p["1"], p["2"], p["3"]]
    if i in mp_c and mp_c[i] != trio:
        creature_checks["mp_mismatch"].append([n, trio, mp_c[i]])
    if w and w.get("sell") and len(w["sell"]) == 3 and all(v.isdigit() for v in w["sell"]):
        wv = [int(v) for v in w["sell"]]
        if wv != trio:
            creature_checks["wiki_mismatch"].append([n, trio, wv])

# ---------------- items ----------------
by_name = defaultdict(list)
for i, it in items.items():
    t = ids.get(i, {}).get("idtype")
    if it.get("price") is None or t in CREATURE_TYPES or t in SKIP_TYPES or t in (9, 20, 800):
        continue
    n = name_of(i)
    if not n or re.search(r"\(Test|Test |Obsolete|For Testing", n):
        continue
    by_name[n].append((i, t, it))

recipe_items = {r["itemid"] for r in recipes if not r.get("isnondynamicprice")}
dish_ids = {r["itemid"] for r in recipes}
item_prices, item_meta = {}, {}
for n, rows in sorted(by_name.items()):
    rows = [r for r in rows if r[0] not in recipe_items]
    if not rows:
        continue
    prices = sorted({r[2]["price"] for r in rows})
    i, t, it = rows[0]
    if t == 204 and i in dish_ids and name_of(i).startswith("Miracle Feast"):
        continue
    if n in ("Expired Food", "Mysterious Tea"):
        continue
    item_prices[n] = prices[0]
    meta = {"id": i, "category": ITEM_TYPES.get(t, f"idtype {t}"), "sellable": sellable(it)}
    g = GRADE_RE.match(n)
    if t in (75, 204) and (g or i in crop_range):
        meta["grade"] = (g.group(1) if g else "Regular")
        if " Crown " in f" {meta['grade']} ":
            meta["grade"] = "Radiant Crown (" + meta["grade"].split()[0] + ")"
    if len(prices) > 1:
        meta["price_variants"] = prices
    item_meta[n] = meta

# ---------------- dishes ----------------
mp_dish = {}
for r in mp_ds("cooking")["sections"]:
    if r["id"] == "dishes":
        for row in r["rows"]:
            mp_dish[row["dish"][0]["ref"]] = row
prof = [
    {"tier": f"Lv.{c['cooklv']} " + ["Beginner", "Proficient", "Mastered", "Perfect"][c["cooklv"] - 1],
     "from_proficiency": c.get("fromproficiency", 0),
     "sell_bonus": c.get("extrapricepermyriad", 0) / 10000,
     "star1_chance": c.get("star1permyriad", 0) / 10000, "star2_chance": c.get("star2permyriad", 0) / 10000}
    for c in cook_star
]
CATEGORY = {1: "Simple", 2: "Signature", 3: "Banquet", 4: "Secret"}
dishes = {}
for r in recipes:
    i = r["itemid"]
    n = name_of(i)
    it = items.get(i, {})
    if not n or ids.get(i, {}).get("idtype") != 204:
        continue
    fixed = bool(r.get("isnondynamicprice"))
    if fixed and not (n.startswith("Miracle Feast") or n in ("Expired Food", "Mysterious Tea")):
        continue
    row = mp_dish.get(f"recipe.{r['cookrecipeid']}") or mp_dish.get(f"recipe.{i}")
    d = {
        "id": i, "quality": QUALITY.get(it.get("rank")), "category": CATEGORY.get(r.get("category")) if not fixed else None,
        "pricing": "fixed" if fixed else "dynamic",
        "config_price": it.get("price"),
    }
    if row:
        d.update({"type": row.get("type"), "cookware": row.get("cookware"), "chef_level": row.get("chef"),
                  "strength": row.get("strength"), "category": row.get("category") or d["category"]})
    if fixed:
        d["price"] = it.get("price")
    elif row and row.get("priceLow") is not None:
        lo = row["priceLow"]
        hi = row.get("priceHigh", lo)
        d["est_ingredient_sum"] = [lo, hi]
        d["by_proficiency"] = {p["tier"]: [round(lo * (1 + p["sell_bonus"])), round(hi * (1 + p["sell_bonus"]))] for p in prof}
    dishes[n] = d

# ---------------- shop ----------------
# BStoreCfg rows grouped by groupid; groups map to shops via BStorePageCfg (storeid 1 = Glenn, 8 = Neighbor Wardrobe),
# BTVShopPageCfg (Loomix Mart), BBazzarShopPageCfg (Prize Kiosk), BTasselStoreCfg, BCoinStoreCfg (Spring Revel).
MONEY = {1: name_of(200002), 2: name_of(200003), 3: name_of(200006), 5: name_of(200088)}
STORE_ID = {1: "Glenn's Goods", 8: "Neighbor Wardrobe"}
PAGE_KIND = {"STORE_PAGE_FIXED": "fixed", "STORE_PAGE_DAILY_REFRESH": "daily rotation", "STORE_PAGE_CROP_SEED": "daily crop seeds",
             "TV_SHOP_PAGE_DAILY": "daily rotation", "TV_SHOP_PAGE_FIXED": "fixed", "TV_SHOP_PAGE_DIRECT_BUY": "fixed"}
group_info = {}
for p in load(CZ / "BStorePageCfg.json"):
    group_info.setdefault(p["storegroupid"], {"shop": STORE_ID.get(p["storeid"], f"store {p['storeid']}"), "shop_level": p["level"],
                                             "page": PAGE_KIND.get(p["pagetype"], p["pagetype"]), "shown_per_day": p.get("goodsnum")})
for p in load(CZ / "BTVShopPageCfg.json"):
    group_info.setdefault(p["storegroupid"], {"shop": "Loomix Mart", "section": tm.get(str(p["textid_pagename"])),
                                             "page": PAGE_KIND.get(p["pagetype"], p["pagetype"]), "shown_per_day": p.get("goodsnum")})
for p in load(CZ / "BBazzarShopPageCfg.json"):
    group_info.setdefault(p["storegroupid"], {"shop": "Galactic Bazaar Prize Kiosk", "section": tm.get(str(p["textid_pagename"])), "page": "fixed"})
for p in load(CZ / "BCoinStoreCfg.json"):
    group_info.setdefault(p["storegroupid"], {"shop": "Spring Revel shop (event)", "section": tm.get(str(p["textid_pagename"])), "page": "event"})
for p in load(CZ / "BTasselStoreCfg.json"):
    group_info.setdefault(p["storegroupid"], {"shop": "Festive Tassel shop (event)", "page": "event"})
escalating = {x["goodsid"]: {int(a): int(b) for a, b in (kv.split(":") for kv in x["paramstr"].split(","))}
              for x in load(CZ / "BStoreGoodsPriceCfg.json")}
shop = {}
SHOP_ORDER = {"Glenn's Goods": 0, "Loomix Mart": 1, "Galactic Bazaar Prize Kiosk": 2, "Neighbor Wardrobe": 3}
rows = sorted(load(CZ / "BStoreCfg.json"), key=lambda r: (SHOP_ORDER.get(group_info.get(r["groupid"], {}).get("shop"), 9),
                                                          group_info.get(r["groupid"], {}).get("shop_level", 0), r["id"]))
for r in rows:
    n = name_of(r["itemid"])
    g = group_info.get(r["groupid"])
    if not n or not g or r.get("price") is None:
        continue
    offer = {"price": r["price"], "shop": g["shop"],
             "currency": name_of(r["moneyid"]) if r.get("moneyid") else MONEY.get(r.get("moneytype"), f"moneytype {r.get('moneytype')}"),
             "page": g["page"], "stock": r.get("availcount"), "max_per_purchase": r.get("limitperpurchase"),
             "store_row": r["id"], "store_group": r["groupid"]}
    for k in ("shop_level", "section", "shown_per_day"):
        if g.get(k) is not None:
            offer[k] = g[k]
    if r.get("originalprice"):
        offer["original_price"] = r["originalprice"]
    if r.get("saleconditiontype"):
        offer["unlock"] = "memo/tracker goal " + r["saleconditionparams"].split(",")[0]
    if r["id"] in escalating:
        offer["config_price"] = r["price"]
        offer["price"] = escalating[r["id"]][0]
        offer["price_by_daily_purchase_count"] = escalating[r["id"]]
    if n not in shop:
        shop[n] = offer
    elif all((o["shop"], o["price"], o["currency"]) != (offer["shop"], offer["price"], offer["currency"])
             for o in [shop[n]] + shop[n].get("other_offers", [])):
        shop[n].setdefault("other_offers", []).append({k: offer[k] for k in ("price", "shop", "currency", "page", "store_row")})
for x in load(CZ / "BSvnrSellingGroupCfg.json"):
    n = name_of(x["itemid"])
    if n and n not in shop:
        shop[n] = {"price": x["price"], "shop": "Giftarium", "currency": name_of(x["token_id"]), "page": "rotation"}

# ---------------- Pitch & Profit (Aleo, Galactic Bazaar) ----------------
ag = {x["id"]: x for x in load(CZ / "BAppraisalGlobalCfg.json")}
TAG_EN = {"河鱼": "Freshwater Fish", "海鱼": "Saltwater Fish", "蝴蝶": "Butterfly", "甲虫": "Beetle", "蜻蜓": "Dragonfly", "蜜蜂": "Bee",
          "飞蛾": "Moth", "螳螂": "Mantis", "虾": "Shrimp", "龙虾": "Lobster", "螃蟹": "Crab", "贝壳": "Shellfish", "海星": "Starfish",
          "海胆": "Sea Urchin", "螯虾": "Crayfish", "食材_土豆": "Potato", "食材_辣椒": "Pepper", "食材_卷心菜": "Cabbage", "食材_玉米": "Corn",
          "食材_番茄": "Tomato", "食材_竹子": "Bamboo Shoot", "食材_甜瓜": "Melon", "食材_百香果": "Passion Fruit", "食材_菠萝": "Pineapple",
          "小麦": "Wheat", "水稻": "Rice", "主食": "Main Dish", "饮品": "Drink", "甜点": "Dessert", "烧烤": "Grilled Dish", "汤羹": "Soup",
          "炸物": "Fried Food", "炒菜": "Stir-Fry", "炖菜": "Stew"}
pitch = {
    "source": "BAppraisalItemCfg, BAppraisalGlobalCfg, BAppraisalPriceChangeCfg, BAppraisalPriceGradeCfg",
    "sales_per_day": ag[9]["value"],
    "requested_tags": {TAG_EN.get(x["tag"], x["tag"]): {"base_price": x["baseprice"], "wrong_tag_price": x["wrongtagprice"],
                                                        "price_ceiling": x["priceceiling"]} for x in load(CZ / "BAppraisalItemCfg.json")},
    "audience_price_change": [{"change": x["changepercentage"], "fever_change": x.get("feverchangepercentage")}
                              for x in load(CZ / "BAppraisalPriceChangeCfg.json")],
    "solo_price_cap_percent": ag[23]["value"], "all_lights_extra_percent": ag[29]["value"],
    "matching_tag_rank3_bonus": ag[27].get("value"),
}

# ---------------- greenmarket ----------------
greenmarket = {}
for c in crop_trading:
    base_id = c["price"]
    greenmarket[name_of(base_id)] = {
        "base_price": items[base_id]["price"],
        "sell_limit": c["selllimit"], "friend_sell_limit": c["friendselllimit"], "change_factor": c["changefactor"],
        "grades": {name_of(f): {"base": items[f]["price"], "min": crop_range.get(f, {}).get("pricemin"),
                                "max": crop_range.get(f, {}).get("pricemax")} for f in c["fruitidlist"] if f in items},
    }

# ---------------- aliases to app / wiki names ----------------
alias_manual = {
    "Fuchsia Violet": "Fuchsia Stock", "Primrose Violet": "Primrose Stock", "Twilight Violet": "Twilight Stock",
    "Black Velvet Violet": "Dusty Stock", "Nightstar Violet": "Nightstar Stock",
    "Sunset Moss Rose": "Amberglow Moss Rose", "Pink Sunset Moss Rose": "Alpenglow Moss Rose",
    "Blue and White Agapanthus": "Blue Ice Agapanthus", "Tomato & Shoot Borscht": "Tomato & Bamboo Shoot Borscht",
    "Dreamy Seabreeze Lobster Stew": "Seabreeze Lobster Stew",
    "Grilled Shrimp & Lobster Fruit Platter": "Dreamy Grilled Shrimp with Fruit",
}
all_names = {norm(n): n for n in list(creatures) + list(item_prices) + list(dishes)}
app_names = set()
app_names |= set(WIKI["ingredients"])
for f in ("items", "creatures", "dishes"):
    app_names |= {x.get("name") or x.get("page_name") for x in WIKI[f] if not x.get("removed")}
app_names.discard(None)
aliases, missing = {}, []
for n in sorted(app_names):
    if n in creatures or n in item_prices or n in dishes:
        continue
    target = alias_manual.get(n) or all_names.get(norm(n))
    if target:
        aliases[n] = target
    else:
        missing.append(n)

rules = {
    "creature_star_multiplier": {"1": 1.0, "2": 1.1, "3": 1.3, "rounding": "round-half-up of base*float32(mult)",
                                 "source": "BItemCfg.price x BstarPriceCfg.level1..3 (idtype 7/50/26/66)",
                                 "MAX": "unknown; BstarPriceCfg.level6=2.0, but no table uses a star level above 3 (BScaleStarCfg, BCodexCreatureStarScoreCfg)"},
    "star_from_size": {"source": "BScaleStarCfg.upperbound / BScaleWeightCfg", "size_percentile_upper_bound": {"1": 3, "2": 52, "3": 100},
                       "size_roll_weights": load(CZ / "BScaleWeightCfg.json")},
    "codex_score_by_star": load(CZ / "BCodexCreatureStarScoreCfg.json"),
    "dish_proficiency": prof,
    "dish_dynamic_price": "sum of ingredient sell prices (community-tested) x (1 + proficiency bonus); config_price is the datamined item price (10/20/50 by quality) whose role is unconfirmed",
    "dish_star2_multiplier": {"candidates": {"BstarPriceCfg idtype 204 default": 1.2, "BstarPriceCfg idtype 204 rank rows": 1.3,
                                             "mumu-petitplanet claim (unverified)": 1.1}, "confidence": "low"},
    "miracle_feast_price": 200,
    "greenmarket": {"price_range": "0.5x-2x base", "refresh": ["12:00", "20:00"], "sell_limit_per_crop": 50,
                    "non_fresh_discount": 0.5, "rotation": "3 featured crops, changes with market period"},
    "item_sale_rule_cfg": sale_rules,
    "neighbor_sell_discount": load(CZ / "BNpcSellCfg.json"),
    "currency_exchange": [{"from": name_of(x["coinid"]), "to": name_of(x["exchangecoinid"]), "rate": x["exchangerate"]}
                          for x in load(CZ / "BCoinExchangeCfg.json")],
    "sources": {
        "sell_price": "BItemCfg.price (id -> BIdCfg.textid_name -> TextMapEN)",
        "sellable": "BItemCfg.forbiddenactionsid -> BForbiddenActionsCfg.iskey bit 16 (inferred)",
        "dish_pricing": "BCookRecipeCfg.isnondynamicprice; BCookStarCfg.extrapricepermyriad/star1permyriad/star2permyriad",
        "greenmarket": "BCropTradingCfg.selllimit/friendselllimit/changefactor; BCropPriceRangeCfg.pricemin/pricemax; BCropTradingNumCfg",
        "shop": "BStoreCfg.price/moneytype/moneyid/availcount/limitperpurchase/originalprice; BStorePageCfg; BStoreGoodsPriceCfg",
    },
}

out = {
    "_meta": {
        "generated_from": [f"vendor/CozyGameData {version['dataBranch']} build {version['build']} d{version['dataRevision']} r{version['resRevision']}",
                           "Miracle Parade (dish range estimates, cross-check)", "petitplanet.wiki Bucket API (names)"],
        "currency": "Dough", "shop_default": "Glenn's Goods",
    },
    "creatures": creatures, "creature_meta": creature_meta,
    "items": item_prices, "item_meta": item_meta,
    "dishes": dishes, "shop": shop, "greenmarket": greenmarket, "pitch_and_profit": pitch,
    "aliases": aliases, "rules": rules,
}
(HERE / "prices.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
cov = {"app_names": len(app_names), "aliased": len(aliases), "missing": missing, "creature_checks": creature_checks,
       "counts": {k: len(out[k]) for k in ("creatures", "items", "dishes", "shop", "greenmarket")}}
(HERE / "coverage.json").write_text(json.dumps(cov, ensure_ascii=False, indent=1))
print(json.dumps({k: v for k, v in cov.items() if k != "creature_checks"}, ensure_ascii=False)[:3000])
print("mp_mismatch", len(creature_checks["mp_mismatch"]), "wiki_mismatch", len(creature_checks["wiki_mismatch"]))
