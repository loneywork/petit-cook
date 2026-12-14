"""Веб-интерфейс petit-cook: http://127.0.0.1:8765 — вставка скриншотов через Ctrl+V."""
import base64
import json
import os
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

import compost
import gifts
import planner
import petit_cook as pc
from recognize import IconDB, detect_tab

HOST, PORT = "127.0.0.1", 8765
ROOT = Path(__file__).parent
IDLE_EXIT = 12 * 3600  # открытая страница пингует /ping раз в минуту, так что сервер живёт, пока она открыта
EXTRA_FOOD = {"Не для готовки": "Не для готовки"}  # ответ из старых версий интерфейса
QUALITY_NAME = {"Gray": "Common", "Green": "Uncommon", "Purple": "Rare", "Gold": "Stellar"}
QUALITY_RU = {"Common": "среднее", "Uncommon": "высокое", "Rare": "редкое", "Stellar": "особое"}
MONTHS = ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря"]
MONTHS_EN = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def birthday_ru(b):
    """'MM-DD' → '9 сентября'."""
    import re
    m = re.match(r"(\d\d)-(\d\d)$", b or "")
    return f"{int(m.group(2))} {MONTHS[int(m.group(1)) - 1]}" if m else b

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


def cloth(name):
    return CLOTHING.get(name[6:]) if name.startswith("cloth:") else None
GAME_ICONS = ROOT / "data" / "game" / "icons"
last_request = time.time()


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
    if (c := cloth(name)) and c.get("icon"):
        return GAME_ICONS / c["icon"]
    v = pc.ITEMS.get(pc.canonical(name))
    if v and v.get("icon"):
        return GAME_ICONS / v["icon"]
    return custom_icon(name)


def item_info(name):
    if c := cloth(name):
        return {"name": name, "ru": c["ru"], "food": False, "kind": "clothing", "quality": min(c["rank"], 3),
                "icon": bool(c.get("icon"))}
    v = pc.ITEMS.get(name, {})
    return {"name": name, "ru": pc.RU.get(name) or EXTRA_FOOD.get(name), "food": pc.is_food(name),
            "kind": v.get("kind", "other"), "quality": v.get("quality", 0), "icon": icon_path(name) is not None}


def png64(a):
    return base64.b64encode(cv2.imencode(".png", np.clip(a, 0, 255).astype(np.uint8))[1].tobytes()).decode()


def unpng64(s):
    return cv2.imdecode(np.frombuffer(base64.b64decode(s), np.uint8), cv2.IMREAD_COLOR).astype(np.float32)


def scan(body):
    im = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR)
    if im is None:
        return {"error": "не удалось прочитать картинку"}
    tab = detect_tab(im)
    with DB_LOCK:
        cells = pc.scan_image(im, cloth_db(), clothing=True) if tab == "clothing" else pc.scan_image(im, DB)
    return {"tab": tab, "cells": [{**c, "thumb": thumb(im, *c["box"]), "patch": png64(c["patch"]),
                       "candidates": [item_info(n) for n in c["candidates"]]} for c in cells]}


def teach(req):
    """Пользователь подписал ячейку — запоминаем её как образец."""
    with DB_LOCK:
        (cloth_db() if req["name"].startswith("cloth:") else DB).learn(req["name"], unpng64(req["patch"]))
    return {"ok": True}


def rematch(req):
    """Повторно распознать ячейки (после того как появились новые образцы)."""
    out = []
    with DB_LOCK:
        for c in req["cells"]:
            r = pc.classify(cloth_db() if c.get("clothing") else DB, unpng64(c["patch"]), np.array(c["bg"], np.float32))
            out.append({**r, "candidates": [item_info(n) for n in r["candidates"]]})
    return {"cells": out}


