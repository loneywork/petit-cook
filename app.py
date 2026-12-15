"""Веб-интерфейс petit-helper: http://127.0.0.1:8765 — вставка скриншотов через Ctrl+V."""
import base64
import gzip
import hashlib
import json
import os
import threading
import time
import traceback
import re
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

import astro
import compost
import crops
import flowers
import gifts
import planner
import i18n
import petit_cook as pc
from recognize import SEEDLING, IconDB, detect_tab, find_square_cells

HOST, PORT = "127.0.0.1", 8765
ROOT = Path(__file__).parent
IDLE_EXIT = 12 * 3600  # открытая страница пингует /ping раз в минуту, так что сервер живёт, пока она открыта
NONFOOD = "Не для готовки"  # ответ «не для готовки» из старых версий интерфейса (внутренний ключ)
QUALITY_NAME = {"Gray": "Common", "Green": "Uncommon", "Purple": "Rare", "Gold": "Stellar"}

DB = IconDB()
DB_LOCK = threading.Lock()
CLOTHING = json.loads((ROOT / "data" / "game" / "clothing.json").read_text(encoding="utf-8"))
_CLOTH_DB = None


def cloth_db():
    """База одежды строится при первой вкладке «Одежда» (~1 с)."""
    global _CLOTH_DB
    if _CLOTH_DB is None:
        _CLOTH_DB = IconDB(catalog="clothing")
    return _CLOTH_DB


_FLOWER_DB = None


def flower_db():
    """База цветочных растений (панель посадки) строится при первом скриншоте во вкладке «Цветы»."""
    global _FLOWER_DB
    if _FLOWER_DB is None:
        _FLOWER_DB = IconDB(catalog="flowers")
    return _FLOWER_DB


def cloth(name):
    return CLOTHING.get(name[6:]) if name.startswith("cloth:") else None
GAME_ICONS = ROOT / "data" / "game" / "icons"
last_request = time.time()
REPO_URL = "https://github.com/loneywork/petit-helper"
LATEST_URL = "https://raw.githubusercontent.com/loneywork/petit-helper/main/VERSION"
VERSION_RE = re.compile(r"\d{4}\.\d{2}\.\d{2}(-\d{4})?")
_latest = {"t": 0.0, "v": None}


def version_info(check):
    f = ROOT / "VERSION"
    local = f.read_text().strip() if f.is_file() else ""
    out = {"local": local, "url": REPO_URL, "git": (ROOT / ".git").is_dir()}
    if not check:
        return out
    if time.time() - _latest["t"] > 6 * 3600:
        try:
            req = urllib.request.Request(LATEST_URL, headers={"User-Agent": "petit-helper"})
            with urllib.request.urlopen(req, timeout=5) as r:
                v = r.read(64).decode("ascii", "replace").strip()
            _latest.update(t=time.time(), v=v if VERSION_RE.fullmatch(v) else None)
        except OSError:
            _latest["v"] = None
    out["latest"] = _latest["v"]
    out["newer"] = bool(_latest["v"] and local and _latest["v"] > local)
    return out


def thumb(im, x, y, r):
    h, w = im.shape[:2]
    s = int(r * 1.2)
    crop = im[max(0, y - s):min(h, y + s), max(0, x - s):min(w, x + s)]
    crop = cv2.resize(crop, (96, 96), interpolation=cv2.INTER_AREA)
    return "data:image/png;base64," + base64.b64encode(cv2.imencode(".png", crop)[1].tobytes()).decode()


def custom_icon(name):
    index = ROOT / "data" / "custom_icons" / "index.json"
    if index.exists():
        for fname, n in json.loads(index.read_text(encoding="utf-8")).items():
            if n == name:
                return ROOT / "data" / "custom_icons" / fname
    return None


def icon_path(name):
    if name == SEEDLING:
        return GAME_ICONS / f"{flowers.F['variants'][0]['seedling']}.png"
    if (c := cloth(name)) and c.get("icon"):
        return GAME_ICONS / c["icon"]
    v = pc.ITEMS.get(pc.canonical(name))
    if v and v.get("icon"):
        return GAME_ICONS / v["icon"]
    return custom_icon(name)


def item_info(name, lang="en"):
    if c := cloth(name):
        return {"name": name, "loc": i18n.name(lang, name), "food": False, "kind": "clothing", "quality": min(c["rank"], 3),
                "icon": bool(c.get("icon"))}
    if name == SEEDLING:
        return {"name": name, "loc": i18n.t(lang, "fl.seedling"), "food": False, "kind": "plant", "quality": 0, "icon": True}
    v = pc.ITEMS.get(name, {})
    loc = i18n.t(lang, "not_food") if name == NONFOOD else i18n.name(lang, name)
    return {"name": name, "loc": loc, "food": pc.is_food(name),
            "kind": v.get("kind", "other"), "quality": v.get("quality", 0), "icon": icon_path(name) is not None}


