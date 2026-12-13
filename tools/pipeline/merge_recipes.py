"""build/recipes/{recipes,conflicts,unmatched}.json from the datamine (authoritative) cross-checked against web sources.

Web sources = last parsed snapshots in tools/pipeline/cache/recipes/ (miracleparade.json is refreshed by fetch_web.py
--with-web; the rest are frozen). They only add aliases, conflict reports and the "Not on Miracle Parade" note.
"""
import json
import re
from collections import defaultdict

from common import CACHE, VENDOR, out_dir

HERE = out_dir("recipes")
RAW = HERE
J = lambda n: json.loads(((RAW if n == "datamine_recipes.json" else CACHE / "recipes") / n).read_text())

CROPS = {"Wheat", "Rice", "Corn", "Tomato", "Potato", "Carrot", "Cucumber", "Eggplant", "Cabbage", "Pepper", "Garlic",
         "Melon", "Pineapple", "Strawberry", "Blueberry", "Dragon Fruit", "Passion Fruit"}
CROP_CN = {"Wheat": "小麦", "Rice": "稻米", "Corn": "玉米", "Tomato": "番茄", "Potato": "土豆", "Carrot": "胡萝卜",
           "Cucumber": "黄瓜", "Eggplant": "茄子", "Cabbage": "卷心菜", "Pepper": "辣椒", "Garlic": "大蒜", "Melon": "甜瓜",
           "Pineapple": "菠萝", "Strawberry": "草莓", "Blueberry": "蓝莓", "Dragon Fruit": "火龙果", "Passion Fruit": "百香果"}
EXCLUDE = {2140101: "internal duplicate of Grain Porridge (category Secret, showtype 3, no chef level, "
                    "enablebuffonnoncookcreate) — not a separate recipe-book entry"}
ALIASES = {
    "Crystal-Glazed Fish with Rice": "Crystal Fish Rice", "Dreamy Sugarberry Juice": "Dreamy Melonberry Juice",
    "Dreamy Seabreeze Lobster Stew": "Seabreeze Lobster Stew", "Tomato & Shoot Borscht": "Tomato & Bamboo Shoot Borscht",
    "Grilled Shrimp & Lobster Fruit Platter": "Dreamy Grilled Shrimp with Fruit",
    "Bamboo Infused Fish Soup": "Simmered Fish and Bamboo Soup", "Berry Rice Delight": "Tranquil Fruity Rice Brew",
    "Braised Hodgepodge": "Hearty Mixed Stew", "Floral Melon Tea": "Chromabloom Melon Tea",
    "Pineapple Grilled Fish Skewers": "Pineapple Fish Skewers", "Rustic Veggie Pizza": "Garden Fresh Pizza",
    "Sea Breeze Pizza": "Ocean Breeze Pizza", "Spicy Smash-atouille Rice": "Spicy Smashatouille Rice",
    "Country-Side Congee": "Country-Style Congee", "Flower Fruit Claypot Milk": "Floral Fruit Claypot Milk",
    "Hexian Rice & Wheat Juice": "Hexian Rice & Wheat Milk",
    "Mushroom, Fruit, & Veggie Skewer": "Mushroom, Fruit & Veggie Skewers",
}
URL = {
    "datamine": "https://github.com/devilr33f/CozyGameData (live_1.0, ExcelBinOutput/BCookRecipeCfg.json)",
    "miracleparade": "https://miracleparade.com/recipes/{slug}",
    "fextralife": "https://petitplanet.wiki.fextralife.com/Cooking_Recipes#recipe-{id}",
    "petitplanetrecipes": "https://petitplanetrecipes.wiki/recipes/{slug}/",
    "ppwiki": "https://petitplanet.wiki/{page}",
    "critpick": "https://critpick.me/petit-planet-recipes#{slug}",
    "petitplanetwiki_net": "https://petitplanetwiki.net/recipes/{slug}/",
    "petitplanetwiki_co": "https://petitplanetwiki.co/recipes#{slug}",
    "gamenavi": "https://gamenavi.net/petit-planet/guides/cooking-recipes/",
    "gamesgg": "https://games.gg/petit-planet/guides/petit-planet-all-food-recipes/",
    "gamesgg_secret": "https://games.gg/petit-planet/guides/petit-planet-secret-recipes-how-to-learn-them/",
    "petitplanetgame_org": "https://petitplanetgame.org/recipes/",
}