def cook(req):
    inv = {k: int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    status = pc.cook(inv, req.get("level") or None, req.get("missing_neighbors") or [])

    def dish(t):
        r = t["recipe"]
        return {"name": r["name"], "ru": pc.RU.get(r["name"]), "kitchen": pc.KITCHEN_RU.get(r["kitchen"], r["kitchen"]),
                "level": r["level"], "strength": r["strength"], "quality": QUALITY_NAME.get(r["quality"], r["quality"]),
                "quality_ru": QUALITY_RU.get(QUALITY_NAME.get(r["quality"], r["quality"]), ""),
                "icon": bool(r.get("icon")), "released": r.get("released", True), "taste": r.get("taste"),
                "dish_type": r.get("dish_type"), "effect_chance": r.get("effect_chance"),
                "category": pc.CATEGORY_RU.get(r["category"], r["category"]), "effect": r["effect"],
                "description": r["description"], "source": r["source"],
                # рецепт можно открыть самому: «Изучение блюда» / готовка «По вдохновению» с нужными ингредиентами
                "discover": (r.get("how_to_get") or "").startswith(("Chef Level", "Freestyle")),
                "slots": [pc.slot_text(s) for s in r["slots"]],
                "freestyle": r["freestyle"], "hidden_slots": r["hidden_slots"], "blocked": t["blocked"],
                "times": t["times"], "picks": [item_info(x) for x in t["picks"]] if t["picks"] else None,
                "missing": [pc.slot_text(s) for s in t["missing"]]}

    return {"all": [dish(t) for t in status]}


def compost_plan(req):
    inv = {pc.canonical(k): int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    protected = set()
    if req.get("protect_food", True):
        level, missing = req.get("level") or None, set(req.get("missing_neighbors") or [])
        usable = [r for r in pc.recipes() if r["slots"] and not r["freestyle"] and not pc.blocked(r, level, missing)]
        protected = {n for n in inv if any(pc.fits(n, s) for r in usable for s in r["slots"])}
    farm = int(req.get("farm_level") or 6)
    res = compost.plan(inv, req.get("target", "yield"), int(req.get("size", 50)), int(req.get("keep", 0)),
                       bool(req.get("no_rare", True)), protected, farm)
    res["picks"] = [{**item_info(p["name"]), **p, "kind_ru": compost.KIND_RU.get(p["kind"], p["kind"] or "")}
                    for p in res["picks"]]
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
    inv = {pc.canonical(k): int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    missing = req.get("missing_neighbors") or []
    status = pc.cook(inv, req.get("level") or None, missing)
    cookable = [t["recipe"]["name"] for t in status if t["picks"] and not t["blocked"]]
    tag = lambda ws: [gifts.TAG_RU.get(w, w) for w in ws]
    out = []
    for g in gifts.suggest(inv, cookable, missing):
        info = lambda x: {**item_info(x["name"]), **x, "why": tag(x["why"]),
                          "dish": pc.ITEMS.get(x["name"], {}).get("kind") == "dish", "ru": pc.RU.get(x["name"])}
        out.append({**g, "ru": pc.RU.get(g["name"]), "birthday": birthday_ru(g["birthday"]),
                    "loves": [{"name": n, "ru": pc.RU.get(n) or r}
                              for n, r in zip(g["loves"], gifts.NEIGHBORS[g["name"]].get("loves_ru") or [None] * len(g["loves"]))],
                    "likes": tag(g["likes"]), "dislikes": tag(g["dislikes"]),
                    **{k: [info(x) for x in g[k]] for k in ("love_have", "like_have", "love_cook", "like_cook", "dislike_have")}})
    plan = planner.gift_plan(inv, cookable, missing, req.get("gifted") or [])
    for e in plan:
        e["ru"] = pc.RU.get(e["neighbor"])
        if e["choice"]:
            e["choice"] = {**item_info(e["choice"]["name"]), **e["choice"], "why": tag(e["choice"]["why"]),
                           "ru": pc.RU.get(e["choice"]["name"])}
    return {"neighbors": out, "plan": plan, "day": str(planner.game_day())}


def _common(req):
    inv = {pc.canonical(k): int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0}
    learned = set(req["learned"]) if req.get("only_learned") and req.get("learned") is not None else None
    return inv, req.get("level") or None, req.get("missing_neighbors") or [], learned


def menu_plan(req):
    inv, level, missing, learned = _common(req)
    kitchen = {v: k for k, v in pc.KITCHEN_RU.items()}.get(req.get("kitchen") or "")
    res = planner.menu(inv, level, missing, learned, kitchen, req.get("max_same") or None)
    return {"count": res["count"], "strength": res["strength"],
            "used": [{**item_info(n), "count": c} for n, c in sorted(res["used"].items(), key=lambda t: -t[1])],
            "dishes": [{"name": g["recipe"]["name"], "ru": pc.RU.get(g["recipe"]["name"]), "count": g["count"],
                        "strength": g["recipe"]["strength"], "kitchen": pc.KITCHEN_RU.get(g["recipe"]["kitchen"]),
                        "icon": bool(g["recipe"].get("icon")), "picks": [[item_info(x) for x in p] for p in g["picks"]]}
                       for g in res["dishes"]]}


def triage_plan(req):
    inv, level, missing, learned = _common(req)
    rows = planner.triage(inv, level, missing, learned)
    return {"items": [{**item_info(r["name"]), **r,
                       "cook": [pc.RU.get(n) or n for n in r["cook"]],
                       "loves": [pc.RU.get(n) or n for n in r["loves"]], "likes": [pc.RU.get(n) or n for n in r["likes"]],
                       "aleo": [gifts.TAG_RU.get(t, t) for t in r["aleo"]]} for r in rows]}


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


_CATALOG = None


def catalog_bytes():
    """data/game/catalog.json для интерфейса. Одежда: своя вещь и её соседская версия сводятся в одну карточку
    (twin — данные соседской версии: дарить, реакции, цена в имидж-монетах); nb — можно ли надеть на соседа."""
    global _CATALOG
    if _CATALOG is None:
        cat = json.loads((ROOT / "data" / "game" / "catalog.json").read_text(encoding="utf-8"))
        by_id = {x["id"]: x for x in cat["items"]}
        merged = set()
        for x in cat["items"]:
            c = CLOTHING.get(str(x["id"])) if x.get("kind") == "clothing" else None
            if not c:
                continue
            if c["kind"] == "neighbor":
                x["nb"] = {"own": True, "sizes": c.get("sizes") or [], "price": c.get("token_price"),
                           "who": c.get("wearable_by") or []}
                player = by_id.get(c.get("player_version_id"))
                if player:
                    player["twin"] = {k: x[k] for k in ("id", "gift", "react", "sell", "shop", "get") if x.get(k)}
                    player["twin"]["price"] = c.get("token_price")
                    merged.add(x["id"])
            elif c.get("neighbor_versions"):
                v = c["neighbor_versions"][0]
                x["nb"] = {"own": False, "sizes": v.get("sizes") or [], "price": v.get("token_price"),
                           "who": v.get("wearable_by") or [], "unlock": c.get("counts_for_unlock")}
        cat["items"] = [x for x in cat["items"] if x["id"] not in merged]
        _CATALOG = json.dumps(cat, ensure_ascii=False, separators=(",", ":")).encode()
    return _CATALOG


def clothing_plan(req):
    """Одежда из инвентаря: что можно сдать в «Соседский гардероб», у чего есть версия для соседей."""
    inv = {k: int(v) for k, v in req.get("inventory", {}).items() if int(v) > 0 and k.startswith("cloth:")}
    rows = []
    for name, cnt in inv.items():
        c = cloth(name)
        if not c:
            continue
        rows.append({**item_info(name), "count": cnt, "slot": c["slot"], "rarity": c["rarity"], "paid": c["paid"],
                     "sources": c["sources"], "can_trade_in": c["can_trade_in"], "tokens": c["trade_in_tokens"],
                     "trade_uncertain": c.get("trade_uncertain", False),
                     "trade_reason": c["trade_in_reason"], "counts_for_unlock": c["counts_for_unlock"],
                     "neighbor_versions": c["neighbor_versions"], "kind_cloth": c["kind"],
                     "style": c["style"], "color": c["color"]})
    rows.sort(key=lambda r: (not r["can_trade_in"], -(r["tokens"] or 0)))
    return {"items": rows,
            "unlock_have": sum(1 for r in rows if r["counts_for_unlock"]), "unlock_need": 5,
            "tokens_total": sum((r["tokens"] or 0) * r["count"] for r in rows if r["can_trade_in"] and not r["trade_uncertain"]),
            "tokens_spare": sum((r["tokens"] or 0) * r["count"] for r in rows
                                if r["can_trade_in"] and not r["trade_uncertain"] and not r["counts_for_unlock"])}


def neighbors():
    return [{"name": n, "ru": v.get("name_ru") or pc.RU.get(n)} for n, v in gifts.G["neighbors"].items()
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


def names(all_items=False):
    """Подсказки для полей ввода: только продукты или (all) все предметы, существа и блюда."""
    pool = [n for n, v in pc.ITEMS.items() if all_items or pc.is_food(n)]
    rows = [{"name": n, "ru": pc.RU.get(n), "kind": kind(n)} for n in pool]
    if all_items:
        rows += [{"name": f"cloth:{k}", "ru": c["ru"], "kind": "clothing"} for k, c in CLOTHING.items()
                 if c.get("kind") == "player"]
    return sorted(rows, key=lambda x: x["ru"] or x["name"])


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=600" if ctype.startswith(("image/", "font/")) else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def json(self, obj):
        self.send(200, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def file(self, path):
        if path.is_file():
            self.send(200, path.read_bytes(), "image/png")
        else:
            self.send(404, b"", "text/plain")

    def do_GET(self):
        global last_request
        last_request = time.time()
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path == "/":
            self.send(200, (ROOT / "static" / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif u.path.startswith("/static/"):
            f = (ROOT / "static" / u.path[len("/static/"):]).resolve()
            types = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".woff2": "font/woff2",
                     ".woff": "font/woff", ".ttf": "font/ttf", ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp"}
            if f.is_file() and (ROOT / "static") in f.parents and f.suffix in types:
                self.send(200, f.read_bytes(), types[f.suffix])
            else:
                self.send(404, b"", "text/plain")
        elif u.path == "/catalog":
            self.send(200, catalog_bytes(), "application/json; charset=utf-8")
        elif u.path.startswith("/gicon/"):
            self.file(GAME_ICONS / Path(u.path[len("/gicon/"):]).name)
        elif u.path == "/ping":
            self.json({"ok": True})
        elif u.path == "/neighbors":
            self.json(neighbors())
        elif u.path == "/names":
            self.json(names(q.get("all") == ["1"]))
        elif u.path == "/icon" and "name" in q:
            self.file(icon_path(q["name"][0]) or ROOT / "none")
        elif u.path == "/dish" and "name" in q:
            self.file(icon_path(q["name"][0]) or ROOT / "none")
        else:
            self.send(404, b"not found", "text/plain")

    def do_POST(self):
        global last_request
        last_request = time.time()
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/scan":
            self.json(scan(body))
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