def png64(a):
    return base64.b64encode(cv2.imencode(".png", np.clip(a, 0, 255).astype(np.uint8))[1].tobytes()).decode()


def unpng64(s):
    return cv2.imdecode(np.frombuffer(base64.b64decode(s), np.uint8), cv2.IMREAD_COLOR).astype(np.float32)


def scan(body, lang="en"):
    im = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        return {"error": i18n.t(lang, "bad_image")}
    tab = detect_tab(im)
    if tab is None and (sq := find_square_cells(im)[0]):
        # «Объекты» или панель посадки: квадратные ячейки — их разбирает вкладка «Цветы»
        return {"tab": None, "cells": [], "squares": sq}
    with DB_LOCK:
        cells = pc.scan_image(im, cloth_db(), clothing=True) if tab == "clothing" else pc.scan_image(im, DB)
    # образец и миниатюра нужны только ячейкам «под вопросом» (ответ, /teach, /rematch) — уверенным не отдаём
    out = []
    for c in cells:
        c = {**c, "candidates": [item_info(n, lang) for n in c["candidates"]]}
        if c["sure"]:
            c.pop("patch")
        else:
            c.update(thumb=thumb(im, *c["box"]), patch=png64(c["patch"]))
        out.append(c)
    return {"tab": tab, "cells": out}


def scan_flowers(body, lang):
    im = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        return {"error": i18n.t(lang, "bad_image")}
    with DB_LOCK:
        kind, cells = flowers.scan(im, DB, flower_db())
    out = []
    for c in cells:
        e = {k: c[k] for k in ("name", "sure", "count", "row", "col", "flower", "bg")}
        e["candidates"] = [{**item_info(n, lang), "flower": flowers.flower_of(n)} for n in c["candidates"]]
        if c["name"] not in c["candidates"]:
            e["candidates"].insert(0, {**item_info(c["name"], lang), "flower": c["flower"]})
        e["loc"] = item_info(c["name"], lang)["loc"]
        if not c["sure"]:
            e.update(thumb=thumb(im, *c["box"]), patch=png64(c["patch"]))
        out.append(e)
    return {"kind": kind, "cells": out}


def teach(req):
    """Пользователь подписал ячейку — запоминаем её как образец."""
    with DB_LOCK:
        db = flower_db() if req.get("db") == "flowers" else cloth_db() if req["name"].startswith("cloth:") else DB
        db.learn(req["name"], unpng64(req["patch"]))
    return {"ok": True}


def rematch(req):
    """Повторно распознать ячейки (после того как появились новые образцы)."""
    lang = i18n.lang_of(req.get("lang"))
    out = []
    with DB_LOCK:
        for c in req["cells"]:
            r = pc.classify(cloth_db() if c.get("clothing") else DB, unpng64(c["patch"]), np.array(c["bg"], np.float32))
            out.append({**r, "candidates": [item_info(n, lang) for n in r["candidates"]]})
    return {"cells": out}


def quality_loc(q, lang):
    q = QUALITY_NAME.get(q, q)
    return i18n.rank(lang, pc.QUALITY_RANK[q]) if q in pc.QUALITY_RANK else ""


