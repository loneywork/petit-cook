"""build/flowers/flowers.json: цветы для вкладки «Цветы» — виды, цвета, стадии посадки, пары скрещивания, а также
мутации урожая (BCropMutant*), на которые влияют цвета соседних растений.

Входы: датамайн (BFlowerDropCfg, BTreePlantCfg, BItemUseCfg, BItemCfg.setid → BIdCfg type 500 «花套组» = вид цветка,
BIdCfg.tag_color / tag_property, BCropPlantCfg, BCropMutantCfg/TemplateCfg/CheckCfg, BFlower*WaterParticipCfg),
build/catalog/catalog.json (какие предметы вышли, иконки, цены), cache/mp_flower_pairs.json — пары скрещивания из записей
игроков (Miracle Parade): в клиенте игры таблицы пар нет, её считает сервер (research/flowers/REPORT.md).
Имена — в data/game/i18n (секция n по id, цвета — секция fc), см. build_i18n.py.
"""
import collections

from common import BUILD, CACHE, GAME, dump, excel, load, out_dir, textmap, vkey

OUT = out_dir("flowers")
COLOR = {"白色": "white", "黄色": "yellow", "粉色": "pink", "红色": "red", "橙色": "orange", "蓝色": "blue", "青色": "teal",
         "紫色": "purple", "绿色": "green", "黑色": "black"}
MUT = {"变异红": "red", "变异黄": "yellow", "变异蓝": "blue", "变异紫": "purple", "变异青": "teal", "变异绿": "green",
       "变异橙": "orange"}


def split(s):
    return [x for x in (s or "").split(",") if x]


