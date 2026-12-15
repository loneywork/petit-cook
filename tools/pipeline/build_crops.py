"""build/crops/crops.json: культуры для раздела «Овощи» — грейды урожая, рост и сборы, шансы, доход на грядку в день,
раскладки грядок, уровни фермерства, Гринмаркет.

Входы: датамайн (BCropPlantCfg, BCropFruitCfg, BCropRankCfg, BCropFruitQuantityCfg, BCropGradeCfg, BCropInsectCfg,
BCropMutant*Cfg, BCropPlantLevelCfg/IssueCfg/RightsCfg, BCropConstantCfg, BCropTradingCfg, BCropPriceRangeCfg,
BMarketTimeCfg, BOpenStateCfg, BFertilizerTypeCfg, BIdCfg, BItemCfg), build/catalog/catalog.json (живые предметы,
иконки, магазин), модель crop_model.py. Разбор механики и что в ней выведено — research/crops/REPORT.md.
Радужные варианты и цветы-источники цветов есть и в flowers.json (build_flowers.py); здесь — ещё нецветочные источники
(культуры, кусты, деревья). Имена — по id в data/game/i18n.
"""
import re
import sys

import crop_model as M
from common import BUILD, GAME, dump, excel, load, out_dir, vkey

OUT = out_dir("crops")
MUT = {"变异红": "red", "变异黄": "yellow", "变异蓝": "blue", "变异紫": "purple", "变异青": "teal", "变异绿": "green",
       "变异橙": "orange"}
GROUP = {"谷类作物": "grain", "蔬菜作物": "vegetable", "水果作物": "fruit"}
SHOWTYPE = {"花株": "flower", "灌木": "bush", "树": "tree", "谷物株": "crop", "蔬菜株": "crop", "水果株": "crop"}
TRACKER = {20005: "tree_level", 20001: "harvest", 20038: "strange", 20039: "plump", 20004: "fertilize",
           20003: "dreamcrown"}
FERT_KEY = {20080: "yield", 20081: "quality", 20082: "fast"}
# раскладки для data (подмножество research/crops/layouts.py); A — эта культура, B — другая той же группы роста
LAYOUTS = {
    "blocks2": ["AABBAA", "AABBAA", "BBAABB", "BBAABB", "AABBAA", "AABBAA"],
    "strips2": ["AAAAAAAAAA", "AAAAAAAAAA", "BBBBBBBBBB", "BBBBBBBBBB", "AAAAAAAAAA", "AAAAAAAAAA"],
    "bed_2x10_blocks2": ["AABBAABBAA"] * 2,
    "bed_2x5_blocks2": ["AABBA"] * 2,
    "checker": ["ABABAB", "BABABA"] * 3,
    "bed_2x10": ["AAAAAAAAAA"] * 2,
    "bed_2x5": ["AAAAA"] * 2,
    "mono": ["AAAAAAA"] * 5,
    "beacon_strips2": ["pAApAApAAp", "sAAsAAsAAs", "BBBBBBBBBB", "BBBBBBBBBB", "pAApAApAAp", "sAAsAAsAAs"],
    "beacon_2x10": ["pAApAApAAp", "sAAsAAsAAs"],
}
NEIGH = {"alone": (0, 0), "bed": (5, 0), "mixed": (5, 3), "checker": (4, 4), "mono": (8, 0)}


def r4(x):
    return round(x, 4)


