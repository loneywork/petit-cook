"""build/datamine/{tags,recipes_diy}.json из датамайна CozyGameData (часть research/datamine/scripts/build_cozygamedata.py).

tags.json        — дерево тегов (в т.ч. «食材_*» для готовки) с игровыми названиями en/ru/zh
recipes_diy.json — рецепты верстака BRecipeCfg: результат и материалы с количеством
"""
import json

from common import BINOUT, dump, excel, out_dir, textmap

OUT = out_dir("datamine")
LANGS = {"en": "EN", "ru": "RU", "zh": "CHS"}
TM = {lang: textmap(code) for lang, code in LANGS.items()}


def java_hash(key):
    h = 0
    for b in key.encode("utf-8"):
        h = (h * 31 + b) & 0xFFFFFFFF
    return h


def text(h):
    if not h:
        return None
    if isinstance(h, list):
        h = next((x for x in h if x), 0)
    out = {lang: tm.get(str(h)) for lang, tm in TM.items()}
    return out if any(out.values()) else None


def text_key(key):
    return text(java_hash(key)) if key else None


tree = json.loads((BINOUT / "NewTag/TagStructure_EntityTag.json").read_text(encoding="utf-8"))["AllNodes"]
ui = next(iter(json.loads((BINOUT / "NewTag/Data/EntityTag/TagUIData.json").read_text(encoding="utf-8")).values()))


def tag_label(node):
    u = ui.get(str(node["TagId"])) or {}
    enum = node["EnumName"]
    keys = [((u.get("nameInGame") or {}).get("textId") or "").strip(), f"TagDisplayName_{enum}",
            f"TagDisplayName_{enum.split('_', 1)[-1]}"]
    return next((t for t in map(text_key, keys) if t), None)


tags_out = {}
for n in tree.values():
    tags_out[n["TagName"]] = {
        "id": n["TagId"], "enum": n["EnumName"], "name": tag_label(n),
        "parent": tree[str(n["ParentId"])]["TagName"] if str(n["ParentId"]) in tree else None,
        "children": [tree[str(c)]["TagName"] for c in n["Children"] if str(c) in tree],
        "virtual": n["IsVirtual"],
    }

ids = {}
for r in excel("BIdCfg"):
    ids[r["id"]] = r
diy = []
for r in excel("BRecipeCfg"):
    mats = [{"item": r[f"itemid{i}"], "qty": r.get(f"itemnum{i}"), "name": text((ids.get(r[f"itemid{i}"]) or {}).get("textid_name"))}
            for i in range(1, 6) if r.get(f"itemid{i}")]
    diy.append({"id": r["id"], "output": r["itemid"], "name": text((ids.get(r["itemid"]) or {}).get("textid_name")), "materials": mats})

dump(OUT / "tags.json", tags_out)
dump(OUT / "recipes_diy.json", diy)
print("tags", len(tags_out), "diy recipes", len(diy))
