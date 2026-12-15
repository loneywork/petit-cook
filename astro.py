"""Вкладка «Астровояж»: data/game/astro.json на языке интерфейса (зоны, островки, что где и с каким шансом).
Механика и что в данных выведено — research/astro/REPORT.md, сборка — tools/pipeline/build_astro.py."""
import json
from pathlib import Path

import i18n

ROOT = Path(__file__).parent
A = json.loads((ROOT / "data" / "game" / "astro.json").read_text(encoding="utf-8"))
GALAXY = {1: "2171541304", 2: "763139459"}   # хэши TextMap «Хэся», «Тафис» (секция w)
CAT_STYLE = {"river": 2, "sea": 1, "insect": 5, "shore": 4, "ore": 6, "crop": 7}   # официальные названия типов островков
_CACHE = {}
_CID = None


def catalog_ids():
    """id предмета Астровояжа → id записи каталога (в каталоге одинаковые предметы слиты, см. catalog.json ids)."""
    global _CID
    if _CID is None:
        cat = json.loads((ROOT / "data" / "game" / "catalog.json").read_text(encoding="utf-8"))["items"]
        by = {}
        for x in cat:
            for i in [x["id"]] + x.get("ids", []):
                by.setdefault(i, x["id"])
        _CID = {int(i): by[int(i)] for i in A["items"] if int(i) in by}
    return _CID


def cap(s):
    return s[:1].upper() + s[1:] if s else s


def data(lang):
    if lang in _CACHE:
        return _CACHE[lang]
    a = lambda k: i18n.g(lang, "astro", k) or i18n.g("en", "astro", k)  # noqa: E731
    n = lambda i: i18n.name_id(lang, i) or i18n.name_id("en", i) or str(i)  # noqa: E731
    cid = catalog_ids()
    zones = [{"id": z["id"], "code": z["code"], "name": a(f"z.{z['id']}"), "galaxy": i18n.g(lang, "w", GALAXY[z["galaxy"]]),
              "season": bool(z.get("season")), "entry": z["entry"], "islands": z["islands"], "levels": z["qualities"],
              "unlock": a("t." + z["unlock"]) if z.get("unlock") else None, "ore": z["ore"]}
             for z in sorted(A["zones"], key=lambda z: (bool(z.get("season")), z["galaxy"]))]
    islands = {}
    for k, s in A["islands"].items():
        islands[k] = {"id": s["id"], "zone": s["zone"], "name": a(f"i.{k}"), "cats": s["cats"] + (["ore"] if s["ore"] else []),
                      "q": s["quality"], "pity": s.get("pity"), "visits": (s.get("unlock") or {}).get("visits"),
                      "preview": s["preview"], "flowers": s["flowers"], "specialty": s["specialty"], "seeds": s["seeds"]}
    items = []
    for k, x in A["items"].items():
        i = int(k)
        items.append({"id": i, "name": n(i), "en": i18n.g("en", "n", i) or "", "icon": x["icon"], "kind": x["kind"],
                      "rank": x.get("rank") or 0, "excl": x["excl"], "w": x["w"], "cat": cid.get(i)})
    used = lambda pre: sorted({int(k.split(".")[1]) for k in A["strings"] if k.startswith(pre)})  # noqa: E731
    out = {"ver": A["meta"]["version"].replace("-", "")[-12:], "zones": zones, "islands": islands, "items": items,
           "cats": {c: cap(a(f"st.{s}")) for c, s in CAT_STYLE.items()},
           "hab": {h: a(f"hab.{h}") for h in used("hab.")}, "rock": {r: a(f"rock.{r}") for r in used("rock.")},
           "src": {s["src"]: i18n.g(lang, "src", s["src"]) for s in A["sources"]},
           "kinds": {k: i18n.t(lang, "kind." + k) for k in sorted({x["kind"] for x in items})},
           "ranks": {r: i18n.rank(lang, r) for r in sorted({x["rank"] for x in items})},
           "extra": {d["id"]: n(d["id"]) for s in A["islands"].values() for box in s["seeds"] for d in box if d["id"] not in cid},
           "terms": {k: a("t." + k) for k in ("voyage", "islet", "anchor", "wandering_star", "day", "night", "specialty")}}
    if len(_CACHE) >= 3:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[lang] = json.dumps(out, ensure_ascii=False, separators=(",", ":")).encode()
    return _CACHE[lang]
