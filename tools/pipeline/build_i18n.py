"""build/i18n/<lang>.json: игровые строки на всех 15 языках клиента (TextMap<LANG>.json датамайна).

Секции файла (пустые строки и отсутствующие переводы опущены, сервер берёт EN):
  n     id → название (предметы, существа, блюда, одежда, всё из каталога, карты, деревья, валюты)
  d     id → описание предмета (BItemCfg.textid_itemdescribe)
  nb    EN-имя соседа → имя (BNpcCfg)
  tag   EN-тег ингредиента (как в items.json tags / слотах рецептов) → название тега в игре
  gtag  EN-тег подарков (gifts.json likes/dislikes) → название
  gn    EN-имя предмета из loves/likes/dislikes, которого нет в каталоге (предметы заданий) → название
  src   id BSourceCfg → «как получить»
  rank  BItemCfg.rank → качество/редкость (BChangeClothesRankCfg)
  w     хэш TextMap → регион/время/погода появления существа
  s     EN-строка → официальная строка: посуда, категории и типы блюд, эффекты, задания и события из
        «как получить» рецептов, магазины и разделы, слоты одежды, подкатегории каталога, среды обитания, сезоны
  fc    цвет цветка (white, pink…, flowers.json) → название цвета в игре (теги 白色/粉色… дерева тегов)
  term  ключ → игровой термин для текста интерфейса ({@ключ} в static/i18n/*.json)
  astro Астровояж: z.<слой> зона, i.<id> островок, st.<id> тип островка, hab.<id> среда обитания, rock.<id> руда,
        t.<ключ> термины (build/astro/astro.json["strings"], build_astro.py)
build/i18n/coverage.json — покрытие по секциям и языкам. Входы: build/{catalog,recipes,gifts,tags,datamine,prices,flowers,astro},
data/game/clothing.json. Память: TextMap грузятся по одному (EN, RU, CHS держатся для поиска официальных строк).
"""
import gc
import re

from build_items_db import norm
from build_tags import APP_TAGS, WIKI_LABEL
from common import BINOUT, BUILD, GAME, dump, excel, load, out_dir, textmap

OUT = out_dir("i18n")
LANGS = {"en": "EN", "ru": "RU", "chs": "CHS", "cht": "CHT", "jp": "JP", "kr": "KR", "de": "DE", "fr": "FR",
         "es": "ES", "pt": "PT", "it": "IT", "id": "ID", "th": "TH", "tr": "TR", "vi": "VI"}

# хэши TextMap игровых терминов, которые встречаются в тексте интерфейса (найдены по RU-тексту, см. tools/README.md)
TERMS = {
    "wardrobe": "157822501", "discover": "2167398386", "freestyle": "2056422349", "tradein": "1171276314",
    "tokens": "1662191039", "kiosk": "1022533754", "suggest": "2931415166", "unlock_counter": "3711704469",
    "new_looks": "1907014389", "quest_bonfire": "2453283629", "quest_bonfire_nb": "1449546068",
    "starsea": "2150224865", "curio": "1600315129", "got_minute": "2085079190", "bazaar": "1783769208",
    "greenmarket": "598005023", "dough": "1662191006", "pot": "4283280979", "oven": "4283280980",
    "blender": "4283280981", "nb_clothing": "2284697260", "workbench": "1002817023", "composter": "1023450667",
    "aleo": "1093230287", "bond": "2826259836", "special_activities": "180227445", "backpack": "1050164953",
    "clothing": "1168229750", "neighbors": "1350502622", "recipes": "2100647620", "fertilizer": "2866712705",
    "glenn_shop": ("Glenn's Goods", "Магазин Гленна"), "loomix": ("Loomix Mart", "Люмикс-стор"),
    "miracle_feast": "1030065920", "inspo": "180227326", "birthday": "293327001", "likes": "1258776461",
    "dislikes": "1258776463", "quality": "1432238211", "sell": "2122379608", "seeds": "2111253061",
    "harvest": "3054292454", "size": "1265471533", "best_friend": "2836769197", "breeding": "3356279653",
    "objects": "106687399", "scroll_switch": "2823093598", "crops_mats": "717371203",
    "voyage": "1704856979", "islet": "154047077", "anchor": "1024375831",
}
TERM_IDS = {"nightgown": "Sleepymoon Nightgown", "fert_yield": 20080, "fert_vigor": 20081, "fert_maturity": 20082,
            "meat": 2000050, "milk": 2000052, "egg": 2000051}