def main():
    T = M.Tables(excel)
    ids = {r["id"]: r for r in excel("BIdCfg")}
    items = {r["id"]: r for r in excel("BItemCfg")}
    prices = {i: r.get("price", 0) for i, r in items.items()}
    cat = {}
    for e in load(BUILD / "catalog/catalog.json")["items"]:
        for i in [e["id"]] + e.get("ids", []):
            cat.setdefault(i, e)
    icon_ok = lambda i: any((d / f"{i}.png").exists() for d in (GAME / "icons", BUILD / "icons"))  # noqa: E731
    gm_range = {r["id"]: [r["pricemin"], r["pricemax"]] for r in excel("BCropPriceRangeCfg")}

    # уровни фермерства: строка N BCropPlantLevelCfg — задания уровня N; права id N·100+k открываются на уровне N+1
    # (так же BOpenStateCfg «种植等级2/3/4/6/7/13»: Удивительная/Наливная, удобрения, Сказочная, Радужные)
    issues = {str(r["id"]): r for r in excel("BCropPlantIssueCfg")}
    rights_by_lv = {}
    for r in excel("BCropPlantRightsCfg"):
        rights_by_lv.setdefault(r["id"] // 100 + 1, []).append(r)
    levels, seed_level = [{"level": 1, "unlock": {}, "need": []}], {}
    for row in sorted(excel("BCropPlantLevelCfg"), key=lambda r: r["id"]):
        lv = row["id"] + 1
        unlock = {}
        for rt in sorted(rights_by_lv.get(lv, []), key=lambda r: r["id"]):
            kind = rt["rightstext"]
            if kind.startswith("CropPlantRights_Seed"):
                unlock.setdefault("seeds", []).extend(int(x) for x in rt["contentidlist"].split(","))
            elif kind.startswith("CropPlantRights_Fertilizer") and rt.get("contentidlist"):
                unlock.setdefault("fertilizers", []).extend(int(x) for x in rt["contentidlist"].split(","))
            elif kind == "CropPlantRights_FertilizerNum":
                unlock["compost_cap"] = int(rt["contentparam"].split(",")[1])
            elif kind.startswith("CropPlantRights_CropTag"):
                unlock.setdefault("tiers", []).extend(
                    {"异形果苗": "strange", "巨型果苗": "plump", "奇特果苗": "dreamcrown",
                     "变异奇特果苗": "radiant"}[t] for t in rt["contenttaglist"].split(","))
        for s in unlock.get("seeds", []):
            seed_level.setdefault(s, lv)
        need = [{"kind": TRACKER[issues[i]["trackerid"]], "goal": issues[i]["issuegoal"]} for i in row["issuelist"]]
        reward = [[int(a), int(b)] for a, b in (x.split(":") for x in row["itemrewardlist"].split(","))]
        levels[-1]["need"] = need
        levels[-1]["reward"] = reward
        levels.append({"level": lv, "unlock": unlock, "need": []})
    opens = excel("BOpenStateCfg")
    luca = sorted(int(m.group(1)) for r in opens if r.get("trueaction1type") == "OPEN_STATE_ACT_MAIN_SCENE_ADD_EXTRA_CROP_NUM"
                  for m in [re.search(r'levelId\\?"?\s*:\s*(\d+)', r["conditiontree"])] if m)
    plus = {int(r["trueaction1params"]) for r in opens if r.get("trueaction1type") == "OPEN_STATE_ACT_MAIN_SCENE_ADD_EXTRA_CROP_NUM"}

    # Гринмаркет: культура по тегу BCropTradingCfg, расписание недель BMarketTimeCfg
    plants = T.plants
    seed_by_fruit = {f: s for s, p in plants.items() for f in p["fruitidlist"]}
    market = {r["croptag"]: r for r in excel("BCropTradingCfg")}
    seed_by_tag = {t: seed_by_fruit[r["fruitidlist"][0]] for t, r in market.items()}
    schedule = []
    for r in excel("BMarketTimeCfg"):
        groups = [{"seeds": [seed_by_tag[t] for t in r[f"cropgroup{k}"].split(",")], "weight": r.get(f"weight{k}", 0)}
                  for k in (1, 2) if r.get(f"cropgroup{k}")]
        schedule.append({"from": r["marketopentime"], "to": r["marketendtime"], "groups": groups})
    tnum = {r["croptradingtype"].replace("CROP_MARKET_CONST_TYPE_", "").lower(): r.get("value", r.get("value2"))
            for r in excel("BCropTradingNumCfg")}

    # источники цветов для Радужных: всё живое с тегом 变异X (цветы, кусты, деревья, растения культур)
    seed_of = {}
    for e in cat.values():
        for p in e.get("grows") or []:
            seed_of.setdefault(p, e["id"])
    colors = {}
    for i, r in ids.items():
        tags = [MUT[t] for t in (r.get("tag_property") or "").split(",") if t in MUT]
        kind = SHOWTYPE.get(r.get("tag_showtype"))
        if not tags or not kind:
            continue
        if kind == "crop":
            fruit = next((f for s, p in plants.items() for pid, f in zip(p["fruitplantidlist"], p["fruitidlist"])
                          if pid == i), None)
            live = fruit in cat
            src = {"id": i, "kind": kind, "item": fruit, "seed": seed_by_fruit.get(fruit)}
        else:
            live = i in cat or i in seed_of
            harvest = (cat.get(i) or {}).get("harvest") or []
            src = {"id": i, "kind": kind, "item": harvest[0] if harvest else None, "seed": seed_of.get(i)}
        if not live:
            continue
        src["icon"] = next((x for x in (src["item"], i, src["seed"]) if x and icon_ok(x)), None)
        for t in tags:
            colors.setdefault(t, []).append({k: v for k, v in src.items() if v is not None})

    rate, steps = T.mutant_rate()
    group_of = {}
    for s in plants:
        fruit = plants[s]["fruitidlist"][1]
        tt = (ids.get(fruit, {}).get("tag_type") or "") + "," + (ids.get(fruit, {}).get("tag_showtype") or "")
        group_of[s] = next((v for k, v in GROUP.items() if k in tt), None)
    crops_m = {s: M.Crop(T, s, prices) for s in plants}
    by_class = {}
    for s in plants:
        by_class.setdefault(T.stages(s), []).append(s)

    def radiant_fn(cr):
        vs = M.mutant_variants(T, cr.seed, {})
        return rate, sum(p * prices.get(m["id"] - 1000, 0) for m, p in vs)

    crops, missing = [], []
    for s in sorted(plants, key=lambda x: (T.stages(x), x)):
        p, cr = plants[s], crops_m[s]
        shop = (cat.get(s) or {}).get("shop") or []
        tiers = {}
        for t, fid in cr.ids.items():
            tiers[t] = {"item": fid, "plant": cr.plant_of[fid], "sell": prices.get(fid, 0), "gm": gm_range.get(fid),
                        "multi": cr.multi[t]}
        own_colors = sorted({MUT[t] for t in (ids.get(tiers["normal"]["plant"], {}).get("tag_property") or "").split(",")
                             if t in MUT})
        radiant = []
        vs = dict((m["id"], pr) for m, pr in M.mutant_variants(T, s, {}))
        for m in sorted(T.mutants.get(s, []), key=lambda m: m["id"]):
            tpl = T.templates[m["templateid"]]
            tags = [MUT[x] for x in m["tagorlist"].split(",")]
            boosted = dict((mm["id"], pr) for mm, pr in M.mutant_variants(
                T, s, {x: 99 for x in m["tagorlist"].split(",")}))
            fid = m["id"] - 1000
            radiant.append({"item": fid, "plant": m["id"],
                            "kind": "material" if "变异材质" in (ids.get(m["id"], {}).get("tag_type") or "") else "color",
                            "colors": tags, "need": tpl["tagthreshold"], "range": tpl["searchrange"],
                            "weight": tpl["baseweight"], "boost": tpl["tagboostweight"],
                            "p_base": r4(vs[m["id"]]), "p_boost": r4(boosted[m["id"]]),
                            "own_boost": bool(set(tags) & set(own_colors)) and tpl["tagthreshold"] <= 8,
                            "sell": prices.get(fid, 0), "gm": gm_range.get(fid)})
        partner = next(x for x in by_class[T.stages(s)] if x != s)
        layout_res = {}
        for name, grid in LAYOUTS.items():
            pair = {"A": cr, "B": crops_m[partner]}
            res = {}
            for key, kw in (("none", {}), ("quality", {"fert": "quality"}), ("fast", {"fert": "fast"}),
                            ("yield", {"fert": "yield"}), ("one", {"regrow": "one"}), ("split", {"rank2": "split"}),
                            ("radiant", {"fert": "quality", "radiant": radiant_fn})):
                if key == "fast" and cr.stages == 1:
                    continue
                if key == "one" and cr.rounds == 1:
                    continue
                e = M.eval_layout(T, pair, grid, kw.get("fert"), 0, kw.get("rank2", "add"), kw.get("regrow", "full"),
                                  "beacon", kw.get("radiant"))
                res[key] = round(e["per_cell_day"], 2)
                if key == "none":
                    res["share"] = {k: r4(v) for k, v in e["share"].items()}
                    res["pest"] = r4(e["pest_per_stage"])
                    res["harvests"] = r4(e["harvests_per_cell_day"])
                elif kw.get("fert") and key != "radiant":
                    res[f"{key}_per_bag"] = round((e["per_cell_day"] - res["none"])
                                                  / e["bags_per_cell_day"], 2) if e["bags_per_cell_day"] else 0
            layout_res[name] = res
        odds = {}
        for nk, (same, diff) in NEIGH.items():
            for care in (None, "quality"):
                pr, q, kmax = M.tier_probs(T, s, same, diff, cr.stages, care)
                prk, _, _ = M.tier_probs(T, s, same, diff, cr.stages, care, king_ok=1.0)
                odds[f"{nk}_{care or 'none'}"] = {"same": same, "diff": diff, "p": {k: r4(v) for k, v in pr.items()},
                                                   "king_if_beacon": r4(prk["king"]), "qty": r4(q)}
        days, rounds = cr.cycle()
        fdays, _ = cr.cycle("fast")
        best = max((n for n in LAYOUTS if not n.startswith("beacon")), key=lambda n: layout_res[n]["none"])
        ins = T.insect[s]
        rec = {"seed": s, "en": (cat.get(s) or {}).get("en"), "group": group_of[s],
               "stages": cr.stages, "harvests": cr.rounds, "regrow_days": cr.regrow if cr.rounds > 1 else None,
               "cycle_days": days, "cycle_days_fast": fdays if fdays != days else None,
               "grow_plants": p["stageseedlingidlist"], "withered": p.get("witheredplantid"),
               "season": p.get("growingseason"),
               "seed_shop": [{"price": o["price"], "cur": o["cur"], "page": o.get("page")} for o in shop],
               "seed_get": (cat.get(s) or {}).get("get"), "unlock_level": seed_level.get(s),
               "market": next((t for t, x in seed_by_tag.items() if x == s), None) is not None,
               "tiers": tiers, "own_colors": own_colors, "radiant": radiant,
               "pest_bars": [[a, r4(b / 10000)] for a, b in ins],
               "odds": odds, "layouts": layout_res, "best_layout": best,
               "profit_day": {"best": layout_res[best]["none"], "best_fast": layout_res[best].get("fast"),
                              "best_quality": layout_res[best]["quality"], "mono": layout_res["mono"]["none"]}}
        crops.append(rec)
        need = [s] + [t["item"] for t in tiers.values()] + [x["item"] for x in radiant]
        missing += [i for i in need if not icon_ok(i)]

    ferts = []
    for r in excel("BFertilizerTypeCfg"):
        lv = next((L["level"] for L in levels if r["id"] in L["unlock"].get("fertilizers", [])), None)
        ferts.append({"id": r["id"], "key": FERT_KEY[r["id"]], "effect": r["effecttype"].lower(), "sell": prices.get(r["id"]),
                      "unlock_level": lv, "base_weight": r["baseoutputpermyriads"],
                      "extra_weight": r.get("extraoutputpermyriads", 0), "extra_if": r.get("extraoutputcondition")})
    P = T.pts
    out = {
        "meta": {"version": vkey(), "model": "crop_model.py: rank2=add, regrow=full, king=beacon (research/crops/REPORT.md)",
                 "schema": {
                     "crops[].tiers": "small/normal/alien(Strange)/giant(Plump)/king(Dreamcrown): item, plant, sell, gm [min,max], multi (может дать 1–3 плода)",
                     "crops[].radiant": "Радужные (ур. 13): item, plant, kind color|material, colors (любой из), need (соседей с цветом в радиусе range), weight/boost, p_base/p_boost — доля среди Радужных без помощников / при помощниках только этого варианта, own_boost — свои зрелые растения дают этот цвет",
                     "crops[].odds": "шансы грейдов за сбор при соседях своих/чужих (same/diff), полив каждый день; king_if_beacon — шанс Сказочной, если в квадрате 2×2 есть созревшие Наливная и Удивительная того же вида",
                     "crops[].layouts": "Dough на грядку в день (базовая цена, семена −2) по раскладкам layouts: none — без удобрения, quality/fast/yield — с удобрением на каждом сборе (fast — на посадке), *_per_bag — прибавка на мешок (продать мешок = 10), one — если 2-й/3-й сбор оценивается по одной стадии, split — другая модель весов, radiant — ур. 13 + QualityPro",
                     "layouts": "схемы: A — культура, B — другая той же группы роста, p/s — неубранные Наливная/Удивительная A («маяки»)",
                     "colors": "кто даёт тег цвета 变异X: id сущности, kind flower|bush|tree|crop, item (плод/цветок), seed, icon",
                 }},
        "rules": {
            "points": P, "rank_bars_1stage": T.rank[30212], "rank_bars_2stage": T.rank[30213],
            "qty_bars_1stage": T.qty[30212], "qty_bars_2stage": T.qty[30213],
            "giant_base_weight": plants[30212].get("giantbaseweight", 1),
            "king_rule": {"square": 2, "need": ["alien", "giant"], "grade_id": 22},
            "radiant_rate": round(rate, 4), "radiant_steps": steps, "radiant_level": 13,
            "templates": {str(k): {"base": t["baseweight"], "boost": t["tagboostweight"], "need": t["tagthreshold"],
                                   "range": t["searchrange"]} for k, t in T.templates.items()},
            "nine_box_insect_limit": T.const["nineboxinsectlimit"], "pest": 44083,
            "plots": {"base": T.const["mainlandmaxcropnum"], "plus": sorted(plus)[0] if plus else 0, "luca_levels": luca},
            "scarecrow_plots": 30,
            "market": {"sell_limit": next(iter(market.values()))["selllimit"],
                       "friend_sell_limit": next(iter(market.values()))["friendselllimit"],
                       "total_limit": excel("BCropTradingLimitCfg")[0]["sellnumberlimit"],
                       "off_week_discount": tnum.get("non_up_price_discount"),
                       "price_reset": tnum.get("daily_price_reset_time"), "schedule": schedule},
        },
        "levels": levels, "fertilizers": ferts, "colors": colors,
        "layouts": {k: v for k, v in LAYOUTS.items()},
        "crops": crops,
    }
    if len(crops) < 10 or not all(c["radiant"] for c in crops):
        sys.exit(f"build_crops: подозрительно мало культур ({len(crops)})")
    if missing:
        sys.exit(f"build_crops: нет иконок {sorted(set(missing))[:12]}")
    dump(OUT / "crops.json", out, indent=None, separators=(",", ":"))
    best = max(crops, key=lambda c: c["profit_day"]["best_fast"] or c["profit_day"]["best"])
    print(f"crops: {len(crops)} культур, {sum(len(c['radiant']) for c in crops)} Радужных, источников цвета "
          f"{sum(len(v) for v in colors.values())}, лучший доход {best['en']} {best['profit_day']}")


if __name__ == "__main__":
    main()