def main():
    EN = textmap("EN")
    ids = {r["id"]: r for r in excel("BIdCfg")}
    items = {r["id"]: r for r in excel("BItemCfg")}
    name = lambda i: EN.get(str(ids.get(i, {}).get("textid_name")), "")  # noqa: E731
    cat = {}
    for e in load(BUILD / "catalog/catalog.json")["items"]:
        for i in [e["id"]] + e.get("ids", []):
            cat.setdefault(i, e)
    icon_ok = lambda i: bool(cat.get(i, {}).get("icon")) and any(  # noqa: E731
        (d / cat[i]["icon"]).exists() for d in (GAME / "icons", BUILD / "icons"))
    by_en27 = {name(i): i for i, r in ids.items() if r.get("type") == 27}
    seed_of = {int(r["effectparams"]): r["id"] for r in excel("BItemUseCfg")
               if r.get("effecttype") == "ITEM_USE_EFFECT_PLANT_FIXED_SEEDLING"}

    variants, missing_icons = [], []
    for r in excel("BFlowerDropCfg"):
        plant, bud, flower = r["id"], r.get("budid"), r.get("dropid")
        if not bud or flower not in cat:
            continue
        seedling = by_en27.get(name(plant).removesuffix(" Plant") + " Seedling")
        species = items.get(flower, {}).get("setid")
        if not species or ids.get(species, {}).get("type") != 500:
            continue
        tags = ids[plant]
        v = {"flower": flower, "plant": plant, "bud": bud, "seedling": seedling, "seed": seed_of.get(seedling),
             "species": species, "colors": [COLOR[c] for c in split(tags.get("tag_color")) if c in COLOR],
             "mut": [MUT[t] for t in split(tags.get("tag_property")) if t in MUT],
             "hybrid": "杂交花" in split(tags.get("tag_property")), "rank": items[plant].get("rank", 0),
             "sell": cat[flower].get("sell")}
        for k in ("flower", "plant", "bud", "seedling", "seed"):
            if v[k] and not icon_ok(v[k]):
                missing_icons.append(v[k])
        variants.append({k: x for k, x in v.items() if x not in (None, [], False)})
    vby = {v["flower"]: v for v in variants}

    # пары: только внутри одного вида и между вышедшими цветами; поколение = 1 + max(поколения родителей)
    raw = load(CACHE / "mp_flower_pairs.json")
    pairs, dropped = [], []
    for p in raw["pairs"]:
        a, b, res = vby.get(p["a"]), vby.get(p["b"]), vby.get(p["r"])
        if a and b and res and a["species"] == b["species"] == res["species"]:
            pairs.append({"species": a["species"], "a": p["a"], "b": p["b"], "r": p["r"]})
        else:
            dropped.append(p)
    gen = {v["flower"]: 0 for v in variants if v.get("seed")}
    for _ in range(6):
        for p in pairs:
            if p["a"] in gen and p["b"] in gen:
                g = 1 + max(gen[p["a"]], gen[p["b"]])
                gen[p["r"]] = min(gen.get(p["r"], 99), g)
    for v in variants:
        if v["flower"] in gen:
            v["gen"] = gen[v["flower"]]
    species = []
    for sid in sorted({v["species"] for v in variants}):
        vs = sorted((v for v in variants if v["species"] == sid), key=lambda v: (v.get("hybrid", False), v.get("rank", 0), v["flower"]))
        species.append({"id": sid, "en": name(sid), "variants": [v["flower"] for v in vs]})

    # мутации урожая: «奇特» (Dreamcrown) культура может стать цветной мутацией; вес варианта растёт, если в радиусе
    # searchrange вокруг растения не меньше tagthreshold сущностей с тегом его цвета (变异X) — в т. ч. цветов
    tpl = {r["id"]: {"base": r.get("baseweight", 0), "boost": r.get("tagboostweight", 0), "need": r.get("tagthreshold", 0),
                     "range": r.get("searchrange", 0)} for r in excel("BCropMutantTemplateCfg")}
    check = [[r.get("commonnum", 0), round(r.get("mutantweight", 0) / 100)] for r in excel("BCropMutantCheckCfg")]
    muts = collections.defaultdict(list)
    for r in excel("BCropMutantCfg"):
        muts[r["seedid"]].append(r)
    crops = []
    for r in excel("BCropPlantCfg"):
        seed = r["seedid"]
        if seed not in muts or seed not in cat:
            continue
        fp, fi = r.get("fruitplantidlist", []), r.get("fruitidlist", [])
        fruit = dict(zip(fp, fi))
        out = []
        for m in muts[seed]:
            f = fruit.get(m["id"])
            kind = "material" if "变异材质" in (ids.get(f, {}).get("tag_type") or "") else "color"
            out.append({"plant": m["id"], "fruit": f, "tags": [MUT[t] for t in split(m["tagorlist"]) if t in MUT],
                        "tpl": m["templateid"], "kind": kind, "sell": cat.get(f, {}).get("sell"), "live": f in cat})
        base = sum(tpl[m["tpl"]]["base"] for m in out)
        for m in out:
            t = tpl[m["tpl"]]
            m["p_base"] = round(100 * t["base"] / base, 1)
            # усиление: вес варианта base + boost (предположение: прибавка; см. REPORT.md), остальные без изменений
            m["p_boost"] = round(100 * (t["base"] + t["boost"]) / (base + t["boost"]), 1)
        crops.append({"seed": seed, "crop": fi[1] if len(fi) > 1 else None, "dream": fi[4] if len(fi) > 4 else None,
                      "mutants": out})
        for m in out:
            for k in ("fruit", "plant"):
                if m.get(k) and m["live"] and not icon_ok(m[k]):
                    missing_icons.append(m[k])
    sources = collections.defaultdict(list)
    for v in variants:
        for c in v.get("mut", []):
            sources[c].append(v["plant"])

    rules = {
        "guest": [round(r["participationpermyriad"] / 100) for r in excel("BFlowerGuestWaterParticipCfg")],
        "npc": [round(r["participationpermyriad"] / 100) for r in excel("BFlowerNpcWaterParticipCfg")],
        "npc_water": {str(r.get("npcid", 0)): r["watercount"] for r in excel("BNpcWaterFlowerCountCfg")},
        "crop_max": excel("BCropConstantCfg")[0].get("mainlandmaxcropnum"),
    }
    res = {"meta": {"version": vkey(), "pairs_source": raw["source"], "pairs_fetched": raw.get("fetched"),
                    "seedling_icon_shared": True},
           "species": species, "variants": variants, "pairs": pairs, "rules": rules,
           "crops": crops, "templates": tpl, "check": check, "mut_sources": sources}
    dump(OUT / "flowers.json", res, indent=None, separators=(",", ":"))
    if dropped:
        print("пары вне вышедших цветов/вида:", dropped)
    if missing_icons:
        print("нет иконки:", sorted(set(missing_icons)))
    print(f"flowers: {len(species)} видов, {len(variants)} цветов ({sum(1 for v in variants if v.get('hybrid'))} гибридов), "
          f"{len(pairs)} пар, {len(crops)} культур с мутациями, без иконки {len(set(missing_icons))}")


if __name__ == "__main__":
    main()