KITCHEN = {"Cooking Pot": "4283280979", "Oven": "4283280980", "Blender": "4283280981"}
DISH_TYPE = {"Stir-Fry": "1030065912", "Stew": "1030065913", "Grilled Dish": "1030065914", "Soup": "1030065915",
             "Dessert": "1030065916", "Drink": "1030065917", "Fried Food": "1030065918", "Main Dish": "1030065919",
             "Miracle Feast": "1030065920"}
CATEGORY = {"Simple": "838036242", "Signature": "838036243", "Banquet": "838036244", "Secret": "838036245",
            "Freestyle": "2056422349", "Miracle Feast": "1030065920", "Mysterious": ("Mysterious Dish", "Таинственное блюдо")}
# 1355762802…805 («Spring»…) в CHS — прилагательные «空洞的/充实的…», в JP — хирагана; 589121881… — 春季/春 и т. д.
SEASON = {"Spring": "589121881", "Summer": "593594107", "Autumn": "78485858", "Winter": "697064977",
          "AllSeason": "3713415448"}
# значение — хэш, список хэшей (первый, переведённый на язык, т. е. не равный EN) или (EN, RU) для поиска;
# «river»/«sea» в нижнем регистре в CHS/CHT не переведены. Среды обитания выводятся с заглавной буквы.
HABITAT = {"InlandRiver": "1905965016", "Sea": ["976752530", "3778244884"], "IntertidalZone": ("Intertidal Zone", "Приливная зона"),
           "Highlake": ("Mountain Lake", "Горное озеро"), "Meadow": ("", "Луг"), "Trees": ("Trees", "Деревья"),
           "Cliff": ("Cliffs", "Скалы")}
SHOP = {"Glenn's Goods": ("Glenn's Goods", "Магазин Гленна"), "Loomix Mart": ("Loomix Mart", "Люмикс-стор"),
        "Neighbor Wardrobe": ("Neighbor Wardrobe", "Соседский гардероб"),
        "Galactic Bazaar Prize Kiosk": ("Galactic Bazaar", "Галактический базар"), "Giftarium": (None, "Регалиум")}
SUB_EN = {"Seedling": "Sprout", "Withered Plant": "Withered Crop", "Gemstone": "Sparkling Gem", "Sap": "Tree Sap"}
SLOT_ZH = {"Headwear": "头戴物", "Tops": "上装", "Bottoms": "下装", "Footwear": "鞋子", "One-Pieces": "连体装",
           "Socks": "袜子", "Face Accessories": "面饰", "Handhelds": "手持饰品", "Hairstyle": "发型", "Eyes": "眼睛",
           "Hand Accessories": "手部饰品", "Back Accessories": "背饰", "Ear Accessories": "耳饰", "Brows": "眉毛"}
SLOT_RU = {"Headwear": "Аксессуары для головы", "Tops": "Верх", "Bottoms": "Низ", "Footwear": "Обувь",
           "One-Pieces": "Слитная одежда", "Socks": "Носки", "Face Accessories": "Аксессуары для лица",
           "Handhelds": "Украшение в руках", "Hairstyle": "Причёска", "Eyes": "Глаза", "Hand Accessories": "Аксессуары для рук",
           "Back Accessories": "Аксессуары для спины", "Ear Accessories": "Аксессуары для ушей", "Brows": "Форма бровей"}


def java_hash(key):
    h = 0
    for b in key.strip().encode("utf-8"):
        h = (h * 31 + b) & 0xFFFFFFFF
    return str(h)


