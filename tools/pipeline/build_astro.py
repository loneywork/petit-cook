"""build/astro/astro.json: Астровояж (Starsea Voyage) — зоны, островки, что где водится и с каким шансом.

Входы: датамайн BStellarSeaLayerCfg (зоны = слои Звёздного моря), BStellarSeaStarCfg (островки), BStellarSeaZoneCfg
(тег точки спавна → пул по качеству островка), BRandomPoolCfg (пулы существ, кустов цветов, семян), BDropStone2Cfg
(руда), BStarIslandIconCfg (тип островка), BHabitatCfg + BinOutput Tracker/trackercfg.json (условия пулов),
BItemCfg.sourceid (сюрприз-боксы зон и прочие источники Астровояжа); build/catalog/catalog.json (живые предметы, иконки).
Разбор механики и что выведено, а что точно — research/astro/REPORT.md. Имена — по id/ключу в data/game/i18n
(n — предметы, astro — зоны, островки, типы, среды обитания, термины; хэши в astro.json["strings"]).
"""
import json
import re
import subprocess
from collections import defaultdict

from common import BUILD, VENDOR, dump, excel, load, out_dir, textmap, vkey

OUT = out_dir("astro")
TRACKER_FILE = "BinOutput/Json/Tracker/trackercfg.json"
# тег точки спавна (без префикса галактики 禾夏/塔法) → категория
CATS = {"河鱼": "river", "海鱼": "sea", "昆虫": "insect", "赶海生物": "shore"}
FLOWER_TAGS = {"小丽花", "紫罗兰", "风铃草", "冰凌花", "美人蕉", "大花马齿苋", "百子莲"}
ORE_TAGS = {"矿石": "ore", "1品矿石": "ore_rich"}
GALAXY = {"禾夏": 1, "塔法": 2}
NIGHT = "黑夜"
# источники BSourceCfg, относящиеся к Астровояжу: id → зона (номер слоя) или None (любая зона)
SOURCES = {249: 1, 250: 3, 251: 2, 162: None, 189: None, 260: None}   # 187 «Астральный призыв» — гача Чудесариума, не исследование
TERMS = {"voyage": 1704856979, "starsea": 4039613267, "islet": 154047077, "specialty": 1078178114,
         "day": 1465495774, "night": 3896592602, "season_gate": 444358201, "season_gate_tip": 1506286628,
         "anchor_tip": 3251436076, "rare_islet": 1320353853, "common_islets": 3378475137, "starsea_map": 3923953620}


def pct(w, tot):
    return round(100 * w / tot, 1) if tot else 0


def trackers():
    p = VENDOR / TRACKER_FILE
    if p.exists():
        return load(p)
    out = subprocess.run(["git", "-C", str(VENDOR), "show", f"HEAD:{TRACKER_FILE}"], capture_output=True, check=True)
    return json.loads(out.stdout)


