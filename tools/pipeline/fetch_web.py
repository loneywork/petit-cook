"""Обновляет веб-кэш tools/pipeline/cache/ (при ошибке остаётся прежний кэш).

По умолчанию: starcove.wiki/en/ids.json — список живого контента (сайт сам предлагает его вместо парсинга страниц).
--with-web: ещё Miracle Parade API (api.miracleparade.com/v1/export, /datasets/cooking и /datasets/flower-breeding —
пары скрещивания цветов из записей игроков; лимит export — 10/час).
Другие сайты не опрашиваются: их последние выгрузки заморожены в cache/ (petitplanet.wiki, petitorial — robots.txt
запрещает ИИ-ботов; gamewith просит не парсить).
"""
import datetime
import json
import re
import sys
import urllib.request

from build_items_db import key
from common import CACHE, UA

MP = "https://api.miracleparade.com/v1"


def get_json(url, timeout=120):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout) as r:
        return json.loads(r.read())


def write(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=0), encoding="utf-8")
    tmp.replace(path)


def starcove():
    d = get_json("https://starcove.wiki/en/ids.json")
    ids = sorted({x["id"] for x in d["entities"]})
    if len(ids) < 1000:
        raise SystemExit(f"starcove ids.json looks broken: {len(ids)} ids")
    write(CACHE / "starcove_ids.json", {"version": d["version"], "ids": ids})
    print("starcove", d["version"], len(ids), "ids")


def eng(v):
    if isinstance(v, dict) and "eng" in v:
        return v["eng"]
    if isinstance(v, dict):
        return {k: eng(x) for k, x in v.items()}
    if isinstance(v, list):
        return [eng(x) for x in v]
    return v


def mp_recipes(api, ds):
    """= research/recipes/parse_sites.miracleparade()."""
    ds = {s["id"]: s for s in ds["sections"]}
    table = {r["dish"][0]["ref"]: eng(r) for r in ds["dishes"]["rows"]}
    effects = {}
    for r in ds["dish-effects"]["rows"]:
        for d in r["dish"]:
            if "effect" in r:
                effects.setdefault(d["ref"], []).append({"effect": eng(r["effect"]), "chance": r.get("chance")})
            else:
                effects.setdefault(d["ref"], []).append({"gift_effect": eng(r["gift"]), "chance": r.get("gift_chance")})
    out = []
    for x in api:
        if x["id"].split(".")[1][:3] not in ("201", "204"):
            continue
        extra = {e["label"]["eng"]: eng(e["value"]) for e in x.get("extra", [])}
        t = table.get(x["id"], {})
        out.append({
            "id": int(x["id"].split(".")[1]), "slug": x["slug"], "name": x["name"]["eng"],
            "name_chs": x["name"].get("chs"), "taste": x.get("taste"), "icon": x.get("icon"),
            "ingredients": extra.get("Ingredients"), "quality": extra.get("Quality"),
            "dish_type": extra.get("Dish type"), "cooked_in": extra.get("Cooked in"),
            "strength": extra.get("Base Strength"), "effects_text": extra.get("Effects"),
            "recipe_flag": extra.get("Recipe"), "obtained_from": extra.get("Obtained from"),
            "type": t.get("type"), "category": t.get("category"), "cookware": t.get("cookware"),
            "chef": t.get("chef"), "price_low": t.get("priceLow"), "price_high": t.get("priceHigh"),
            "effects": effects.get(x["id"], []),
        })
    return out


def ref_id(x):
    return int(x[0]["ref"].split(".")[1])


def mp_flower_pairs(ds):
    """/datasets/flower-breeding → пары скрещивания (id цветков из BItemCfg). Источник самих пар — игроки (community guides):
    в клиенте игры таблицы пар нет (research/flowers/REPORT.md)."""
    sec = {s["id"]: s for s in ds["sections"]}
    pairs = [{"a": ref_id(r["parentA"]), "b": ref_id(r["parentB"]), "r": ref_id(r["result"])} for r in sec["pairs"]["rows"]]
    if len(pairs) < 30:
        raise SystemExit(f"Miracle Parade flower-breeding looks broken: {len(pairs)} pairs")
    return {"source": "https://miracleparade.com/data/flower-breeding", "fetched": str(datetime.date.today()),
            "note": eng(ds.get("intro")), "pairs": pairs}


def miracleparade():
    flowers = mp_flower_pairs(get_json(MP + "/datasets/flower-breeding"))
    export = get_json(MP + "/export", timeout=300)
    cooking = get_json(MP + "/datasets/cooking")
    cooking["sections"] = [s for s in cooking["sections"] if s["id"] in ("dishes", "dish-effects")]
    sell = {}
    for x in export["critter"]:
        s = eng(next(e["value"] for e in x["extra"] if eng(e["label"]) == "Sell price by stars"))
        sell[int(x["gameId"].split(":")[1])] = [int(v) for v in re.findall(r"★+ (\d+)", s)]
    names, ids = set(), set()
    for k in ("critter", "crop", "forage", "item", "currency"):
        for x in export[k]:
            names.add(key(x["name"]["eng"]))
            gid = x.get("gameId") or ""
            if ":" in gid:
                ids.add(int(gid.split(":")[1]))
    recipes = mp_recipes(export["recipe"], cooking)
    if len(sell) < 100 or len(recipes) < 100:
        raise SystemExit(f"Miracle Parade export looks broken: {len(sell)} critters, {len(recipes)} recipes")
    src = json.loads((CACHE / "item_sources.json").read_text())
    src["miracleparade"] = {"keys": sorted(names), "ids": sorted(ids)}
    write(CACHE / "mp_critter_sell.json", sell)
    write(CACHE / "mp_ds_cooking.json", cooking)
    write(CACHE / "recipes/miracleparade.json", recipes)
    write(CACHE / "item_sources.json", src)
    write(CACHE / "mp_flower_pairs.json", flowers)
    print("miracleparade", len(sell), "critters,", len(recipes), "recipes,", len(names), "names")


if __name__ == "__main__":
    starcove()
    if "--with-web" in sys.argv:
        miracleparade()