def clean(s, desc=False):
    s = re.sub(r"</?style[^>]*>", "", s or "")
    # род игрока ({M#…}{F#…} в любом порядке или одиночный {F#…}) — мужской вариант; имя игрока — «ты»-нейтрально
    s = re.sub(r"\{F#[^{}]*\}", "", re.sub(r"\{M#([^{}]*)\}", r"\1", s))
    s = re.sub(r"</?i>", "", s.replace("{NON_BREAK_SPACE}", "\xa0")).replace("{玩家昵称}", "")
    if desc:
        return "\n".join(norm(x) for x in s.replace("\\n", "\n").split("\n")).strip()
    s = norm(s)
    return s[:-1] if len(s) < 40 and s.endswith(".") and not s.endswith("..") else s


def key(s):
    return re.sub(r"\s+", " ", (s or "").replace("\xa0", " ")).strip().casefold().replace("ё", "е")


class Finder:
    """Официальная строка по EN-тексту с подсказкой RU/CHS (одинаковый EN бывает у разных строк)."""

    def __init__(self, en, ru, chs):
        self.en, self.ru, self.chs = en, ru, chs
        self.by_en, self.by_ru = {}, {}
        for h, v in en.items():
            self.by_en.setdefault(key(v), []).append(h)
        for h, v in ru.items():
            self.by_ru.setdefault(key(v), []).append(h)

    def find(self, en=None, ru=None, zh=None):
        """Сначала совпадение и EN, и RU; потом EN (с CHS-подсказкой, голосуя по RU); потом только RU."""
        by_ru = self.by_ru.get(key(ru), []) if ru else []
        c = self.by_en.get(key(en), []) if en else []
        if both := [h for h in by_ru if key(self.en.get(h)) == key(en)]:
            return min(both, key=int)
        if zh:
            c = [h for h in c if self.chs.get(h) == zh] or c
        if not c:
            return min(by_ru, key=int) if by_ru else None
        votes = {}
        for h in c:
            votes.setdefault(self.ru.get(h), []).append(h)
        best = max(votes.items(), key=lambda kv: (kv[0] is not None, len(kv[1])))
        return min(best[1], key=int)


def tag_hash(node, ui, en):
    u = ui.get(str(node["TagId"])) or {}
    enum = node["EnumName"]
    for k in (((u.get("nameInGame") or {}).get("textId") or "").strip(), f"TagDisplayName_{enum}",
              f"TagDisplayName_{enum.split('_', 1)[-1]}"):
        if k and java_hash(k) in en:
            return java_hash(k)
    return None


def how_strings(h):
    """EN-названия заданий, событий и писем из how_to_get рецепта (переводятся как официальные строки)."""
    out = []
    if m := re.match(r"Memo Task Reward: quest '(.+)'", h):
        out.append(m.group(1))
    if m := re.match(r"Event (.+?): quest '(.+)'", h):
        out += [m.group(1), m.group(2)]
    if m := re.match(r"PuffPost letter '(.+?)' from (.+?) \(", h):
        out += [m.group(1), m.group(2)]
    return out


