"""build/compost/compost.json from the Petit Planet client datamine (vendor/CozyGameData, read-only).

Model and findings: research notes (N=Vigor→QualityPro, P=Growth→FastGro, K=Yield→YieldBoost; index = BItemCfg.rank).
"""
import json
from collections import Counter

from common import EXCEL as EX, VENDOR as SRC, out_dir

OUT = out_dir("compost") / "compost.json"


def load(name):
    return json.loads((EX / f"{name}.json").read_text())


en = json.loads((SRC / "TextMap/TextMapEN.json").read_text())
ru = json.loads((SRC / "TextMap/TextMapRU.json").read_text())
npk_rows, score_rows = load("BFertilizerNPKCfg"), load("BFertilizerNumScoreCfg")
map_rows, time_rows, type_rows = load("BFertilizerNumScoreMapCfg"), load("BFertilizerTimeCfg"), load("BFertilizerTypeCfg")
ids = {r["id"]: r for r in load("BIdCfg")}
items = {r["id"]: r for r in load("BItemCfg")}
types = {}
for r in load("BTypeCfg"):
    types.setdefault(r["type"], r)
crop_plants = load("BCropPlantCfg")
rights = load("BCropPlantRightsCfg")

TAG_EN = {"鱼": "fish", "昆虫": "insect", "赶海生物": "shore creature", "草": "grass", "灌木": "shrub", "树": "tree",
          "蘑菇": "mushroom", "水果食品": "fruit (food)", "作物果实": "crop produce", "枯萎苗": "withered seedling",
          "神秘菜肴": "mysterious dish", "沙滩生物": "beach find", "花": "flower", "木材": "wood", "矿产": "ore",
          "树胶": "tree sap"}
BARS = {"N": {"bar_cn": "健壮值", "bar_en": "Vigor", "fertilizer": "QualityPro", "fertilizer_id": 20081},
        "P": {"bar_cn": "发育值", "bar_en": "Growth (a.k.a. Maturity)", "fertilizer": "FastGro", "fertilizer_id": 20082},
        "K": {"bar_cn": "生长值", "bar_en": "Yield", "fertilizer": "YieldBoost", "fertilizer_id": 20080}}

crop_fruits = {f for p in crop_plants for f in p.get("fruitidlist", [])}
withered = {p["witheredplantid"] for p in crop_plants if p.get("witheredplantid")}
DERIVED_BY_TYPE = {7: "鱼", 50: "鱼", 57: "鱼", 66: "昆虫", 26: "赶海生物"}  # BArchiveTypeCfg contenttag/contenttype


def tags_of(i):
    r = ids.get(i, {})
    t = set()
    for f in ("tag_type", "tag_showtype", "tag_ingredients"):
        t |= {x for x in str(r.get(f) or "").split(",") if x}
    ty = types.get(r.get("type"), {})
    if ty.get("typetag"):
        t.add(ty["typetag"])
    if r.get("type") in DERIVED_BY_TYPE:
        t.add(DERIVED_BY_TYPE[r["type"]])
    if i in crop_fruits:
        t.add("作物果实")
    if i in withered:
        t.add("枯萎苗")
    return t


def cat_values(tag):
    v = {"N": [0] * 5, "P": [0] * 5, "K": [0] * 5}
    for row in npk_rows:
        if tag in row["matchparamlist"].split(","):
            for k, f in (("N", "rankednvaluelist"), ("P", "rankedpvaluelist"), ("K", "rankedkvaluelist")):
                if f in row:
                    v[k] = row[f]
    return v


score_by_tag = {r["tagname"]: r["rankscorelist"] for r in score_rows}
categories = {}
for tag in score_by_tag:
    v = cat_values(tag)
    bar = [k for k in "NPK" if any(v[k])]
    categories[tag] = {"en": TAG_EN.get(tag, tag), **{k.lower(): v[k] for k in "NPK"}, "score": score_by_tag[tag],
                       "bar": bar[0] if len(bar) == 1 else "all"}

out_items, conflicts = [], []
for i, it in items.items():
    if not it.get("bagtype") or i not in ids:
        continue
    tg = [t for t in tags_of(i) if t in score_by_tag]
    if not tg:
        continue
    name = en.get(str(ids[i].get("textid_name")))
    if not name:
        continue
    if len(tg) > 1:
        conflicts.append({"id": i, "name": name, "tags": tg})
    tag = sorted(tg, key=lambda t: [r["tagname"] for r in score_rows].index(t))[0]  # NumScore row order
    rank = it.get("rank", 0)
    c = categories[tag]
    nv = {k: sum(cat_values(t)[k][rank] for t in tg) for k in "NPK"}  # NPK rows are summed over all matching tags (assumption)
    out_items.append({"id": i, "name": name, "name_ru": ru.get(str(ids[i].get("textid_name"))), "tag": tag,
                      "category": c["en"], "rank": rank, "n": nv["N"], "p": nv["P"], "k": nv["K"],
                      "score": c["score"][rank], "type": ids[i].get("type")})

tiers = {}
for lv in sorted({r["plantlevel"] for r in map_rows}):
    bars = sorted(((r.get("scorebar", 0), r["numrange"]) for r in map_rows if r["plantlevel"] == lv))
    times = sorted((r["nummax"], r["time"]) for r in time_rows if r["plantlevel"] == lv)
    tiers[lv] = {"cap": max(b[1][1] for b in bars), "score_to_bags": [{"score_min": s, "bags": n} for s, n in bars],
                 "time": [{"num_max": n, "minutes": t} for n, t in times]}

unlocks = []
for r in rights:
    lv = r["id"] // 100
    e = {"rights_id": r["id"], "reached_plantlevel": lv + 1, "kind": r["rightstext"]}
    if r.get("contentidlist"):
        e["ids"] = [int(x) for x in r["contentidlist"].split(",")]
        e["names"] = [en.get(str(ids.get(x, {}).get("textid_name"))) for x in e["ids"]]
    for k in ("contentparam", "contenttaglist"):
        if r.get(k):
            e[k] = r[k]
    unlocks.append(e)

ver = json.loads((SRC / "version.json").read_text())
data = {
    "source": {"repo": "vendor/CozyGameData", "build": ver["build"], "dataRevision": ver["dataRevision"],
               "tables": ["BFertilizerNPKCfg", "BFertilizerNumScoreCfg", "BFertilizerNumScoreMapCfg",
                          "BFertilizerTimeCfg", "BFertilizerTypeCfg", "BItemCfg.rank", "BIdCfg tags",
                          "BTypeCfg", "BCropPlantCfg", "BCropPlantRightsCfg", "TextMapEN/RU"]},
    "bars": BARS,
    "rank_index": "list index = BItemCfg.rank (missing = 0). Crops: Stunted 0, Regular 1, Strange/Plump 2, "
                  "Dreamcrown/Radiant 3. Creatures: 0, 2, 3 (no rank 1). Index 4 is used by no compostable item.",
    "categories": categories,
    "fertilizer_types": type_rows,
    "type_roll": "weights (per-myriad): YieldBoost 5000; QualityPro 2500 (+2000 if N>=8 and K>=2); FastGro 2500 "
                 "(+2000 if P>=6 and K>=2). extraoutputpriority 3>2>1 - assumed only the highest-priority met bonus applies.",
    "tiers_by_plantlevel": tiers,
    "unlocks": unlocks,
    "items": sorted(out_items, key=lambda x: (x["tag"], x["rank"], x["name"])),
    "multi_tag_items": conflicts,
}
OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1))
print(len(out_items), "items;", Counter(x["category"] for x in out_items))
print("multi-tag:", len(conflicts), conflicts[:15])