def main():
    EN = textmap("EN")
    cat = {}
    for e in load(BUILD / "catalog/catalog.json")["items"]:
        for i in [e["id"]] + e.get("ids", []):
            cat.setdefault(i, e)
    pools = defaultdict(list)
    for r in excel("BRandomPoolCfg"):
        pools[r["id"]].append(r)
    stars = {s["id"]: s for s in excel("BStellarSeaStarCfg")}
    styles = {r["styleid"]: r for r in excel("BStarIslandIconCfg")}
    habitats = {r["id"]: r for r in excel("BHabitatCfg")}
    tr = trackers()
    names = {r["id"]: r.get("textid_name") for r in excel("BIdCfg")}
    strings = {f"t.{k}": str(v) for k, v in TERMS.items()}
    strings.update({f"t.{k}": str(names[i]) for k, i in (("anchor", 30200), ("wandering_star", 200000))})
    dropped, notes = set(), []

    def keep(i):
        if i in cat:
            return True
        dropped.add(i)
        return False

    def cond(r):
        t = r.get("requiredglobaltrackerid")
        if not t:
            return None
        cj = json.loads(tr[str(t)]["conditionjson"])
        if "habitatRestored" in cj:
            h = cj["habitatRestored"]["habitatId"]
            strings[f"hab.{h}"] = str(habitats[h]["textid_name"])
            return {"habitat": h}
        notes.append(f"условие трекера {t} не разобрано: {cj}")
        return {"tracker": t}

    # пулы зоны: zoneid → качество → тег → id пула
    zone_rows = defaultdict(dict)
    for z in excel("BStellarSeaZoneCfg"):
        zone_rows[z["zoneid"]][z.get("starquality", 0)] = dict(p.split(":") for p in z["tagtorandompoollist"].split(","))

    def pool_for(zid, q, tag):
        qs = zone_rows[zid]
        q = max(k for k in qs if k <= q) if any(k <= q for k in qs) else min(qs)
        return int(qs[q][tag]) if tag in qs[q] else None

    stone = defaultdict(list)
    for r in excel("BDropStone2Cfg"):
        stone[r["id"]].append(r)

    def ore_drops(entity):
        rows = stone.get(entity) or []
        pid = next((r["randompoolid"] for r in rows if r.get("randompoolid")), None)
        items = pools.get(pid, [])
        tot = sum(x["weight"] for x in items)
        return {"hits": rows[0].get("stonedroptimes") if rows else None,
                "drops": [{"id": x["configid"], "p": pct(x["weight"], tot)} for x in items if keep(x["configid"])]}

    zones, islands, index = [], {}, defaultdict(list)
    for L in excel("BStellarSeaLayerCfg"):
        lid = L["id"]
        en = EN.get(str(L["textid_name"]), "")
        code = (re.search(r"\b([A-Z]\d{2,3})\b", en) or [None, None])[1]
        zid = 300 if L.get("seasonid") else 1   # зоны 1/100/200 одинаковы; 300 — пулы Снежного сезона (см. REPORT.md)
        strings[f"z.{lid}"] = str(L["textid_name"])
        qmax = max(zone_rows[zid])
        zone = {"id": lid, "code": code, "galaxy": L["galaxyid"], "entry": bool(L.get("isentry")),
                "season": L.get("seasonid"), "pool_zone": zid, "islands": L["staridlist"], "qualities": qmax + 1}
        if L.get("seasonid"):
            zone["unlock"] = "season_gate_tip"
        zones.append(zone)
        # пулы существ зоны по категориям и галактике: (галактика, кат., время) → качество → [(id, %, условие)]
        zp = {}
        for tag in zone_rows[zid][0]:
            m = re.match(r"^(禾夏|塔法)(.+?)(黑夜)?$", tag)
            if not m or m.group(2) not in CATS:
                continue
            key = (GALAXY[m.group(1)], CATS[m.group(2)], "n" if m.group(3) else "d")
            zp[key] = []
            for q in range(qmax + 1):
                rows = pools[pool_for(zid, q, tag)]
                tot = sum(r["weight"] for r in rows)
                zp[key].append({r["configid"]: (pct(r["weight"], tot), cond(r)) for r in rows})
        flower = {}   # вид (тег) → [id куста по качеству]
        for tag in zone_rows[zid][0]:
            sp = re.sub(r"^(禾夏|塔法|S1赛季)", "", tag)
            if sp in FLOWER_TAGS:
                flower[tag] = [pools[pool_for(zid, q, tag)][0]["configid"] for q in range(qmax + 1)]
        ores = {}
        for tag, k in ORE_TAGS.items():
            rows = pools[pool_for(zid, 0, tag)]
            tot = sum(r["weight"] for r in rows)
            ores[k] = [{"rock": r["configid"], "p": pct(r["weight"], tot), **ore_drops(r["configid"])} for r in rows]
            for r in rows:
                strings[f"rock.{r['configid']}"] = str(names[r["configid"]])
        zone["ore"] = ores

        for sid in L["staridlist"]:
            s = stars[sid]
            gal = GALAXY.get(s["typetag"], L["galaxyid"])
            bio = [int(x) for x in (s.get("displaybiologyicon") or "").split(",") if x]
            spec = [int(x) for x in (s.get("displayspecialtyicon") or "").split(",") if x]
            strings[f"i.{sid}"] = str(s["textid_name"])
            style = s.get("radartrackingtypeid")
            if style in styles:
                strings[f"st.{style}"] = str(styles[style]["textid_style"])
            qw = [s.get(f"quality{q}weight") or 0 for q in range(4)]
            isl = {"id": sid, "zone": lid, "galaxy": gal, "style": style, "tag": s.get("scenetag"),
                   "quality": qw[:max(i for i, w in enumerate(qw) if w) + 1], "pity": s.get("quality2pitycount"),
                   "cats": [], "preview": [], "flowers": [], "ore": False, "specialty": [], "seeds": []}
            ct = json.loads(s.get("activeconditiontree") or "{}")
            for node in (ct.get("childList") or {}).get("nodeList", []):
                leaf = node.get("leaf") or {}
                if "stellarSeaVisitDifferentStarCount" in leaf:
                    isl["unlock"] = {"visits": leaf["thresh"]}
                elif leaf:
                    notes.append(f"островок {sid}: условие открытия не разобрано: {leaf}")
            # категории — те, чьи пулы покрывают превью существ островка (превью = объединение пулов категорий)
            shown = set(bio)
            for (g, c, t), byq in zp.items():
                if g != gal:
                    continue
                ids = {i for q in byq for i in q}
                if ids & shown and c not in isl["cats"]:
                    isl["cats"].append(c)
            union = {i for (g, c, t), byq in zp.items() if g == gal and c in isl["cats"] for q in byq for i in q}
            if shown - union:
                notes.append(f"островок {sid}: в превью есть существа вне пулов зоны: {sorted(shown - union)}")
            isl["preview"] = [i for i in bio if keep(i)]   # превью игры — заметные существа, обычные в нём не показаны
            for (g, c, t), byq in zp.items():
                if g != gal or c not in isl["cats"]:
                    continue
                for i in sorted({i for q in byq for i in q}):
                    if not keep(i):
                        continue
                    ch = [q.get(i, (0, None))[0] for q in byq]
                    cnd = next((q[i][1] for q in byq if i in q and q[i][1]), None)
                    index[i].append({"z": lid, "i": sid, "how": c, "t": t, "p": ch, **({"if": cnd} if cnd else {})})
            # цветы: вид островка — по цветам-диковинкам в превью; куст по качеству островка
            for tag, bushes in flower.items():
                harvest = {h for b in bushes for h in (cat.get(b, {}).get("harvest") or [])}
                if harvest & set(spec) and (tag.startswith(s["typetag"]) or tag.startswith("S1") or s["typetag"] == "共用"):
                    isl["flowers"].append(bushes)
                    byq = defaultdict(list)
                    for q, b in enumerate(bushes):
                        for i in [b] + (cat.get(b, {}).get("harvest") or []):
                            byq[i].append(q)
                    for i, qs in byq.items():
                        if keep(i):
                            index[i].append({"z": lid, "i": sid, "how": "flower", "q": sorted(set(qs))})
            ore_ids = {d["id"] for v in ores.values() for r in v for d in r["drops"]}
            if ore_ids & set(spec):
                isl["ore"] = True
                for k, rocks in ores.items():
                    for r in rocks:
                        for d in r["drops"]:
                            index[d["id"]].append({"z": lid, "i": sid, "how": k, "rock": r["rock"], "p": d["p"]})
            flowers_shown = {h for bs in isl["flowers"] for b in bs for h in (cat.get(b, {}).get("harvest") or [])}
            isl["specialty"] = [i for i in spec if i not in ore_ids and i not in flowers_shown and keep(i)]
            for i in isl["specialty"]:
                index[i].append({"z": lid, "i": sid, "how": "specialty"})
            islands[sid] = isl

    # семена с островков-диковинок (пулы 716xxxx/726xxxx, по островку не привязаны в таблицах — по содержимому)
    for pid in sorted(p for p in pools if 7160000 <= p < 7170000 or 7260000 <= p < 7270000):
        if pid % 10:
            continue
        variants = [pools[pid + q] for q in range(4) if pid + q in pools]
        seed = next(r["configid"] for r in variants[0] if r["configid"] != 30031)
        se = cat.get(seed, {})
        chain = set(se.get("grows") or []) | set(se.get("harvest") or [])
        for g in list(chain):
            chain.update(cat.get(g, {}).get("harvest") or [])
        hit = [isl for isl in islands.values() if chain & set(isl["specialty"])]
        if not hit:
            notes.append(f"пул семян {pid} ({seed}) не привязан к островку")
        box = [[{"id": r["configid"], "n": r["num"], "p": r.get("weight")} for r in v if keep(r["configid"])] for v in variants]
        for isl in hit:
            isl["seeds"] = box
            for q, v in enumerate(box):
                for d in v:
                    if d["id"] != 30031:
                        index[d["id"]].append({"z": isl["zone"], "i": isl["id"], "how": "seedbox", "q": q, "n": d["n"]})

    # прочие источники Астровояжа (BItemCfg.sourceid): сюрприз-боксы зон, исследование островков, игры с соседями…
    src_items = defaultdict(list)
    for it in excel("BItemCfg"):
        for sid in it.get("sourceid") or []:
            if sid in SOURCES and keep(it["id"]):
                src_items[sid].append(it["id"])
    sources = []
    for sid, z in SOURCES.items():
        sources.append({"src": sid, "z": z, "items": sorted(set(src_items[sid]))})
        for i in set(src_items[sid]):
            index[i].append({"z": z, "how": "src", "src": sid})

    # проверка: существа ночного пула, у которых в игре время «День» (условия BItemCfg на островках не действуют?)
    day_h, night_h = str(TERMS["day"]), str(TERMS["night"])
    mism = sorted({i for i, ws in index.items() for w in ws if w.get("t") == "n" and (cat[i].get("where") or {}).get("time") == day_h}
                  | {i for i, ws in index.items() for w in ws if w.get("t") == "d" and (cat[i].get("where") or {}).get("time") == night_h})
    if mism:
        notes.append(f"существа в пуле другого времени суток, чем в BItemCfg: {mism}")

    items = {}
    for i, raw in sorted(index.items()):
        ws, pos = [], {}
        for w in raw:   # одинаковые условия на разных островках зоны — одна запись со списком островков
            k = json.dumps({a: b for a, b in w.items() if a != "i"}, sort_keys=True)
            if k not in pos:
                pos[k] = len(ws)
                ws.append({**{a: b for a, b in w.items() if a != "i"}, **({"i": []} if "i" in w else {})})
            if "i" in w and w["i"] not in ws[pos[k]]["i"]:
                ws[pos[k]]["i"].append(w["i"])
        e = cat[i]
        items[str(i)] = {"kind": e["kind"], "icon": e.get("icon"), "rank": e.get("rank"),
                         "excl": (e.get("where") or {}).get("region") in {"983101462", "4049938661", "2238848603", "1078178114"},
                         "w": ws}
    no_icon = sorted(i for i, v in items.items() if not v["icon"])
    data = {"meta": {"version": vkey(), "zones": len(zones), "islands": len(islands), "items": len(items),
                     "schema": {
                         "zones": "id слоя Звёздного моря; code — H83/T31/H84; season — id сезона (BThemeSeasonCfg); "
                                  "qualities — сколько качеств островка (0 — обычный … 2/3 — редкий); ore — руда зоны: "
                                  "rock — камень (BEntityCfg), p — доля камня среди точек, drops — шанс предмета за удар",
                         "islands": "style — тип (st.<id> в i18n astro); quality — веса качеств 0..N (из 100); pity — "
                                    "гарант качества 2 на N-й посадке; cats — river/sea/insect/shore (существа — пулы этих категорий, см. items); preview — превью игры; "
                                    "flowers — [кусты по качеству] на вид; specialty — диковинки (культуры, деревья, кусты); "
                                    "seeds — сундучок семян по качеству [{id, n, p}]; unlock.visits — открывается после N разных островков",
                         "items": "id → {kind, icon, rank, excl — диковинка только Астровояжа, w: [где]}; w: z — зона, i — [островки], "
                                  "how — river/sea/insect/shore (t — d день/n ночь, p — % по качеству островка, if.habitat — "
                                  "нужна восстановленная среда), flower (q — [качества островка]), ore/ore_rich (rock, p — % за удар), "
                                  "specialty, seedbox (q, n), src (src — BSourceCfg, z: null — любая зона)",
                         "strings": "ключ → хэш TextMap (секция astro в data/game/i18n)"}},
            "zones": zones, "islands": islands, "sources": sources, "items": items, "strings": strings}
    dump(OUT / "astro.json", data, indent=None, separators=(",", ":"))
    dump(OUT / "notes.json", {"notes": notes, "dropped_not_in_catalog": sorted(dropped), "no_icon": no_icon})
    print(f"astro: {len(zones)} зон, {len(islands)} островков, {len(items)} предметов "
          f"(без иконки {len(no_icon)}, вне каталога {len(dropped)}), заметок {len(notes)}")


if __name__ == "__main__":
    main()