def requests():
    """Что переводить: секция → {ключ: хэш TextMap}."""
    EN, RU, CHS = textmap("EN"), textmap("RU"), textmap("CHS")
    f = Finder(EN, RU, CHS)
    ids = {r["id"]: r for r in excel("BIdCfg")}
    items = {r["id"]: r for r in excel("BItemCfg")}
    cat = load(BUILD / "catalog/catalog.json")["items"]
    clothing = load(GAME / "clothing.json")
    recipes = load(BUILD / "recipes/recipes.json")
    gifts = load(BUILD / "gifts/gifts.json")
    req = {s: {} for s in ("n", "d", "nb", "tag", "gtag", "gn", "src", "rank", "w", "s", "fc", "term", "astro")}
    miss = {}

    name_ids = set()
    for e in cat:
        name_ids.update([e["id"]] + e.get("ids", []))
        for k in ("recipe_card", "teaches"):
            if e.get(k):
                name_ids.add(e[k])
        for k in ("seed", "plant", "grows", "harvest"):
            name_ids.update(e.get(k, []))
        if e.get("diy"):
            name_ids.add(e["diy"]["card"])
            name_ids.update(m[0] for m in e["diy"]["mats"])
        for g in e.get("get", []):
            if g[0] in ("chop", "shake"):
                name_ids.update(g[1])
            elif g[0] == "box":
                name_ids.add(g[1])
        for o in e.get("shop", []):
            if isinstance(o.get("cur"), int):
                name_ids.add(o["cur"])
        if (t := items.get(e["id"], {}).get("textid_itemdescribe")) and str(t) in EN:
            req["d"][str(e["id"])] = str(t)
    for c in clothing.values():
        name_ids.add(c["id"])
        name_ids.update(v["id"] for v in c["neighbor_versions"])
    name_ids.update(r["game_id"] for r in recipes if r.get("game_id"))
    for r in load(BUILD / "datamine/recipes_diy.json"):
        name_ids.add(r["output"])
        name_ids.update(m["item"] for m in r["materials"])
    fl = load(BUILD / "flowers/flowers.json")
    name_ids.update(x["id"] for x in fl["species"])
    for v in fl["variants"]:
        name_ids.update(v[k] for k in ("flower", "plant", "bud", "seedling", "seed") if v.get(k))
    for c in fl["crops"]:
        name_ids.update(i for i in (c["seed"], c["crop"], c["dream"]) if i)
        name_ids.update(i for m in c["mutants"] for i in (m["plant"], m["fruit"]) if i)
    for i in sorted(name_ids):
        if (t := ids.get(i, {}).get("textid_name")) and str(t) in EN:
            req["n"][str(i)] = str(t)

    npc = {r["id"]: r for r in excel("BNpcCfg")}
    for nm, v in gifts["neighbors"].items():
        req["nb"][nm] = str(npc[v["id"]]["textid_name"])
    by_en_npc = {}
    for r in npc.values():
        if (t := EN.get(str(r["textid_name"]))):
            by_en_npc.setdefault(t, str(r["textid_name"]))
    for c in clothing.values():  # кому подходит одежда соседа
        for n in c["wearable_by"] + [w for v in c["neighbor_versions"] for w in v["wearable_by"]]:
            if n not in req["nb"] and n in by_en_npc:
                req["nb"][n] = by_en_npc[n]

    # теги ингредиентов: клиентские метки (tags_ru.json) + метки слотов рецептов
    tree = load(BINOUT / "NewTag/TagStructure_EntityTag.json")["AllNodes"]
    ui = next(iter(load(BINOUT / "NewTag/Data/EntityTag/TagUIData.json").values()))
    by_name = {n["TagName"]: n for n in tree.values()}
    for cn, t in load(BUILD / "tags/client_tags.json").items():
        lbl = WIKI_LABEL.get(cn) or t.get("display_name_en") or t.get("enum")
        if lbl and cn in by_name and (h := tag_hash(by_name[cn], ui, EN)):
            req["tag"].setdefault(lbl, h)
    for lbl, (ref, _) in APP_TAGS.items():
        if isinstance(ref, int):
            if (t := ids.get(ref, {}).get("textid_name")):
                req["tag"].setdefault(lbl, str(t))
        elif ref in by_name and (h := tag_hash(by_name[ref], ui, EN)):
            req["tag"].setdefault(lbl, h)
    for t in gifts["meta"]["tag_ids"].values():
        h = f.find(t["label_en"], zh=t.get("chs"))
        if h and CHS.get(h) == t.get("chs"):
            for k in {t["label_en"], t.get("wiki_alias") or t["label_en"]}:
                req["gtag"][k] = h
        else:
            miss.setdefault("gtag", []).append(t["label_en"])
    # предметы из предпочтений соседей, которых нет в каталоге (предметы заданий): EN-имя → хэш TextMap
    cat_en = {e["en"] for e in cat}
    for v in gifts["neighbors"].values():
        for w in v.get("loves", []) + v.get("likes", []) + v.get("dislikes", []):
            if w not in req["gtag"] and w not in req["tag"] and w not in cat_en and w not in req["gn"] and (h := f.find(w)):
                req["gn"][w] = h

    from build_flowers import COLOR
    for zh, c in COLOR.items():
        if zh in by_name and (h := tag_hash(by_name[zh], ui, EN)):
            req["fc"][c] = h
        else:
            miss.setdefault("fc", []).append(c)
    for r in excel("BSourceCfg"):
        req["src"][str(r["sourceid"])] = str(r["textid_sourcedescription"])
    for r in excel("BChangeClothesRankCfg"):
        req["rank"][str(r.get("rank", 0))] = str(r["textid_name"])
    for e in cat:
        for k in ("region", "time", "weather"):
            if (h := (e.get("where") or {}).get(k)):
                req["w"][h] = h

    s = req["s"]

    def official(k, en=None, ru=None, zh=None):
        h = f.find(k if en is None else en, ru, zh)
        if h:
            s[k] = h
        else:
            miss.setdefault("s", []).append(k)

    for table in (KITCHEN, DISH_TYPE, CATEGORY, SEASON, HABITAT):
        for k, v in table.items():
            if isinstance(v, tuple):
                official(k, *v)
            else:
                s[k] = v
    for k, (en, ru) in SHOP.items():
        official(k, en or "", ru)
    for k, zh in SLOT_ZH.items():
        official(k, None, SLOT_RU[k], zh)
    for r in recipes:
        if r.get("effect"):
            official(r["effect"])
        for x in how_strings(r.get("how_to_get") or ""):
            official(x)
    for o in load(BUILD / "prices/prices.json")["shop"].values():
        if o.get("section") and o["section"] not in s:
            official(o["section"])
    bags = {r["bagtypeid"]: str(r["textid_bagtypename"]) for r in excel("BBagTypeCfg")}
    for sub, src in load(BUILD / "catalog/subs.json").items():
        if "tag" in src and src["tag"] in by_name and (h := tag_hash(by_name[src["tag"]], ui, EN)):
            s[sub] = h
        elif "bag" in src and src["bag"] in bags:
            s[sub] = bags[src["bag"]]
        elif "ru" in src:
            official(sub, SUB_EN.get(sub, sub), src["ru"])

    req["astro"] = dict(load(BUILD / "astro/astro.json")["strings"])
    for k, v in TERMS.items():
        req["term"][k] = (f.find(*v) if isinstance(v, tuple) else v)
    en_id = {e["en"]: e["id"] for e in cat}
    for k, v in TERM_IDS.items():
        i = en_id.get(v, v)
        if (t := ids.get(i, {}).get("textid_name")):
            req["term"][k] = str(t)
    return req, miss