def cook(req):
    lang = i18n.lang_of(req.get("lang"))
    inv = {k: int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    status = pc.cook(inv, req.get("level") or None, req.get("missing_neighbors") or [])

    def dish(t):
        r = t["recipe"]
        return {"name": r["name"], "loc": i18n.name(lang, r["name"]), "kitchen_key": r["kitchen"],
                "kitchen": i18n.s(lang, r["kitchen"]), "level": r["level"], "strength": r["strength"],
                "quality": QUALITY_NAME.get(r["quality"], r["quality"]), "quality_loc": quality_loc(r["quality"], lang),
                "icon": bool(r.get("icon")), "released": r.get("released", True),
                "category": i18n.s(lang, r["category"]), "effect": i18n.s(lang, r["effect"]) if r["effect"] else None,
                "description": (i18n.g(lang, "d", r["id"]) if r.get("id") else None) or r["description"],
                "source": pc.recipe_source(r, lang),
                # рецепт можно открыть самому: «Изучение блюда» / готовка «По вдохновению» с нужными ингредиентами
                "discover": (r.get("how_to_get") or "").startswith(("Chef Level", "Freestyle")),
                "slots": [pc.slot_text(s, lang) for s in r["slots"]],
                **({"slots_en": [pc.slot_text(s) for s in r["slots"]]} if lang != "en" else {}),
                "freestyle": r["freestyle"], "hidden_slots": r["hidden_slots"],
                "blocked": pc.blocked_text(t["blocked"], lang),
                "times": t["times"], "picks": [item_info(x, lang) for x in t["picks"]] if t["picks"] else None,
                "missing": [pc.slot_text(s, lang) for s in t["missing"]]}

    return {"all": [dish(t) for t in status]}


def compost_plan(req):
    lang = i18n.lang_of(req.get("lang"))
    inv = {pc.canonical(k): int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    protected = set()
    if req.get("protect_food", True):
        level, missing = req.get("level") or None, set(req.get("missing_neighbors") or [])
        usable = [r for r in pc.recipes() if r["slots"] and not r["freestyle"] and not pc.blocked(r, level, missing)]
        protected = {n for n in inv if any(pc.fits(n, s) for r in usable for s in r["slots"])}
    farm = int(req.get("farm_level") or 6)
    res = compost.plan(inv, req.get("target", "yield"), int(req.get("size", 50)), int(req.get("keep", 0)),
                       bool(req.get("no_rare", True)), protected, farm)
    # kind здесь — категория материала компостера (ключ ck.* в static/i18n)
    res["picks"] = [{**item_info(p["name"], lang), **p} for p in res["picks"]]
    by_bar = {b: 0 for b in compost.BARS}
    for n, c in inv.items():
        if (m := compost.material(n)):
            by_bar[m["bar"]] += c
    res["inventory_by_bar"] = by_bar
    res["protected"] = len(protected)
    res["unlock_level"] = compost.UNLOCK_LEVEL[req.get("target", "yield")]
    res["farm_level"] = farm
    return res


def gift_plan(req):
    lang = i18n.lang_of(req.get("lang"))
    inv = {pc.canonical(k): int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    missing = req.get("missing_neighbors") or []
    status = pc.cook(inv, req.get("level") or None, missing)
    cookable = [t["recipe"]["name"] for t in status if t["picks"] and not t["blocked"]]
    tag = lambda ws: [i18n.gtag(lang, w) for w in ws]  # noqa: E731
    out = []
    for g in gifts.suggest(inv, cookable, missing):
        info = lambda x: {**item_info(x["name"], lang), **x, "why": tag(x["why"]),  # noqa: E731
                          "dish": pc.ITEMS.get(x["name"], {}).get("kind") == "dish"}
        out.append({**g, "loc": i18n.nb(lang, g["name"]),
                    "loves": [{"name": n, "loc": i18n.name(lang, n)} for n in g["loves"]],
                    "likes": tag(g["likes"]), "dislikes": tag(g["dislikes"]),
                    **{k: [info(x) for x in g[k]] for k in ("love_have", "like_have", "love_cook", "like_cook", "dislike_have")}})
    plan = planner.gift_plan(inv, cookable, missing, req.get("gifted") or [])
    for e in plan:
        e["loc"] = i18n.nb(lang, e["neighbor"])
        if e["choice"]:
            e["choice"] = {**item_info(e["choice"]["name"], lang), **e["choice"], "why": tag(e["choice"]["why"])}
    return {"neighbors": out, "plan": plan, "day": str(planner.game_day())}


def _common(req):
    inv = {pc.canonical(k): int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    learned = set(req["learned"]) if req.get("only_learned") and req.get("learned") is not None else None
    return inv, req.get("level") or None, req.get("missing_neighbors") or [], learned


KITCHEN_LEGACY = {"кастрюля": "Cooking Pot", "духовая печь": "Oven", "блендер": "Blender"}  # старые значения localStorage


def menu_plan(req):
    lang = i18n.lang_of(req.get("lang"))
    inv, level, missing, learned = _common(req)
    kitchen = KITCHEN_LEGACY.get(req.get("kitchen") or "", req.get("kitchen") or None)
    res = planner.menu(inv, level, missing, learned, kitchen, req.get("max_same") or None)
    return {"count": res["count"], "strength": res["strength"],
            "used": [{**item_info(n, lang), "count": c} for n, c in sorted(res["used"].items(), key=lambda t: -t[1])],
            "dishes": [{"name": g["recipe"]["name"], "loc": i18n.name(lang, g["recipe"]["name"]), "count": g["count"],
                        "strength": g["recipe"]["strength"], "kitchen": i18n.s(lang, g["recipe"]["kitchen"]),
                        "icon": bool(g["recipe"].get("icon")), "picks": [[item_info(x, lang) for x in p] for p in g["picks"]]}
                       for g in res["dishes"]]}


def triage_text(r, lang):
    """Пояснение к совету planner.triage на языке lang."""
    key, a = r["rec_key"], r["rec_args"]
    if not key:
        return ""
    if key in ("tr.gift_love", "tr.gift_like"):
        return i18n.t(lang, key, x=i18n.join(lang, [i18n.nb(lang, n) for n in a["nbs"]]))
    if key == "tr.cook":
        text = i18n.t(lang, key, x=i18n.name(lang, a["dish"]))
        return text + (i18n.t(lang, "tr.cook_more", n=a["more"]) if a["more"] else "")
    if key == "tr.craft":
        d = a["diy"]
        x = i18n.name_id(lang, d.get("id")) or (d.get("ru") if lang == "ru" else None) or d["recipe"]
        return i18n.t(lang, key, n=a["n"], x=x)
    if key == "tr.compost":
        return i18n.t(lang, "fert." + a["bar"]) + (i18n.t(lang, "tr.compost_diy", n=planner.SURPLUS) if a["diy"] else "")
    if key == "tr.sell":
        extra = i18n.t(lang, "tr.sell_diy", n=a["extra"], k=planner.SURPLUS) if a["extra"] is not None else ""
        return i18n.t(lang, key, n=a["v"]) + extra
    return i18n.t(lang, key)


def triage_plan(req):
    lang = i18n.lang_of(req.get("lang"))
    inv, level, missing, learned = _common(req)
    rows = planner.triage(inv, level, missing, learned)
    return {"items": [{**item_info(r["name"], lang), **{k: v for k, v in r.items() if k not in ("rec_key", "rec_args")},
                       "rec_text": triage_text(r, lang),
                       "cook": [i18n.name(lang, n) for n in r["cook"]],
                       "loves": [i18n.nb(lang, n) for n in r["loves"]], "likes": [i18n.nb(lang, n) for n in r["likes"]],
                       "compost": i18n.t(lang, "fert." + r["compost"]) if r["compost"] else None,
                       "aleo": [i18n.tag(lang, t) for t in r["aleo"]]} for r in rows]}


def uses(name):
    """Вышедшие рецепты, в слот которых подходит предмет (EN-имя); exact — слот назван именно этим предметом."""
    name = pc.canonical(name or "")
    out = []
    for r in pc.recipes():
        if not r.get("released", True) or not r["slots"]:
            continue
        hits = [s for s in r["slots"] if pc.fits(name, s)]
        if hits:
            out.append({"name": r["name"], "exact": any("item" in s for s in hits)})
    out.sort(key=lambda x: not x["exact"])
    return out


def dish_batch(req):
    """Продукты на N порций блюда подряд (каждая следующая порция подбирается из того, что осталось)."""
    left = {pc.canonical(k): int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    r = next((r for r in pc.recipes() if r["name"] == req.get("name")), None)
    picks, done = [], 0
    for _ in range(max(1, min(int(req.get("n") or 1), 99))):
        p = r and r["slots"] and pc.assign(r["slots"], left)
        if not p:
            break
        for x in p:
            left[x] -= 1
        picks += p
        done += 1
    return {"done": done, "picks": picks}


_CATALOG = {}
RECIPE_BY_ID = {r["id"]: r for r in pc.RECIPES if r.get("id")}


def catalog_get(tok, x, lang):
    """Токен «как получить» из catalog.json → строка на языке lang (см. tools/pipeline/build_catalog.py)."""
    n = lambda i: i18n.name_id(lang, i) or str(i)  # noqa: E731
    q = lambda i: i18n.t(lang, "q", x=n(i))  # noqa: E731
    k = tok[0]
    if k not in ("src", "cook", "recipe", "diy", "chop", "shake", "grow", "pick", "box"):
        return None
    if k == "src":
        return i18n.g(lang, "src", tok[1])
    if k == "cook":
        parts = [i18n.s(lang, tok[1]) if tok[1] else None, i18n.s(lang, tok[2]),
                 i18n.t(lang, "get.lvl", n=tok[3]) if tok[3] else None]
        return i18n.t(lang, "get.cook", x=i18n.join(lang, [p for p in parts if p]))
    if k == "recipe":
        r = RECIPE_BY_ID.get(tok[1])
        return pc.recipe_source(r, lang) if r else None
    if k == "diy":
        return i18n.t(lang, "get.diy", x=i18n.join(lang, [f"{n(i)} ×{c}" for i, c in x["diy"]["mats"]]))
    if k in ("chop", "shake", "grow", "pick"):
        return i18n.t(lang, "get." + k, x=i18n.join(lang, [q(i) for i in tok[1]]))
    if k == "box":
        return i18n.t(lang, "get.box_choose" if tok[2] else "get.box", x=q(tok[1]))
    return None


def catalog_entry(x, lang):
    """Запись catalog.json → поля для интерфейса на языке lang."""
    t = lambda k, **kw: i18n.t(lang, k, **kw)  # noqa: E731
    nm = lambda i: i18n.name_id(lang, i) or str(i)  # noqa: E731
    e = {k: x[k] for k in ("id", "en", "kind", "rank", "icon", "sell", "stars", "greenmarket", "cook", "compost",
                           "diy_uses", "trade_in") if k in x}
    e["name"] = i18n.name_id(lang, x["id"]) or x["en"]
    e["sub"] = i18n.s(lang, x.get("sub"))
    if x.get("slot"):
        e["slot"] = i18n.s(lang, x["slot"])
    # EN-подкатегория и слот — для поиска на любом языке интерфейса
    e["tags_en"] = " ".join(v for v in (x.get("sub"), x.get("slot")) if v and lang != "en")
    # где взять — ключи для фильтра: shop:<EN>, src:<id BSourceCfg>, diy, cook, grow, box, gather;
    # источник, названный как магазин (src:141 «Loomix Mart»), считается этим магазином
    gk = {"chop": "gather", "shake": "gather", "pick": "gather", "recipe": "cook"}
    shop_src = src_shops()
    src_key = lambda g: f"shop:{shop_src[g[1]]}" if g[1] in shop_src else f"src:{g[1]}"  # noqa: E731
    e["srcs"] = list(dict.fromkeys([f"shop:{o['shop']}" for o in x.get("shop", [])]
                                   + [src_key(g) if g[0] == "src" else gk.get(g[0], g[0]) for g in x.get("get", [])]
                                   + (["diy"] if x.get("diy") else [])))
    e["rarity"] = i18n.rank(lang, x.get("rank", 0))
    has_shop = {o["shop"] for o in x.get("shop", [])}
    e["get"] = list(dict.fromkeys(filter(None, (catalog_get(g, x, lang) for g in x.get("get", [])
                                                 if not (g[0] == "src" and shop_src.get(g[1]) in has_shop)))))
    if x.get("shop"):
        e["shop"] = [{"shop": i18n.s(lang, o["shop"]), "k": o["shop"], "ci": o.get("cur"), "price": o["price"],
                      "cur": nm(o["cur"]) if isinstance(o.get("cur"), int) else o.get("cur", ""),
                      "page": " · ".join(p for p in (t("page." + o["page"]) if o.get("page") else "",
                                                     i18n.s(lang, o.get("sec"))) if p)} for o in x["shop"]]
    if x.get("diy"):
        card = x["diy"]["card"]
        e["diy"] = {"card": i18n.name_id(lang, card) or t("inspo_of", x=e["name"]),
                    "mats": [{"id": i, "name": nm(i), "n": c} for i, c in x["diy"]["mats"]]}
    for k in ("recipe_card", "teaches"):
        if x.get(k):
            e[k] = nm(x[k])
    for k in ("seed", "plant", "grows", "harvest"):
        if x.get(k):
            e[k] = [{"id": i, "name": nm(i)} for i in x[k]]
    if w := x.get("where"):
        e["where"] = {"area": i18n.s(lang, w.get("area")), "region": i18n.g(lang, "w", w.get("region")),
                      "time": i18n.g(lang, "w", w.get("time")), "weather": i18n.g(lang, "w", w.get("weather")),
                      "season": i18n.join(lang, [i18n.s(lang, s) for s in w.get("season", [])])}
        e["ws"] = w.get("season") or []
        e["wt"] = WHERE_TIME.get(str(w.get("time")), "all")
    gift = x.get("gift") or {}
    if "r" in gift:
        why = t("giftr." + gift["r"]) if gift.get("r") else ""
    elif gift.get("ok"):
        why = t("gift.bond", n=gift["bond"]) if gift.get("bond") else t("gift.ok")
    else:
        why = t("gift.no")
    e["gift"] = {"ok": bool(gift.get("ok")), "why": why}
    if x.get("react"):
        e["react"] = {k: [i18n.nb(lang, n.rstrip("+")) + (t("react_also") if n.endswith("+") else "") for n in v]
                      for k, v in x["react"].items()}
    if tr := x.get("trade_in"):
        e["trade_in"] = {"ok": tr["ok"], "tokens": tr.get("tokens"),
                         "why": t("trade." + tr["r"], n=tr.get("tokens")) if tr.get("r") else ""}
    # есть на Астровояже: id предмета в astro.json (кнопка «Где на Астровояже» в окне каталога)
    if ai := next((i for i in [x["id"]] + x.get("ids", []) if str(i) in astro.A["items"]), None):
        e["astro"] = ai
    if d := i18n.g(lang, "d", x["id"]):
        e["desc"] = d
    return {k: v for k, v in e.items() if v not in (None, [], {}, "")}


_SRC_SHOPS = None


def src_shops():
    """id BSourceCfg, чей EN-текст — название магазина каталога → EN-ключ магазина."""
    global _SRC_SHOPS
    if _SRC_SHOPS is None:
        cat = json.loads((ROOT / "data" / "game" / "catalog.json").read_text(encoding="utf-8"))["items"]
        shops = {i18n.s("en", o["shop"]): o["shop"] for x in cat for o in x.get("shop", [])}
        ids = {g[1] for x in cat for g in x.get("get", []) if g[0] == "src"}
        _SRC_SHOPS = {i: shops[i18n.g("en", "src", i)] for i in ids if i18n.g("en", "src", i) in shops}
    return _SRC_SHOPS


WHERE_TIME = {"1465493219": "all", "1465495774": "day", "3896592602": "night"}  # хэши TextMap: круглосуточно / днём / ночью
GET_KEYS = ("diy", "cook", "grow", "box", "gather")


def catalog_meta(cat, items, lang):
    t = lambda k, **kw: i18n.t(lang, k, **kw)  # noqa: E731
    count = {}
    for x in items:
        for k in x.get("srcs", []):
            count[k] = count.get(k, 0) + 1
    srcs = {}
    for k, n in sorted(count.items(), key=lambda kv: (not kv[0].startswith("shop:"), kv[0] not in GET_KEYS, -kv[1])):
        if k.startswith("shop:"):
            srcs[k] = {"name": i18n.s(lang, k[5:]), "count": n}
        elif k.startswith("src:"):
            if n >= 20 and (nm := i18n.g(lang, "src", k[4:])):
                srcs[k] = {"name": nm, "count": n}
        elif k in GET_KEYS:
            srcs[k] = {"name": t("srcopt." + k), "count": n}
    seasons = sorted({s for x in items for s in x.get("ws", [])} - {"AllSeason"})
    nodata = [i18n.nb(lang, n) for n, v in gifts.G["neighbors"].items()
              if (v.get("has_bond") or n in ("Glenn", "Mobai", "Elsasani")) and not v.get("gifts_active_1_0")]
    return {"version": cat["meta"]["version"],
            "kinds": {k: {"name": t("kind." + k), "count": v["count"]} for k, v in cat["meta"]["kinds"].items()},
            "srcs": srcs, "coin": 200002,
            "seasons": {s: i18n.s(lang, s) for s in seasons},
            "times": {k: i18n.g(lang, "w", h) for h, k in WHERE_TIME.items() if k != "all"},
            "nb_nodata": nodata}


def catalog_bytes(lang):
    """Каталог для интерфейса на языке lang. Одежда: своя вещь и её соседская версия сводятся в одну карточку
    (twin — данные соседской версии: дарить, реакции, цена в имидж-монетах); nb — можно ли надеть на соседа."""
    if lang not in _CATALOG:
        cat = json.loads((ROOT / "data" / "game" / "catalog.json").read_text(encoding="utf-8"))
        items = [catalog_entry(x, lang) for x in cat["items"]]
        by_id = {x["id"]: x for x in items}
        who = lambda w: [i18n.nb(lang, n) for n in w or []]  # noqa: E731
        merged = set()
        for x in items:
            c = CLOTHING.get(str(x["id"])) if x.get("kind") == "clothing" else None
            if not c:
                continue
            if c["kind"] == "neighbor":
                x["nb"] = {"own": True, "sizes": c.get("sizes") or [], "price": c.get("token_price"), "who": who(c.get("wearable_by"))}
                player = by_id.get(c.get("player_version_id"))
                if player:
                    player["twin"] = {k: x[k] for k in ("id", "gift", "react", "sell", "shop", "get") if x.get(k)}
                    player["twin"]["price"] = c.get("token_price")
                    merged.add(x["id"])
            elif c.get("neighbor_versions"):
                v = c["neighbor_versions"][0]
                x["nb"] = {"own": False, "sizes": v.get("sizes") or [], "price": v.get("token_price"),
                           "who": who(v.get("wearable_by")), "unlock": c.get("counts_for_unlock")}
        items = [x for x in items if x["id"] not in merged]
        # разные источники с одинаковым названием на этом языке («Ricerca sulla spiaggia») — один пункт «где взять»
        same = {}
        for k in sorted({k for x in items for k in x.get("srcs", []) if k.startswith("src:")}, key=lambda k: int(k[4:])):
            same.setdefault(i18n.g(lang, "src", k[4:]) or k, k)
        alias = {k: same[i18n.g(lang, "src", k[4:]) or k] for k in {k for x in items for k in x.get("srcs", []) if k.startswith("src:")}}
        for x in items:
            if "srcs" in x:
                x["srcs"] = list(dict.fromkeys(alias.get(k, k) for k in x["srcs"]))
        meta = catalog_meta(cat, items, lang)
        if len(_CATALOG) >= 3:
            _CATALOG.pop(next(iter(_CATALOG)))
        raw = json.dumps({"meta": meta, "items": items}, ensure_ascii=False, separators=(",", ":")).encode()
        _CATALOG[lang] = (raw, gzip.compress(raw, 6), '"' + hashlib.md5(raw).hexdigest()[:16] + '"')
    return _CATALOG[lang]


def clothing_plan(req):
    """Одежда из инвентаря: что можно сдать в «Соседский гардероб», у чего есть версия для соседей."""
    lang = i18n.lang_of(req.get("lang"))
    inv = {k: int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0 and k.startswith("cloth:")}
    rows = []
    for name, cnt in inv.items():
        c = cloth(name)
        if not c:
            continue
        reason = c["trade_in_reason"]
        rows.append({**item_info(name, lang), "count": cnt, "slot": i18n.s(lang, c["slot"]), "rarity": i18n.rank(lang, c["rank"]),
                     "paid": c["paid"], "sources": [i18n.g(lang, "src", s) for s in c["sources"] if i18n.g(lang, "src", s)],
                     "can_trade_in": c["can_trade_in"], "tokens": c["trade_in_tokens"],
                     "trade_uncertain": c.get("trade_uncertain", False),
                     "trade_reason": i18n.t(lang, "trade." + reason, n=c["trade_in_tokens"]) if reason else "",
                     "counts_for_unlock": c["counts_for_unlock"],
                     "neighbor_versions": [{**v, "wearable_by": [i18n.nb(lang, n) for n in v["wearable_by"]]}
                                           for v in c["neighbor_versions"]],
                     "kind_cloth": c["kind"]})
    rows.sort(key=lambda r: (not r["can_trade_in"], -(r["tokens"] or 0)))
    return {"items": rows,
            "unlock_have": sum(1 for r in rows if r["counts_for_unlock"]), "unlock_need": 5,
            "tokens_total": sum((r["tokens"] or 0) * r["count"] for r in rows if r["can_trade_in"] and not r["trade_uncertain"]),
            "tokens_spare": sum((r["tokens"] or 0) * r["count"] for r in rows
                                if r["can_trade_in"] and not r["trade_uncertain"] and not r["counts_for_unlock"])}


def neighbors(lang):
    return [{"name": n, "loc": i18n.nb(lang, n)} for n, v in gifts.G["neighbors"].items()
            if v.get("has_bond") and v.get("gifts_active_1_0")]


def kind(name):
    if name.startswith("cloth:"):
        return "clothing"
    v = pc.ITEMS.get(name)
    if not v:
        return "material"
    if v["kind"] in ("dish", "creature"):
        return v["kind"]
    return "food" if pc.is_food(name) else "material"


def names(all_items=False, lang="en"):
    """Подсказки для полей ввода: только продукты или (all) все предметы, существа и блюда."""
    pool = [n for n, v in pc.ITEMS.items() if all_items or pc.is_food(n)]
    rows = [{"name": n, "loc": i18n.name(lang, n), "kind": kind(n)} for n in pool]
    if all_items:
        rows += [{"name": f"cloth:{k}", "loc": i18n.name(lang, f"cloth:{k}"), "kind": "clothing"} for k, c in CLOTHING.items()
                 if c.get("kind") == "player"]
    return sorted(rows, key=lambda x: x["loc"])


class H(BaseHTTPRequestHandler):
    # HTTP/1.1: без него Chrome не считает ETag валидатором и не перепроверяет /catalog и статику (во всех ответах есть Content-Length)
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def gzip_ok(self):
        return "gzip" in (self.headers.get("Accept-Encoding") or "")

    def send(self, code, body, ctype, cache=None, gz=None, etag=None):
        """gz — уже сжатое тело; большие JSON/JS/HTML сжимаются на лету, если клиент принимает gzip.
        etag — с ним ответ кэшируется с перепроверкой (no-cache), при совпадении If-None-Match — 304 без тела."""
        if etag and code == 200 and self.headers.get("If-None-Match") == etag:
            self.send_response(304)
            self.send_header("ETag", etag)
            self.send_header("Cache-Control", cache or "no-cache")
            self.send_header("Vary", "Accept-Encoding")
            self.end_headers()
            return
        if gz is None and len(body) > 4096 and ctype.startswith(("application/json", "text/")) and self.gzip_ok():
            gz = gzip.compress(body, 5)
        use_gz = gz is not None and self.gzip_ok()
        out = gz if use_gz else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(out)))
        if use_gz:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Vary", "Accept-Encoding")
        if etag:
            self.send_header("ETag", etag)
        self.send_header("Cache-Control", cache or ("max-age=600" if ctype.startswith(("image/", "font/"))
                                                    else "no-cache" if etag else "no-store"))
        self.end_headers()
        self.wfile.write(out)

    def json(self, obj, code=200):
        self.send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def file(self, path, cache=None):
        if path.is_file():
            self.send(200, path.read_bytes(), "image/png", cache)
        else:
            self.send(404, b"", "text/plain")

    def fail(self, e):
        """Исключение в обработчике → JSON 500 (интерфейс покажет ошибку), traceback — в консоль."""
        if isinstance(e, (BrokenPipeError, ConnectionResetError)):
            return
        traceback.print_exc()
        self.close_connection = True
        try:
            self.json({"error": f"{type(e).__name__}: {e}"}, 500)
        except OSError:
            pass

    def do_GET(self):
        try:
            self.get()
        except Exception as e:  # noqa: BLE001
            self.fail(e)

    def do_POST(self):
        try:
            self.post()
        except Exception as e:  # noqa: BLE001
            self.fail(e)

    def get(self):
        global last_request
        last_request = time.time()
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        lang = i18n.lang_of((q.get("lang") or [""])[0])
        if u.path == "/":
            f = ROOT / "static" / "index.html"
            self.send(200, f.read_bytes(), "text/html; charset=utf-8", etag=file_etag(f))
        elif u.path.startswith("/static/"):
            f = (ROOT / "static" / u.path[len("/static/"):]).resolve()
            types = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2",
                     ".woff": "font/woff", ".ttf": "font/ttf", ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}
            if f.is_file() and (ROOT / "static") in f.parents and f.suffix in types:
                text = f.suffix in (".css", ".js")
                self.send(200, f.read_bytes(), types[f.suffix], etag=file_etag(f) if text else None)
            else:
                self.send(404, b"", "text/plain")
        elif u.path == "/catalog":
            raw, gz, etag = catalog_bytes(lang)
            self.send(200, raw, "application/json; charset=utf-8", "no-cache", gz, etag)
        elif u.path == "/flowers":
            raw = flowers.data(lang)
            self.send(200, raw, "application/json; charset=utf-8", "no-cache", etag='"' + hashlib.md5(raw).hexdigest()[:16] + '"')
        elif u.path == "/crops":
            raw = crops.data(lang)
            self.send(200, raw, "application/json; charset=utf-8", "no-cache", etag='"' + hashlib.md5(raw).hexdigest()[:16] + '"')
        elif u.path == "/astro":
            raw = astro.data(lang)
            self.send(200, raw, "application/json; charset=utf-8", "no-cache", etag='"' + hashlib.md5(raw).hexdigest()[:16] + '"')
        elif u.path == "/uses":
            self.json(uses((q.get("name") or [""])[0]))
        elif u.path == "/i18n.js":
            body = b"window.I18N=" + i18n.client_dict(lang) + b";"
            self.send(200, body, "text/javascript; charset=utf-8", etag='"' + hashlib.md5(body).hexdigest()[:16] + '"')
        elif u.path.startswith("/gicon/"):
            # иконки не меняются внутри версии данных: с ?v=<версия> кэшируются насовсем
            self.file(GAME_ICONS / Path(u.path[len("/gicon/"):]).name,
                      "max-age=31536000, immutable" if "v" in q else None)
        elif u.path == "/ping":
            self.json({"ok": True})
        elif u.path == "/version":
            self.json(version_info(q.get("check") == ["1"]))
        elif u.path == "/neighbors":
            self.json(neighbors(lang))
        elif u.path == "/names":
            self.json(names(q.get("all") == ["1"], lang))
        elif u.path == "/icon" and "name" in q:
            self.file(icon_path(q["name"][0]) or ROOT / "none")
        elif u.path == "/dish" and "name" in q:
            self.file(icon_path(q["name"][0]) or ROOT / "none")
        else:
            self.send(404, b"not found", "text/plain")

    def post(self):
        global last_request
        last_request = time.time()
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        u = urllib.parse.urlparse(self.path)
        if u.path == "/scan":
            self.json(scan(body, i18n.lang_of((urllib.parse.parse_qs(u.query).get("lang") or [""])[0])))
        elif u.path == "/scan_flowers":
            self.json(scan_flowers(body, i18n.lang_of((urllib.parse.parse_qs(u.query).get("lang") or [""])[0])))
        elif self.path == "/teach":
            self.json(teach(json.loads(body)))
        elif self.path == "/rematch":
            self.json(rematch(json.loads(body)))
        elif self.path == "/compost":
            self.json(compost_plan(json.loads(body)))
        elif self.path == "/dish_batch":
            self.json(dish_batch(json.loads(body)))
        elif self.path == "/clothing":
            self.json(clothing_plan(json.loads(body)))
        elif self.path == "/menu":
            self.json(menu_plan(json.loads(body)))
        elif self.path == "/triage":
            self.json(triage_plan(json.loads(body)))
        elif self.path == "/gifts":
            self.json(gift_plan(json.loads(body)))
        elif self.path == "/cook":
            self.json(cook(json.loads(body or b"{}")))
        else:
            self.send(404, b"not found", "text/plain")


def file_etag(f):
    st = f.stat()
    return f'"{st.st_mtime_ns:x}-{st.st_size:x}"'


def idle_watch(server):
    while True:
        time.sleep(60)
        if time.time() - last_request > IDLE_EXIT:
            server.shutdown()
            return


if __name__ == "__main__":
    srv = ThreadingHTTPServer((HOST, PORT), H)
    threading.Thread(target=idle_watch, args=(srv,), daemon=True).start()
    if os.environ.get("PETIT_COOK_NO_BROWSER") != "1":
        webbrowser.open(f"http://{HOST}:{PORT}/")
    print(f"http://{HOST}:{PORT}/")
    srv.serve_forever()
