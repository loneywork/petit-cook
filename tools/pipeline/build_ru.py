"""build/ru/ru.json (→ data/ru_game.json): RU-имена из TextMap клиента для имён вики, бета-имён и терминов.

Список имён — замороженный снимок petitplanet.wiki (cache/wiki_names.json), описания — cache/wiki_desc.json;
с сайтов ничего не качается.
"""
import collections
import html
import json
import re
from pathlib import Path

from common import CACHE, VENDOR, out_dir

OUT = out_dir("ru")
GD = VENDOR
WIKI = json.loads((CACHE / "wiki_names.json").read_text())
REPO = "https://github.com/devilr33f/CozyGameData"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def norm(s):
    s = html.unescape(s).replace("\u00ad", "").replace("\u2019", "'").replace("\u2018", "'").replace("\u2011", "-")
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u00a0", " ")
    return re.sub(r"\s+", " ", s).strip()


def key(s):
    return norm(s).rstrip(".").casefold()


EN = load(GD / "TextMap/TextMapEN.json")
RU = load(GD / "TextMap/TextMapRU.json")
VERSION = load(GD / "version.json")
CHS = load(GD / "TextMap/TextMapCHS.json")

# Таблицы и колонки с «именами»: hash -> (таблица, id)
NAME_COLS = {
    "BIdCfg": ("id", "textid_name"),
    "BNpcCfg": ("id", "textid_name"),
    "BCookRecipeCfg": ("cookrecipeid", "textid_cookrecipename"),
}
named = {}
for table, (idc, col) in NAME_COLS.items():
    for r in load(GD / f"ExcelBinOutput/{table}.json"):
        h = str(r.get(col, 0))
        if h != "0" and h in EN:
            named.setdefault(h, f"{table}:{r.get(idc)}")

by_text = collections.defaultdict(list)
for h, v in EN.items():
    by_text[key(v)].append(h)


def clean_ru(s):
    return re.sub(r"\s+", " ", s.replace("\\n", " ")).strip().rstrip(".") if s else s


ITEM_BY_DESC = collections.defaultdict(set)
for r in load(GD / "ExcelBinOutput/BItemCfg.json"):
    if r.get("textid_itemdescribe"):
        ITEM_BY_DESC[str(r["textid_itemdescribe"])].add(r["id"])
ID_NAME = {}
for r in load(GD / "ExcelBinOutput/BIdCfg.json"):
    ID_NAME.setdefault(r["id"], str(r["textid_name"]))


def by_description(desc):
    """Описание из вики -> имя предмета в релизе через BItemCfg.textid_itemdescribe."""
    d = key(re.sub(r"<br\s*/?>", " ", desc))
    ids = {i for h in by_text.get(d, []) for i in ITEM_BY_DESC.get(h, ())}
    names = {ID_NAME[i] for i in ids if ID_NAME.get(i) in RU}
    if len({clean_ru(RU[h]) for h in names}) == 1:
        h = names.pop()
        return clean_ru(RU[h]), f"textmap:{h} (BIdCfg by description; release EN: {norm(EN[h])})", []
    return None


def lookup(name):
    """-> (ru, source_id, alternatives) или None."""
    if name in ALIASES:
        r = lookup(ALIASES[name][0])
        return r and (r[0], f"{r[1]}; alias of release EN '{ALIASES[name][0]}': {ALIASES[name][1]}", r[2])
    variants = [name]
    m = re.match(r"^(.*?) \((.+)\)$", name)
    if m:
        variants.append(m.group(1))
    for v in variants:
        hs = [h for h in by_text.get(key(v), []) if RU.get(h)]
        if not hs:
            continue
        exact = [h for h in hs if norm(EN[h]) == norm(v)] or hs
        pri = [h for h in exact if h in named] or exact
        cnt = collections.Counter(clean_ru(RU[h]) for h in pri)
        best = cnt.most_common(1)[0][0]
        h = next(h for h in pri if clean_ru(RU[h]) == best)
        alts = sorted({clean_ru(RU[x]) for x in hs} - {best})
        src = f"textmap:{h}" + (f" ({named[h]})" if h in named else "")
        return best, src, alts
    return None