def main():
    req, miss = requests()
    gc.collect()
    cov, first = {}, {}
    for code, tm_name in LANGS.items():
        tm = textmap(tm_name)
        out = {}
        for sec, keys in req.items():
            vals = {}
            for k, h in keys.items():
                for hh in h if isinstance(h, list) else [h]:
                    v = clean(tm.get(hh or ""), desc=sec == "d")
                    if v and (code == "en" or v.casefold() != (first.get(sec, {}).get(k) or "").casefold()):
                        break
                if v and sec == "s" and k in HABITAT:
                    v = v[:1].upper() + v[1:]
                if v and not v.lower().startswith("test"):
                    vals[k] = v
            out[sec] = vals
        if code == "en":
            first = out
            cov.setdefault(sec, {"total": len(keys)})[code] = len(vals)
        dump(OUT / f"{code}.json", out, indent=None, separators=(",", ":"))
        del tm, out
        gc.collect()
    dump(OUT / "coverage.json", {"coverage": cov, "not_found": miss})
    worst = {sec: min((v for k, v in c.items() if k != "total"), default=0) for sec, c in cov.items()}
    print("i18n:", len(LANGS), "langs;", ", ".join(f"{sec} {worst[sec]}/{c['total']}" for sec, c in cov.items()),
          "(min over langs)", f"not found: {sum(len(v) for v in miss.values())}")


if __name__ == "__main__":
    main()
