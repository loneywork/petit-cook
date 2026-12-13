"""Подбор партии для компостера по модели из клиента игры (data/game/compost.json, см. research/compost/REPORT.md).

- У каждого предмета очки N (Vigor → «Суперкачество»/QualityPro), P (Growth → «Суперскорость»/FastGro),
  K (Yield → «Крупноплод»/YieldBoost) и «вес» score; всё по рангу предмета.
- Мешков: ступени по сумме score (меньше 7 → 2, от 7 → 10, дальше 15, 20, … до потолка уровня фермерства).
- Тип каждого мешка: веса 5000 / 2500 / 2500; QualityPro +2000, если N ≥ 8 и K ≥ 2; FastGro +2000, если P ≥ 6 и K ≥ 2
  (если выполнены оба условия, бонус получает только QualityPro — более высокий приоритет).
"""
import json

from recognize import DATA

C = json.loads((DATA / "game" / "compost.json").read_text(encoding="utf-8"))
ITEMS = {x["name"]: x for x in C["items"]}
BARS = ("yield", "vigor", "maturity")
FERT = {"yield": "YieldBoost", "vigor": "QualityPro", "maturity": "FastGro"}
FERT_RU = {"yield": "«Крупноплод»", "vigor": "«Суперкачество»", "maturity": "«Суперскорость»"}
UNLOCK_LEVEL = {"yield": 3, "vigor": 4, "maturity": 6}
KIND_RU = {"fish": "рыба", "insect": "насекомое", "shore creature": "житель берега", "beach find": "находка с пляжа",
           "grass": "трава", "shrub": "куст", "tree": "дерево", "mushroom": "гриб", "crop produce": "урожай",
           "fruit (food)": "фрукт", "flower": "цветок", "wood": "древесина", "ore": "руда", "tree sap": "смола",
           "mysterious dish": "неудачное блюдо", "withered plant": "засохшее растение"}
BAR_OF = {"yield": "k", "vigor": "n", "maturity": "p"}


def material(name):
    x = ITEMS.get(name)
    if not x:
        return None
    vals = {"vigor": x["n"], "maturity": x["p"], "yield": x["k"]}
    return {"kind": x.get("category"), "bar": max(vals, key=vals.get), "points": max(vals.values()),
            "n": x["n"], "p": x["p"], "k": x["k"], "score": x["score"], "tier": x.get("rank", 0)}


def tiers(level):
    return C["tiers_by_plantlevel"][str(max(1, min(13, int(level or 1))))]


def bags_for(score, level):
    t = tiers(level)
    bags = 2
    for row in t["score_to_bags"]:
        if score >= row["score_min"]:
            bags = row["bags"][0]
    bags = min(bags, t["cap"])
    minutes = next((r["minutes"] for r in t["time"] if r["num_max"] >= bags), None)
    return bags, minutes


def weights(N, P, K):
    w = {"yield": 5000, "vigor": 2500, "maturity": 2500}
    if N >= 8 and K >= 2:
        w["vigor"] += 2000
    elif P >= 6 and K >= 2:
        w["maturity"] += 2000
    s = sum(w.values())
    return {b: v / s for b, v in w.items()}


def plan(inv, target, size=50, keep=0, no_rare=True, protected=(), level=6):
    pool = {}
    for name, cnt in inv.items():
        m = material(name)
        if not m or name in protected or (no_rare and m["tier"] >= 2):
            continue
        if cnt - keep > 0:
            pool[name] = (cnt - keep, m)
    picks, tot = {}, {"n": 0.0, "p": 0.0, "k": 0.0, "score": 0.0}

    def count():
        return sum(picks.values())

    def add(name, n=1):
        free, m = pool[name]
        n = min(n, free - picks.get(name, 0), size - count())
        if n <= 0:
            return 0
        picks[name] = picks.get(name, 0) + n
        for key in tot:
            tot[key] += m[key] * n
        return n

    def allowed(m):
        """Не ломаем условия бонуса цели."""
        if target == "maturity":
            return tot["n"] + m["n"] < 8
        if target == "yield":
            return m["k"] == 0 or tot["k"] + m["k"] < 2
        return True

    def fill(cond, key, value_key):
        for name, (free, m) in sorted(pool.items(), key=lambda t: (-t[1][1][value_key], -t[1][0])):
            while not cond() and m[value_key] > 0 and allowed(m) and add(name):
                pass
            if cond():
                return True
        return cond()

    ok = True
    if target in ("vigor", "maturity"):
        ok &= fill(lambda: tot["k"] >= 2, "k", "k")
        if target == "vigor":
            ok &= fill(lambda: tot["n"] >= 8, "n", "n")
        else:
            ok &= fill(lambda: tot["p"] >= 6, "p", "p")
    goal = tiers(level)["score_to_bags"][-1]["score_min"]
    # добираем «вес» партии до потолка мешков: сначала самые весомые и многочисленные из разрешённых
    for name, (free, m) in sorted(pool.items(), key=lambda t: (-t[1][1]["score"], -t[1][0])):
        while tot["score"] < goal and count() < size and allowed(m) and add(name):
            pass
    bags, minutes = bags_for(tot["score"], level)
    share = weights(tot["n"], tot["p"], tot["k"])
    return {
        "picks": [{"name": n, "count": c, **pool[n][1]} for n, c in sorted(picks.items(), key=lambda t: -t[1])],
        "count": count(), "totals": {"vigor": tot["n"], "maturity": tot["p"], "yield": tot["k"]},
        "score": tot["score"], "score_goal": goal, "bags": bags, "minutes": minutes, "cap": tiers(level)["cap"],
        "shares": {b: round(100 * v) for b, v in share.items()}, "expected": round(bags * share[target]),
        "bonus_ok": ok, "available": sum(f for f, _ in pool.values()),
    }