def clean_dish_key(n):
    """Ключи recipe_sources иногда содержат хвост из описания fextralife: 'X Secret recipe X ...' / 'X X ...'."""
    n = norm(n).split(" Secret recipe ")[0]
    w = n.split()
    for k in range(1, len(w) // 2 + 1):
        if w[:k] == w[k:2 * k]:
            return " ".join(w[:k])
    return n


def targets():
    out = collections.OrderedDict()

    def add(cat, n):
        n = norm(n)
        if n and not n.startswith("Petit Planet Wiki:"):
            out.setdefault(n, cat)

    for f, cat in [("items", "item"), ("creatures", "creature")]:
        for r in WIKI[f]:
            if r.get("page_name", "").startswith("Petit Planet Wiki:"):
                continue
            add(cat, r.get("name") or r["page_name"])
    for r in WIKI["dishes"]:
        add("dish", r["page_name"])
    for n in WIKI["recipe_sources"]:
        add("dish", clean_dish_key(n))
    for r in WIKI["neighbors"]:
        add("neighbor", r["page_name"])
    for n in WIKI["ingredients"]:
        add("ingredient", n)
    for n in TERMS + list(TERM_HASH) + list(MANUAL):
        add("term", n)
    return out


TERMS = [
    "Fish", "Freshwater Fish", "Saltwater Fish", "Seafood", "Shrimp", "Lobster", "Crab", "Shellfish",
    "Crayfish", "Sea Urchin", "Hermit Crab", "Fruit", "Red Fruit", "Yellow Fruit", "Green Fruit", "Blue Fruit",
    "Vegetable", "Red Vegetable", "Green Vegetable", "Yellow Vegetable", "Grain", "Mushroom", "Flower", "Meat",
    "Milk", "Egg", "Bamboo Shoot", "Cooking Pot", "Oven", "Blender", "Common", "Uncommon", "Rare", "Stellar",
    "YieldBoost Fertilizer", "QualityPro Fertilizer", "FastGro Fertilizer", "Composter", "Discover Recipe",
    "Freestyle", "Switch to Freestyle Cooking", "Exit Freestyle", "Unlocked Freestyle Cooking",
    "Simple", "Signature", "Banquet", "Secret", "Starfish", "Mollusk", "Insect",
    "Stir-Fry", "Stew", "Grilled Dish", "Soup", "Dessert", "Drink", "Fried Food", "Main Dish",
]
# Бета-имена вики -> имя в релизном клиенте (с обоснованием).
ALIASES = {
    "Fuchsia Violet": ("Fuchsia Stock", "Violet renamed to Stock; wiki #054 = BIdCfg 56217"),
    "Primrose Violet": ("Primrose Stock", "wiki #055 = BIdCfg 56218"),
    "Twilight Violet": ("Twilight Stock", "wiki #056 = BIdCfg 56219"),
    "Black Velvet Violet": ("Dusty Stock", "wiki #057 = BIdCfg 56220 (only remaining Stock hybrid)"),
    "Nightstar Violet": ("Nightstar Stock", "wiki #058 = BIdCfg 56221"),
    "Pink Sunset Moss Rose": ("Alpenglow Moss Rose", "wiki #072 ~ BIdCfg 56242, RU 'закатно-розовый'"),
    "Sunset Moss Rose": ("Amberglow Moss Rose", "wiki #073 ~ BIdCfg 56243, RU 'закатно-багряный'"),
    "Blue and White Agapanthus": ("Blue Ice Agapanthus", "RU 'сине-белый'; Blue+White parents"),
    "Dreamy Seabreeze Lobster Stew": ("Seabreeze Lobster Stew", "same alias as update_data.FX_ALIASES"),
    "Tomato & Shoot Borscht": ("Tomato & Bamboo Shoot Borscht", "same alias as update_data.FX_ALIASES"),
    "Fluorite House Blueprint": ("Fluorite Wilds House Blueprint", "only Fluorite blueprint; RU 'Флюоритового домика'"),
    "Floofy House Blueprint": ("Fluffnest House Blueprint", "RU 'Пушистого домика' = 'Floofy House' building (2086485361)"),
    "Miraprint": ("MiraLoomi", "Final Beta rename per petitplanetwiki.net/currencies; wiki icon 'MiraLoomi Icon.png'; "
                  "same use (daily Footprints -> Curio Emporium)"),
    "Mushi no Mori House Blueprint": ("Bugsong House Blueprint", "Isaki's bug house; RU 'Мусинаку' (inferred)"),
}
# Термины с несколькими переводами: фиксированная строка TextMap (контекст по CHS — см. REPORT.md).
TERM_HASH = {
    "Fish": "3655474209",              # 鱼类, категория ингредиента
    "Freshwater Fish": "1866394729",   # 河鱼, так везде в игре (медали, квесты)
    "Saltwater Fish": "1866394728",
    "Crab": "3655392921",              # 蟹类
    "Fruit": "1650820971",             # 水果类
    "Vegetable": "784889848",          # 蔬菜类 (а не 素菜 = тип блюда)
    "Grain": "2853393674",             # 谷物类 (а не префикс случайного ника)
    "Meat": "3655777857",              # 肉 (а не 荤菜 = тип блюда)
    "Flower": "213172647",             # 鲜花, как тег 食材_鲜花
    "Mushroom": "4151158177",
    "Shrimp": "581733691",
    "Insect": "301008948",
    "Common": "1713561980", "Uncommon": "1713561981", "Rare": "1713561982", "Stellar": "1713561983",
    "Miracle": "1713561984",
    "Vegetable (dish type)": "3314757923", "Meat (dish type)": "3655678356",
    "Mixed (dish type)": "2330612189", "Recipe": "2144279618", "Recipe (new, cooking UI)": "1289714785",
    "Recipes": "2100647620", "Cook": "962314490", "Ingredients": "3722196139",
    "Missing ingredients": "962314489", "Not Learned": "3722196140", "Cooking Skill": "3722196143",
    "Cooking": "180227236", "Seasoning": "80890670", "Fertilizer": "2866712705", "Kitchenware": "674000913",
}
# Ручные значения: (ru, источник).
MANUAL = {
    "Dreamy Sugarberry Juice": ("Сказочный сок «Сладкие ягодные грёзы»",
                                f"{REPO} textmap:1721258628 (Miracle Parade dialogue line naming this dish)"),
    "Freestyle Cooking": ("Готовка по вдохновению", f"{REPO} derived from textmap:3722196141 "
                          "'Switch to Freestyle Cooking' = 'Переключиться на готовку по вдохновению'"),
    "Freestyle Mode": ("Режим «По вдохновению»", f"{REPO} derived from textmap:977720646 "
                       "'How do I cook using Freestyle Mode?' = 'Как готовить в режиме «По вдохновению»?'"),
    # Отдельных строк нет: первое слово всех официальных имён с этим префиксом (м.р./ж.р.).
    "Plump": ("Наливной", f"{REPO} derived: 17/17 BIdCfg 'Plump X' crops start with Наливной/Наливная"),
    "Strange": ("Удивительный", f"{REPO} derived: 16/17 'Strange X' crops start with Удивительный/-ая "
                "(Strange Passion Fruit = Чудесная маракуйя)"),
    "Dreamcrown": ("Сказочный", f"{REPO} derived: 17/17 'Dreamcrown X' crops start with Сказочный/-ая"),
    "Stunted": ("Невзрачный", f"{REPO} derived: 18/18 'Stunted X' crops start with Невзрачный/-ая"),
}

def wiki_descriptions(names):
    """|description= из инфобоксов petitplanet.wiki — только из кэша (robots.txt вики запрещает ботов)."""
    cache = load(CACHE / "wiki_desc.json")
    return {n: cache[n] for n in names if cache.get(n)}


WIKI_DESC = {}

if __name__ == "__main__":
    WIKI_DESC.update(wiki_descriptions([n for n in targets() if not lookup(n) and n not in MANUAL and len(n) < 60]))
    ru, src, alts, miss = {}, {}, {}, collections.defaultdict(list)
    tg = targets()
    for n, cat in tg.items():
        if n in MANUAL:
            ru[n], src[n] = MANUAL[n]
            continue
        if n in TERM_HASH:
            h = TERM_HASH[n]
            ru[n] = clean_ru(RU[h])
            src[n] = f"{REPO} textmap:{h} (CHS {CHS.get(h)!r}; chosen among {len(by_text.get(key(n.split(' (')[0]), []))} same-EN strings)"
            continue
        r = lookup(n) or (n in WIKI_DESC and by_description(WIKI_DESC[n]))
        if r:
            ru[n], src[n] = r[0], f"{REPO} {r[1]}"
            if r[2]:
                alts[n] = r[2]
        else:
            miss[cat].append(n)
    stats = collections.Counter(tg.values())
    hit = collections.Counter(tg[n] for n in ru)
    for c in stats:
        print(f"{c}: {hit[c]}/{stats[c]}")
    print("total", len(ru), "/", len(tg))
    (OUT / "ru.json").write_text(json.dumps(ru, ensure_ascii=False, indent=1, sort_keys=True))
    (OUT / "ru_sources.json").write_text(json.dumps(src, ensure_ascii=False, indent=1, sort_keys=True))
    (OUT / "ru_alternatives.json").write_text(json.dumps(alts, ensure_ascii=False, indent=1, sort_keys=True))
    (OUT / "missing.json").write_text(json.dumps(miss, ensure_ascii=False, indent=1))
    (OUT / "coverage.json").write_text(json.dumps(
        {c: {"found": hit[c], "total": stats[c]} for c in stats} | {"version": VERSION["build"],
         "dataRevision": VERSION["dataRevision"]}, indent=1))
