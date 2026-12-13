"""Планы поверх инвентаря: меню на весь инвентарь, подарки на день, разбор «что делать с каждым предметом»."""
import datetime
import json

import compost
import gifts
import petit_cook as pc
from recognize import DATA

PRICES_FILE = DATA / "game" / "prices.json"
DIY_FILE = DATA / "game" / "diy_uses.json"
DIY = json.loads(DIY_FILE.read_text(encoding="utf-8")) if DIY_FILE.exists() else {}
SURPLUS = 60  # сверх этого материал для мастерской считаем излишком


def usable_recipes(level=None, missing=(), learned=None, kitchen=None):
    out = []
    for r in pc.recipes():
        if not r["slots"] or pc.blocked(r, level, set(missing)):
            continue
        if learned is not None and r["name"] not in learned:
            continue
        if kitchen and r["kitchen"] != kitchen:
            continue
        out.append(r)
    return out


def menu(inv, level=None, missing=(), learned=None, kitchen=None, max_same=None):
    """Жадно: каждый раз готовим блюдо с наибольшей силой на один ингредиент, пока что-то готовится."""
    left = {pc.canonical(n): c for n, c in inv.items() if c > 0}
    recipes = usable_recipes(level, missing, learned, kitchen)
    plan, cooked = [], {}
    for _ in range(300):
        best = None
        for r in recipes:
            if max_same and cooked.get(r["name"], 0) >= max_same:
                continue
            p = pc.assign(r["slots"], left)
            if not p:
                continue
            value = (r["strength"] or 0) / len(r["slots"])
            if not best or value > best[0]:
                best = (value, r, p)
        if not best:
            break
        _, r, p = best
        for x in p:
            left[x] -= 1
        cooked[r["name"]] = cooked.get(r["name"], 0) + 1
        plan.append((r, p))
    grouped = {}
    for r, p in plan:
        g = grouped.setdefault(r["name"], {"recipe": r, "count": 0, "picks": []})
        g["count"] += 1
        g["picks"].append(p)
    used = {}
    for _, p in plan:
        for x in p:
            used[x] = used.get(x, 0) + 1
    return {"dishes": list(grouped.values()), "strength": sum(r["strength"] or 0 for r, _ in plan),
            "used": used, "count": len(plan)}


def game_day(now=None, reset_hour=6):
    """Игровой день: сброс в reset_hour по местному времени."""
    now = now or datetime.datetime.now()
    return (now - datetime.timedelta(hours=reset_hour)).date()


def gift_plan(inv, cookable, missing=(), gifted=()):
    """По одному подарку на соседа: обожает (есть) → обожает (приготовить) → нравится (есть) → нравится (приготовить).
    Именинники — первыми; один и тот же экземпляр предмета двум соседям не отдаём."""
    today = game_day().strftime("%m-%d")
    left = dict(inv)
    rows = gifts.suggest(inv, cookable, missing)
    rows.sort(key=lambda g: (g["birthday"] != today, not g["love_have"] and not g["love_cook"]))
    plan = []
    for g in rows:
        entry = {"neighbor": g["name"], "birthday_today": g["birthday"] == today, "gifted": g["name"] in gifted}
        choice = None
        for kind, key in (("love", "love_have"), ("love", "love_cook"), ("like", "like_have"), ("like", "like_cook")):
            for x in sorted(g[key], key=lambda x: -left.get(x["name"], 0)):
                if key.endswith("_have") and left.get(x["name"], 0) <= 0:
                    continue
                choice = {"name": x["name"], "verdict": kind, "cook": key.endswith("_cook"), "why": x["why"]}
                break
            if choice:
                break
        if choice and not choice["cook"] and not entry["gifted"]:
            left[choice["name"]] -= 1
        entry["choice"] = choice
        plan.append(entry)
    return plan


def triage(inv, level=None, missing=(), learned=None):
    """Для каждого предмета: где он пригодится и что с ним разумнее сделать."""
    inv = {pc.canonical(n): c for n, c in inv.items() if c > 0 and not n.startswith("cloth:")}
    recipes = usable_recipes(level, missing, learned)
    status = {t["recipe"]["name"]: t for t in pc.cook(inv, level, missing)}
    cookable = [r for r in recipes if status[r["name"]]["picks"]]
    active = {n for n in gifts.NEIGHBORS if n not in missing}
    pitch = {}
    if PRICES_FILE.exists():
        pitch = json.loads(PRICES_FILE.read_text(encoding="utf-8")).get("pitch_and_profit", {}).get("requested_tags", {})
    out = []
    for name, cnt in inv.items():
        v = pc.ITEMS.get(name, {})
        cook_in = [r for r in cookable if any(pc.fits(name, s) for s in r["slots"])]
        any_recipe = [r for r in recipes if any(pc.fits(name, s) for s in r["slots"])]
        react = gifts.REACT.get(name, {})
        loves = [n for n in react.get("love", []) if n in active]
        likes = [n for n in react.get("like", []) if n in active and n not in react.get("dislike", [])]
        mat = compost.material(name)
        sell = v.get("sell") or 0
        aleo = [t for t in pitch if t in (v.get("tags") or [])] if pitch else []
        diy = DIY.get(name, [])
        if loves:
            rec = ("gift", f"подарить: обожает {', '.join(pc.ru(n) for n in loves)}")
        elif cook_in:
            rec = ("cook", f"для готовки: {pc.ru(cook_in[0]['name'])}" + (f" и ещё {len(cook_in) - 1}" if len(cook_in) > 1 else ""))
        elif diy and cnt <= SURPLUS:
            rec = ("craft", f"для мастерской: нужен в {len(diy)} рецептах (например «{diy[0]['ru'] or diy[0]['recipe']}»)")
        elif any_recipe and v.get("quality", 0) >= 2:
            rec = ("keep", "оставить: редкий ингредиент для рецептов")
        elif likes:
            rec = ("gift", f"подарить: нравится {', '.join(pc.ru(n) for n in likes[:3])}")
        elif mat and sell <= 5:
            rec = ("compost", f"в компостер ({compost.FERT_RU[mat['bar']]})" + (f"; для мастерской хватит и {SURPLUS}" if diy else ""))
        elif sell > 0:
            extra = max(0, cnt - SURPLUS) if diy else cnt
            rec = ("sell", f"продать Гленну: {sell * extra} Dough" + (f" (излишек {extra} шт., {SURPLUS} оставь для мастерской)" if diy else ""))
        elif mat:
            rec = ("compost", f"в компостер ({compost.FERT_RU[mat['bar']]})")
        else:
            rec = ("keep", "оставить")
        out.append({"name": name, "count": cnt, "kind": v.get("kind"), "quality": v.get("quality", 0),
                    "sell": sell, "value": sell * cnt, "rec": rec[0], "rec_text": rec[1],
                    "cook": [r["name"] for r in cook_in][:6], "recipes": len(any_recipe), "loves": loves, "likes": likes,
                    "compost": compost.FERT_RU[mat["bar"]] if mat else None, "aleo": aleo,
                    "diy": len(diy), "diy_example": (diy[0]["ru"] or diy[0]["recipe"]) if diy else None})
    order = {"gift": 0, "cook": 1, "craft": 2, "keep": 3, "sell": 4, "compost": 5}
    out.sort(key=lambda x: (order[x["rec"]], -x["value"]))
    return out