def key(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").replace("\u00a0", " ").lower().replace("&", "and"))


# ---------- slot normalisation (every source -> "tag@q|tag@q" per slot) ----------
SYN = {
    "vegetables": "vegetable", "veggie": "vegetable", "veggies": "vegetable", "grains": "grain", "fruits": "fruit",
    "flowers": "flower", "mushrooms": "mushroom", "eggs": "egg", "marine fish": "saltwater fish",
    "dragonfruit": "dragon fruit", "sea urchin": "sea urchin (type)", "sea urchin (type)": "sea urchin (type)",
    "meat dish": "meat (type)", "meat-type ingredient": "meat (type)", "animal ingredient": "meat (type)",
    "animal ingredients": "meat (type)", "plant ingredient": "produce", "plant ingredients": "produce",
    "produce-type ingredient": "produce", "vegetarian": "produce", "shrimp & lobster": "shrimp", "seafoods": "seafood",
    "pitaya": "dragon fruit", "bamboo shoots": "bamboo shoot", "passionfruit": "passion fruit", "potatoes": "potato", "tomatoes": "tomato",
}
PAIRS = [("vegetable / meat dish", "produce|meat (type)"), ("vegetable meat dish", "produce|meat (type)"),
         ("vegetarian or meat", "produce|meat (type)"), ("purple vegetarian or purple meat", "produce|meat (type)"),
         ("golden vegetarian or golden meat", "produce|meat (type)"), ("produce or meat", "produce|meat (type)"),
         ("plant ingredients or animal ingredients", "produce|meat (type)"),
         ("plant ingredient or rare animal ingredient", "produce|meat (type)"),
         ("plant ingredient or animal ingredient", "produce|meat (type)"),
         ("produce-type or meat-type ingredient", "produce|meat (type)"),
         ("plant or animal ingredient", "produce|meat (type)"), ("strange, or ingredient", "produce|meat (type)"),
         ("or ingredient", "produce|meat (type)"), ("ingredient", "produce|meat (type)"),
         ("vegetable meat dish", "produce|meat (type)")]
QWORDS = [(r"\[rare\]|\(rare\)|\(purple quality (?:or|and) above\)|purple-grade|purple-quality|\bpurple\b|\brare\b|"
           r"strange or plump|plump or strange|\bplump\b|\bstrange\b", "2"),
          (r"\[stellar\]|\(stellar\)|gold-grade|\bgolden\b|\bgold\b|\bstellar\b|dreamcrown|\bprime\b", "3")]


VOCAB = {"fruit", "vegetable", "grain", "flower", "mushroom", "egg", "melon", "crab", "lobster", "shrimp",
         "carrot", "cucumber", "eggplant", "pepper", "strawberry", "blueberry", "pineapple", "fish", "cabbage"}


def norm_slot(text):
    """One slot text -> (count, canonical key)."""
    t = " " + text.replace("\u00a0", " ").replace("×", "x").lower().strip() + " "
    n = 1
    m = re.match(r"^\s*(\d+)\s*x?\s+", t) or re.search(r"\s+x\s*(\d+)\s*$", t)
    if m:
        n = int(m.group(1))
        t = t[:m.start()] + " " + t[m.end():] if m.start() > 0 else t[m.end():]
    q = "0"
    for pat, qq in QWORDS:
        if re.search(pat, t):
            q = qq
            t = re.sub(pat, " ", t)
    t = re.sub(r"\b(any|a|an|types? of)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.")
    for a, b in PAIRS:
        if t.startswith(a):
            return n, "|".join(sorted(f"{x}@{q}" for x in b.split("|")))
    alts = [x.strip() for x in re.split(r"\s+or\s+|\s*/\s*", t) if x.strip()]
    alts = {SYN.get(x, x) for x in alts}
    alts = {x[:-1] if x.endswith("s") and x[:-1] in VOCAB else x for x in alts}
    return n, "|".join(sorted(f"{x}@{q}" for x in alts))


def tidy(k):
    alts = set(k.split("|"))
    for q in "023":
        if f"crab@{q}" in alts:
            alts.discard(f"hermit crab (type)@{q}")
            alts.discard(f"hermit crab@{q}")
    return "|".join(sorted(alts))


def norm_list(texts):
    out = []
    for s in texts:
        n, k = norm_slot(s)
        out += [tidy(k)] * n
    return sorted(out)


def dm_slots(r):
    out = []
    for s in r["slots"]:
        alts = []
        for a in s["alts"]:
            q = {"Rare": "2", "Stellar": "3"}.get(a["quality"], "0")
            nm = a.get("item") or a["tag"]
            alts.append(f"{nm.lower()}@{q}")
        out.append("|".join(sorted(alts)))
    return sorted(out)


# ---------- load sources ----------
def load_sources():
    S = {}
    S["miracleparade"] = J("miracleparade.json")
    S["fextralife"] = J("fextralife.json")
    S["petitplanetrecipes"] = J("petitplanetrecipes.json")
    S["petitplanetrecipes_pages"] = J("petitplanetrecipes_pages.json")
    S["critpick"] = J("critpick.json")
    S["petitplanetwiki_net"] = J("petitplanetwiki_net.json")
    S["petitplanetwiki_co"] = J("petitplanetwiki_co.json")
    S["ppwiki_recipes"] = J("ppwiki_recipes.json")["bucket"]
    S["ppwiki_dishes"] = J("ppwiki_dishes.json")["bucket"]
    S["gamenavi"] = [x for x in J("gamenavi.json") if x["table"] in (3, 4, 5, 6, 7, 8)]
    S["gamesgg"] = [x for x in J("gamesgg.json") if x["table"] <= 4]
    S["gamesgg_secret"] = [x for x in J("gamesgg_secret.json") if x["table"] == 0]
    S["petitplanetgame_org"] = [x for x in J("petitplanetgame_org.json") if x["table"] in (0, 3)]
    return S


def main():
    dm = [r for r in J("datamine_recipes.json") if r["recipe_id"] not in EXCLUDE]
    bid = json.loads((VENDOR / "ExcelBinOutput" / "BIdCfg.json").read_text())
    en = json.loads((VENDOR / "TextMap" / "TextMapEN.json").read_text())
    crop_items = defaultdict(list)
    for b in bid:
        tags = set((b.get("tag_ingredients") or "").split(","))
        for crop, cn in CROP_CN.items():
            if "食材_" + cn in tags:
                for q, qt in (("Rare", "食材_紫色"), ("Stellar", "食材_金色")):
                    if qt in tags:
                        crop_items[(crop, q)].append(en.get(str(b["textid_name"])))
    S = load_sources()

    by_id = {r["item_id"] % 100000: r for r in dm}
    by_name = {}
    for r in dm:
        by_name[key(r["name"])] = r
    for old, new in ALIASES.items():
        if key(new) in by_name:
            by_name.setdefault(key(old), by_name[key(new)])
    for x in S["petitplanetwiki_net"]:
        if "Older guides:" in x["name"]:
            cur, old = x["name"].split(" Older guides: ")
            if key(cur) in by_name and "group" not in old:
                by_name.setdefault(key(old), by_name[key(cur)])

    hits = defaultdict(lambda: defaultdict(list))  # item_id -> source -> rows
    seen_names = defaultdict(set)
    unmatched = defaultdict(list)

    def attach(src, row, name=None, rid=None):
        r = by_id.get(rid % 100000) if rid else None
        if r is None and name is not None:
            nm = name.split(" Older guides:")[0]
            nm = re.sub(r"\s+(Simple|Signature|Banquet|Secret|Power Spread I \(launch\))$", "", nm)
            nm = nm.split(" Also listed as ")[0]
            r = by_name.get(key(nm))
            if r is None:
                unmatched[src].append(name)
                return
            if nm != r["name"]:
                seen_names[r["item_id"]].add(nm)
        if r is None:
            return
        hits[r["item_id"]][src].append(row)
        if name:
            for part in name.split(" Older guides: "):
                if key(part) != key(r["name"]) and "group" not in part and key(part) in by_name:
                    seen_names[r["item_id"]].add(part)

    for x in S["miracleparade"]:
        attach("miracleparade", x, x["name"], x["id"])
    for x in S["fextralife"]:
        attach("fextralife", x, x["name"], x["id"])
    for x in S["petitplanetrecipes"]:
        if x["id"] not in EXCLUDE and x["id"] % 100000 != 40101:
            attach("petitplanetrecipes", x, x["name"], x["id"])
    for x in S["petitplanetrecipes_pages"]:
        if x["id"] % 100000 != 40101:
            attach("petitplanetrecipes_pages", x, x["name"], x["id"])
    for s in ("critpick", "petitplanetwiki_net", "petitplanetwiki_co"):
        for x in S[s]:
            attach(s, x, x["name"])
    for s in ("ppwiki_recipes", "ppwiki_dishes"):
        for x in S[s]:
            if "Sandbox" not in x["page_name"]:
                attach(s, x, x["page_name"])
    for s in ("gamenavi", "gamesgg", "gamesgg_secret", "petitplanetgame_org"):
        for x in S[s]:
            c = x["cells"]
            nm = c.get("Dish") or c.get("Recipe") or c.get("Secret recipe")
            attach(s, x, nm)

    conflicts = []

    def conflict(r, field, src, val, ref):
        conflicts.append({"dish": r["name"], "id": r["item_id"], "field": field, "source": src,
                          "source_value": val, "datamine_value": ref})

    out = []
    for r in dm:
        H = hits[r["item_id"]]
        iid = r["item_id"]
        is_miracle = r["is_miracle"]
        is_myst = "Mysterious" in r["dish_type"] or iid == 2040002
        freestyle = r["showtype"] == 3
        category = ("Miracle Feast" if is_miracle else "Mysterious" if is_myst else "Freestyle" if freestyle
                    else r["category"])
        ref_slots = dm_slots(r)
        notes = []

        # ---- slots compare ----
        cmp = {}
        for x in H["miracleparade"]:
            if x["ingredients"]:
                cmp["miracleparade"] = norm_list(x["ingredients"].split(" + "))
        for x in H["fextralife"]:
            q = {"purple": "Rare", "gold": "Stellar"}
            cmp["fextralife"] = norm_list([f"{s['label']} [{q[s['quality']]}]" if s["quality"] else s["label"]
                                           for s in x["slots"]])
        for x in H["petitplanetrecipes"]:
            if x["ingredients"]:
                # site labels are swapped: its "Marine Fish" group holds the freshwater fish and vice versa
                swap = {"Marine Fish": "Freshwater Fish", "Freshwater Fish": "Marine Fish"}
                cmp["petitplanetrecipes"] = norm_list([re.sub(r"Marine Fish|Freshwater Fish", lambda m: swap[m.group(0)], s)
                                                       for s in x["ingredients"]])
        for x in H["critpick"]:
            cmp["critpick"] = norm_list([t + (" [stellar]" if c == "pp-g-gold" else " [rare]" if c else "")
                                         for c, t in x["pills"] if "×" in t])
        for x in H["petitplanetwiki_net"]:
            if x["ingredients"] and x["ingredients"] not in ("—", "Pending in-game"):
                cmp["petitplanetwiki_net"] = norm_list(x["ingredients"].split(" + "))
        for x in H["petitplanetwiki_co"]:
            ing = re.sub(r"\((?:of )?purple[^)]*\)", "[rare]", x["ingredients"], flags=re.I)
            ing = re.sub(r"\(gold[^)]*\)", "[stellar]", ing, flags=re.I)
            parts = [p for p in re.split(r",\s*|\s+and\s+", ing) if p.strip()]
            if len(parts) <= 4 and "." not in ing and ";" not in ing:
                cmp["petitplanetwiki_co"] = norm_list(parts)
        for x in H["ppwiki_recipes"]:
            sl = []
            for i in range(1, 5):
                opts = x.get(f"item_{i}")
                if not opts:
                    continue
                q = {"Rare": "2", "Stellar": "3"}.get(x.get(f"item_{i}_quality") or "", "0")
                if q == "0" and all(o.startswith(("Plump ", "Strange ")) for o in opts):
                    q = "2"
                elif q == "0" and all(o.startswith("Dreamcrown ") for o in opts):
                    q = "3"
                alts = sorted({SYN.get(o.lower(), o.lower()) for o in
                               (re.sub(r"^(Plump|Strange|Dreamcrown) ", "", o) for o in opts)})
                sl.append("|".join(f"{a}@{q}" for a in alts))
            cmp["petitplanet.wiki"] = sorted(tidy(s) for s in sl)
        for s in ("gamenavi", "gamesgg", "gamesgg_secret"):
            for x in H[s]:
                ing = x["cells"].get("Ingredients")
                if ing:
                    cmp[s] = norm_list(ing.split(" + "))
        for s, v in cmp.items():
            if v != ref_slots:
                conflict(r, "slots", s, " + ".join(v), " + ".join(ref_slots))

        # ---- scalar compares ----
        def chk(field, src, val, ref, conv=lambda v: v):
            if val in (None, "", "—", "–", "Pending in-game", "No records yet"):
                return
            if field == "quality":
                val = {"Gold": "Stellar", "Purple": "Rare", "Green": "Uncommon", "Blue": "Uncommon"}.get(val, val)
            try:
                v = conv(val)
            except (ValueError, TypeError):
                v = val
            if ref is not None and v != ref:
                conflict(r, field, src, v, ref)

        num = lambda v: int(str(v).strip("+").split()[0])
        for x in H["miracleparade"]:
            chk("strength", "miracleparade", x["strength"], r["strength"], num)
            chk("quality", "miracleparade", x["quality"], r["quality"])
            chk("cook_level", "miracleparade", x["chef"], r["chef_level"])
            mpk = x["cookware"] or (x["cooked_in"] or "").split(" ·")[0] or None
            chk("kitchenware", "miracleparade", mpk, r["kitchenware"])
            if x["name"] != r["name"]:
                conflict(r, "name", "miracleparade", x["name"], r["name"])
        for x in H["fextralife"]:
            chk("strength", "fextralife", x["energy"], r["strength"])
            chk("quality", "fextralife", x["rarity"].capitalize(), r["quality"])
            chk("sell_price", "fextralife", x["price"], r["price"])
            chk("kitchenware", "fextralife", x["kitchenware"], r["kitchenware"])
            m = re.search(r"Chef Level (\d+)", x["how_to_get"])
            chk("cook_level", "fextralife", int(m.group(1)) if m else None, r["chef_level"])
            if x["name"] != r["name"]:
                conflict(r, "name", "fextralife", x["name"], r["name"])
        for x in H["petitplanetrecipes"]:
            chk("strength", "petitplanetrecipes", x["strength"], r["strength"])
            chk("sell_price", "petitplanetrecipes", x["price"], r["price"])
            chk("kitchenware", "petitplanetrecipes", x["kitchenware"], r["kitchenware"])
        for x in H["petitplanetrecipes_pages"]:
            chk("cook_level", "petitplanetrecipes", x["spec"].get("Chef level"), r["chef_level"], int)
        for x in H["critpick"]:
            chk("kitchenware", "critpick", x["kitchenware"], r["kitchenware"])
        for x in H["petitplanetwiki_net"]:
            chk("strength", "petitplanetwiki_net", x["strength"], r["strength"], num)
            chk("quality", "petitplanetwiki_net", x["quality"], r["quality"])
            chk("kitchenware", "petitplanetwiki_net", x["kitchenware"], r["kitchenware"])
            chk("cook_level", "petitplanetwiki_net", x["cook_level"], r["chef_level"], int)
            eff = x["effect"] if x["effect"] != "—" else None
        for x in H["petitplanetwiki_co"]:
            chk("strength", "petitplanetwiki_co", x["stamina"], r["strength"], num)
            chk("kitchenware", "petitplanetwiki_co", x["kitchenware"], r["kitchenware"])
        for x in H["ppwiki_dishes"]:
            chk("strength", "petitplanet.wiki", x.get("strength"), r["strength"])
            chk("quality", "petitplanet.wiki", x.get("quality"), r["quality"])
            chk("cook_level", "petitplanet.wiki", x.get("cooklv"), r["chef_level"])
            chk("kitchenware", "petitplanet.wiki", x.get("kitchenware"), r["kitchenware"])
            wcat = (x.get("category") or "").replace(" Dishes", "")
            if wcat and wcat != r["category"]:
                conflict(r, "category", "petitplanet.wiki", wcat, r["category"])
            if x["page_name"] != r["name"]:
                conflict(r, "name", "petitplanet.wiki", x["page_name"], r["name"])
        for x in H["gamenavi"]:
            c = x["cells"]
            chk("strength", "gamenavi", c.get("Strength"), r["strength"], num)
            chk("kitchenware", "gamenavi", c.get("Kitchenware"), r["kitchenware"])
            chk("cook_level", "gamenavi", c.get("Recipe level"), r["chef_level"], int)
        for x in H["gamesgg_secret"]:
            chk("strength", "gamesgg", x["cells"].get("Strength"), r["strength"], num)
            chk("kitchenware", "gamesgg", x["cells"].get("Appliance"), r["kitchenware"])
        for x in H["gamesgg"]:
            chk("kitchenware", "gamesgg", x["cells"].get("Appliance"), r["kitchenware"])
        for x in H["petitplanetgame_org"]:
            c = x["cells"]
            chk("strength", "petitplanetgame_org", c.get("Strength"), r["strength"], num)
            chk("sell_price", "petitplanetgame_org", c.get("Sell"), r["price"], num)
            m = re.search(r"Lv\s*(\d+)", c.get("Unlock") or "")
            chk("cook_level", "petitplanetgame_org", int(m.group(1)) if m else None, r["chef_level"])

        # ---- effect ----
        eff = [e for e in r["effects"] if e["chance"] > 0]
        gift = r["gift_effects"]
        effect = eff[0]["effect"] if eff else (gift[0]["effect"] if gift else None)
        effect_chance = eff[0]["chance"] if eff else (gift[0]["chance"] if gift else None)
        if gift:
            notes.append(f"Effect '{gift[0]['effect']}' triggers when the dish is gifted ({gift[0]['chance']}% chance).")
        web_eff = {}
        for x in H["petitplanetwiki_net"]:
            web_eff["petitplanetwiki_net"] = None if x["effect"] in ("—", "") else x["effect"]
        for x in H["ppwiki_dishes"]:
            web_eff["petitplanet.wiki"] = (x.get("effect") or [None])[0] if isinstance(x.get("effect"), list) else x.get("effect")
        for x in H["gamenavi"]:
            e = x["cells"].get("Effect")
            web_eff["gamenavi"] = None if e in (None, "None") else e.replace("’", "'")
        for x in H["petitplanetrecipes"]:
            web_eff["petitplanetrecipes"] = None if x["effect"] == "none" else x["foot"].split(" · ")[0]
        for s, v in web_eff.items():
            v = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]+)\]\]", r"\1", v) if v else v
            v = re.sub(r"\s*\(.*\)$", "", v) if v else v
            if (v or None) != effect:
                conflict(r, "effect", s, v, effect)

        # ---- how to get ----
        teacher = r["secret_npc"] or r["bff_reward_of"] or r["birthday_letter_from"]
        pools = {p for p, _ in r["reward_pools"]}
        conf = "high"
        if r["recipetype"] == "INNATE":
            how = "Known from the start"
        elif is_miracle:
            how = (f"Miracle Feast: chance to get instead of any {r['dish_type'][0]} dish "
                   "(from Chef Level 4; chance grows with chef level and dish cook count)")
        elif is_myst:
            how = ("Spoiled dish: any dish turns into this after its keep time runs out" if iid == 2040002 else
                   "Failed cooking result (wrong/invalid ingredient combination)")
        elif freestyle:
            how = "Freestyle Cooking discover (Freestyle unlocks at Chef Level 3)"
        elif r["category_id"] in (1, 2, 3):
            how = f"Chef Level {r['chef_level']} discover"
            if pools & {64}:
                notes.append("Recipe card also drops from the paper-plane reward pool (纸飞机奖池).")
        elif r["bff_reward_of"]:
            how = f"Taught by {teacher} (Bond Level 8 / BFF reward; {', '.join(r['recipe_item_sources'])})"
        elif iid in (2010097, 2010098, 2010099):
            wins = {2010097: 1, 2010098: 14, 2010099: 30}[iid]
            how = f"Taught by Manna: reward for {wins} win(s) in Manna's QTE special interaction (Neighbor Special Activities)"
        elif r["birthday_letter_from"]:
            how = f"Birthday letter from {teacher} (sent on the player's birthday)"
        elif iid == 2010110:
            how = "Taught by Nerina (Neighbor Event Reward)"
            conf = "medium"
        elif iid == 2010060:
            how = "Neighbor Event Reward (petitplanet.wiki: Frostia)"
            teacher = "Frostia"
            conf = "medium"
        elif iid == 2010341:
            how = "PuffPost letter 'To Every Special Day' from Loomix Co. (Neighbor Event Reward)"
            conf = "medium"
        elif iid == 2010069:
            how = "Memo Task Reward: quest 'The Most Important Customer'"
            conf = "medium"
        elif iid in (2010070, 2010073):
            how = "Event Spring Revel: quest 'Planet Reunion Dinner'"
            conf = "medium"
        elif iid == 2010071:
            how = "Event Spring Revel: quest 'Lantern Blessings'"
            conf = "medium"
        elif iid == 2010072:
            how = "Event Spring Revel: quest 'Spring Revel Day 4: Fire Up the Stove'"
            conf = "medium"
        elif iid == 2010340:
            how = "Event Stellar Surprise Day: quest 'Happy Starry Surprise Day'"
            conf = "medium"
        else:
            how = "Unknown"
            conf = "low"
        if conf == "medium" and r["reward_pools"] and iid != 2010341:
            notes.append(f"Datamine: granted by reward pool {sorted(pools)} (quest/event link not in the exported tables; "
                         "quest name from gamenavi/fextralife, quest titles exist in TextMapEN).")
        if category == "Secret" and not H["miracleparade"]:
            notes.append("Not on Miracle Parade (serves released content only) nor petitplanet.wiki: "
                         "event/birthday recipe present in client data, may not have been obtainable yet at launch.")
        if r["kitchenware"] is None and not is_miracle:
            notes.append("Kitchenware not fixed in data (cookwaretype 1).")
            conf = "medium"
        if r["recipe_item_sources"] and not r["bff_reward_of"] and r["category_id"] == 4 and "Neighbor" in how:
            pass

        # ---- slots output ----
        slots = []
        for s in r["slots"]:
            a0 = s["alts"]
            q = a0[0]["quality"]
            if any(a["quality"] != q for a in a0):
                notes.append(f"Mixed-quality alternatives in slot {s['raw']}")
            if "item" in a0[0]:
                slots.append({"options": [a0[0]["item"]], "min_quality": None})
            elif len(a0) == 1 and a0[0]["tag"] in CROPS and q:
                slots.append({"options": sorted(crop_items[(a0[0]["tag"], q)], key=lambda n: (len(n), n)),
                              "min_quality": q, "tag": a0[0]["tag"]})
            else:
                slots.append({"options": [a["tag"] for a in a0], "min_quality": q})

        # ---- aliases / sources ----
        names = set(seen_names[iid])
        for s in ("fextralife", "miracleparade", "ppwiki_dishes", "ppwiki_recipes"):
            for x in H[s]:
                names.add(x.get("name") or x.get("page_name"))
        if r["recipe_text_name"] != r["name"]:
            names.add(r["recipe_text_name"])
        aliases = sorted({n.replace("\u00a0", " ") for n in names if n and key(n) != key(r["name"])} |
                         ({r["name"]} if "\u00a0" in (r["name"] or "") else set()))
        name = r["name"].replace("\u00a0", " ")
        srcs = [URL["datamine"]]
        for s, rows in H.items():
            if not rows:
                continue
            x = rows[0]
            if s == "miracleparade":
                srcs.append(URL[s].format(slug=x["slug"]))
            elif s == "fextralife":
                srcs.append(URL[s].format(id=x["id"]))
            elif s == "petitplanetrecipes":
                srcs.append(URL[s].format(slug=x["slug"]))
            elif s in ("ppwiki_dishes",):
                srcs.append(URL["ppwiki"].format(page=x["page_name"].replace(" ", "_")))
            elif s in ("critpick", "petitplanetwiki_net", "petitplanetwiki_co"):
                srcs.append(URL[s].format(slug=x["slug"]))
            elif s in URL:
                srcs.append(URL[s])
        if r["price"] and r["dynamic_price"]:
            notes.append("sell_price is the base price; actual sell price is dynamic (≈ sum of ingredient prices).")
        if any(sl.get("min_quality") for sl in slots):
            notes.append("Quality slots: datamine tag match is exact (Dreamcrown/Stellar items lack the Rare tag 食材_紫色).")
        if iid in EXCLUDE:
            notes.append(EXCLUDE[iid])

        out.append({
            "name": name, "ru": r["ru"], "aliases": aliases, "category": category,
            "kitchenware": r["kitchenware"], "cook_level": r["chef_level"], "quality": r["quality"],
            "strength": r["strength"], "effect": effect, "effect_chance": effect_chance,
            "sell_price": r["price"], "slots": slots, "how_to_get": how, "teacher_neighbor": teacher,
            "sources": list(dict.fromkeys(srcs)), "confidence": conf, "notes": " ".join(dict.fromkeys(notes)),
            "game_id": iid, "recipe_id": r["recipe_id"], "dish_type": r["dish_type"], "taste": r["taste"],
            "description": (r["description"] or "").strip() or None,
        })

    order = {"Simple": 0, "Freestyle": 1, "Signature": 2, "Banquet": 3, "Secret": 4, "Miracle Feast": 5, "Mysterious": 6}
    out.sort(key=lambda x: (order[x["category"]], x["recipe_id"]))
    (HERE / "recipes.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
    (HERE / "conflicts.json").write_text(json.dumps(conflicts, ensure_ascii=False, indent=1))
    (HERE / "unmatched.json").write_text(json.dumps(unmatched, ensure_ascii=False, indent=1))
    cov = defaultdict(int)
    for iid, H in hits.items():
        for s, rows in H.items():
            if rows:
                cov[{"ppwiki_dishes": "petitplanet.wiki"}.get(s, s)] += 1
    (HERE / "coverage.json").write_text(json.dumps(cov, indent=1))
    print(len(out), "recipes;", len(conflicts), "conflicts;", {k: len(v) for k, v in unmatched.items()})


if __name__ == "__main__":
    main()
