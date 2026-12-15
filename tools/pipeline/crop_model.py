"""Модель урожая Petit Planet по таблицам клиента (BCrop*Cfg). Используют build_crops.py и research/crops/layouts.py.

Что точно из таблиц, а что выведено — research/crops/REPORT.md. Неизвестные места — параметры:
  rank2  "add"   — веса «Наливной»/«Удивительной» от соседей прибавляются к броску ранга (по умолчанию);
         "split" — они только делят rank2weight между Наливной и Удивительной;
  regrow "full"  — 2-й и 3-й сбор оцениваются как первый (по умолчанию); "one" — только по одной стадии.
Соседи — 8 клеток вокруг (3×3, «nine box»); «Сказочная» требует квадрат 2×2 с Наливной и Удивительной того же вида.
"""
import random

TIERS = ("small", "normal", "alien", "giant", "king")
FERTS = {None: None, "yield": 20080, "quality": 20081, "fast": 20082}


def _bars(rows, key):
    return sorted(rows, key=lambda r: r.get(key, 0))


class Tables:
    def __init__(self, excel):
        self.plants = {p["seedid"]: p for p in excel("BCropPlantCfg")}
        self.fruits = {f["fruitplantid"]: f for f in excel("BCropFruitCfg")}
        self.rank = {}
        for r in excel("BCropRankCfg"):
            self.rank.setdefault(r["seedid"], []).append(r)
        self.qty = {}
        for r in excel("BCropFruitQuantityCfg"):
            self.qty.setdefault(r["seedid"], []).append(r)
        self.insect = {r["seedid"]: [tuple(map(int, x.split(":"))) for x in r["pointbartoweights"].split(",")]
                       for r in excel("BCropInsectCfg")}
        self.grade = {g["id"]: g for g in excel("BCropGradeCfg")}
        self.const = excel("BCropConstantCfg")[0]
        self.templates = {t["id"]: t for t in excel("BCropMutantTemplateCfg")}
        self.mutants = {}
        for m in excel("BCropMutantCfg"):
            self.mutants.setdefault(m["seedid"], []).append(m)
        self.check = sorted(excel("BCropMutantCheckCfg"), key=lambda r: r.get("commonnum", 0))
        g = self.grade
        self.pts = {  # очки за стадию / разово (BCropGradeCfg)
            "watered": g[2]["rankpoint"], "unwatered": g[1]["rankpoint"], "insect": g[3]["rankpoint"],
            "friend_water": g[15]["rankpoint"], "friend_deworm": g[16]["rankpoint"],
            "quality": g[20]["rankpoint"], "fast": g[24]["rankpoint"],
            "q_watered": g[2]["quantitypoint"], "q_yield": g[21]["quantitypoint"],
            "giant_ge3": g[4]["giantweight"], "giant_per_same": g[12]["giantweight"],
            "alien_per_diff": g[17]["alienweight"], "alien_fert": g[18]["alienweight"],
            "alien_cap": self.const["extraalienweightlimitperstage"],
            "ins_unwatered": g[1]["insectpoint"], "ins_diff_ge3": g[5]["insectpoint"],
            "ins_per_same": g[12]["insectpoint"], "ins_per_same_infested": g[9]["insectpoint"],
        }

    def stages(self, seed):
        return len(self.plants[seed]["stageseedlingidlist"])

    def regrow_stages(self, seed):
        p = self.plants[seed]
        lst = p.get("nonfirstroundseedlingidlist")
        return len(lst) - p.get("nonfirstroundstage", 0) if lst else 0

    def rounds(self, seed):
        return self.plants[seed]["growthround"]

    def rank_row(self, seed, points):
        row = None
        for r in _bars(self.rank[seed], "rankpointbar"):
            if points >= r.get("rankpointbar", 0):
                row = r
        return row

    def qty_expect(self, seed, points):
        row = None
        for r in _bars(self.qty[seed], "quantitypointbar"):
            if points >= r.get("quantitypointbar", 0):
                row = r
        w = row["quantityweightlist"]
        return sum((i + 1) * x for i, x in enumerate(w)) / sum(w)

    def insect_chance(self, seed, points):
        ch = 0
        for bar, w in self.insect[seed]:
            if points >= bar:
                ch = w / 10000
        return ch

    def mutant_rate(self):
        """Доля Радужных среди «Сказочных» при счётчике подряд обычных (гарант на 5-й): долгосрочная и по шагам."""
        p = [r.get("mutantweight", 0) / (r.get("mutantweight", 0) + r.get("commonweight", 0)) for r in self.check]
        exp, surv = 0.0, 1.0
        for x in p:
            exp += surv
            surv *= 1 - x
        return 1 / exp, p


def care_points(T, seed, n_stages, fert=None, friend=0, watered=True, skipped=0):
    P = T.pts
    rank = n_stages * (P["watered"] if watered else P["unwatered"]) + min(friend, n_stages) * P["friend_water"]
    qty = n_stages * P["q_watered"] if watered else 0
    if fert == "quality":
        rank += P["quality"]
    if fert == "fast" and skipped:
        rank += P["fast"]
    if fert == "yield":
        qty += P["q_yield"]
    return rank, qty


def tier_probs(T, seed, same, diff, n_stages, fert=None, friend=0, watered=True, king_ok=0.0, rank2="add",
               skipped=0):
    """Вероятности small/normal/alien/giant/king для одного сбора при данных соседях."""
    P = T.pts
    rank_pts, qty_pts = care_points(T, seed, n_stages, fert, friend, watered, skipped)
    row = T.rank_row(seed, rank_pts)
    w0, w1, w2 = row.get("rank0weight", 0), row.get("rank1weight", 0), row.get("rank2weight", 0)
    w3 = row.get("rank3weight", 0) if row.get("isrank3enable") else 0
    st = n_stages + skipped
    G = st * ((P["giant_ge3"] if same >= 3 else 0) + P["giant_per_same"] * same)
    A = st * min(P["alien_cap"], P["alien_per_diff"] * diff + (P["alien_fert"] if diff >= 1 and fert else 0))
    base_g = T.plants[seed].get("giantbaseweight", 1)
    gs = (base_g + G) / (base_g + G + A)
    giant, alien = w2 * gs, w2 * (1 - gs)
    if rank2 == "add" and w2:
        giant, alien = giant + G, alien + A

    def norm(k3):
        tot = w0 + w1 + giant + alien + k3
        return {"small": w0 / tot, "normal": w1 / tot, "alien": alien / tot, "giant": giant / tot, "king": k3 / tot}

    with_k, no_k = norm(w3), norm(0)
    pr = {t: king_ok * with_k[t] + (1 - king_ok) * no_k[t] for t in TIERS}
    return pr, T.qty_expect(seed, qty_pts), with_k["king"]


def mutant_variants(T, seed, colour_counts):
    """Вероятности 4 Радужных вариантов: вес base, +boost, если соседей с любым тегом из tagorlist ≥ threshold."""
    out = []
    for m in sorted(T.mutants.get(seed, []), key=lambda m: m["id"]):
        t = T.templates[m["templateid"]]
        tags = m["tagorlist"].split(",")
        n = max(colour_counts.get(x, 0) for x in tags)
        out.append((m, t["baseweight"] + (t["tagboostweight"] if n >= t["tagthreshold"] else 0)))
    tot = sum(w for _, w in out)
    return [(m, w / tot) for m, w in out]


# ---------- поля ----------

def neigh(grid, r, c):
    for dr in (-1, 0, 1):
        for dc in (-1, 0, 1):
            if (dr or dc) and 0 <= r + dr < len(grid) and 0 <= c + dc < len(grid[0]):
                yield r + dr, c + dc


def crop_of(ch):
    """'A'..'Z' — культура; 'p'/'s' — «маяк» (стоящая неубранной Наливная / Удивительная культуры A); прочее — пусто."""
    if ch in "ps":
        return "A"
    return ch if ch.isalpha() and ch.isupper() else None


def counts(grid, r, c):
    me = crop_of(grid[r][c])
    same = diff = 0
    for rr, cc in neigh(grid, r, c):
        o = crop_of(grid[rr][cc])
        if o is None:
            continue
        if o == me:
            same += 1
        else:
            diff += 1
    return same, diff


def squares(grid, r, c):
    for r0 in (r - 1, r):
        for c0 in (c - 1, c):
            if 0 <= r0 and 0 <= c0 and r0 + 1 < len(grid) and c0 + 1 < len(grid[0]):
                yield [(r0 + i, c0 + j) for i in (0, 1) for j in (0, 1) if (r0 + i, c0 + j) != (r, c)]


def beacon_ok(grid, r, c):
    me = crop_of(grid[r][c])
    for sq in squares(grid, r, c):
        if me == "A" and any(grid[a][b] == "p" for a, b in sq) and any(grid[a][b] == "s" for a, b in sq):
            return True
    return False


class Crop:
    """Культура в модели: цены и параметры роста по seedid."""

    def __init__(self, T, seed, prices):
        self.T, self.seed = T, seed
        p = T.plants[seed]
        self.stages, self.rounds, self.regrow = T.stages(seed), T.rounds(seed), T.regrow_stages(seed)
        by_tag, self.multi, self.plant_of = {}, {}, {}
        for pid, fid in zip(p["fruitplantidlist"], p["fruitidlist"]):
            tag = T.fruits[pid]["tag"].replace("CROP_TAG_", "").lower()
            by_tag.setdefault(tag, []).append(fid)
            self.multi.setdefault(tag, T.fruits[pid].get("fruitlimit") != 1)
            self.plant_of[fid] = pid
        self.ids = {"small": by_tag["small"][0], "normal": by_tag["normal"][0], "alien": by_tag["alien"][0],
                    "giant": by_tag["giant"][0], "king": by_tag["king"][0]}
        self.radiant = by_tag["king"][1:]
        self.price = {t: prices.get(i, 0) for t, i in self.ids.items()}
        self.radiant_price = [prices.get(i, 0) for i in self.radiant]

    def cycle(self, fert=None):
        """(дней на цикл посадки, список (стадий, пропущено) по сборам)."""
        first = self.stages - (1 if fert == "fast" and self.stages > 1 else 0)
        rounds = [(first, self.stages - first)] + [(self.regrow, 0)] * (self.rounds - 1)
        return sum(s for s, _ in rounds), rounds

    def harvest_value(self, pr, q, radiant=None):
        v = 0.0
        for t in TIERS:
            price = self.price[t]
            if t == "king" and radiant:
                rate, avg = radiant
                price = (1 - rate) * price + rate * avg
            v += pr[t] * price * (q if self.multi[t] else 1)
        return v


def eval_layout(T, crops, grid, fert=None, friend=0, rank2="add", regrow="full", king="beacon", radiant=None,
                trials=400, seed_cost=2, rng=None):
    """Средний доход поля (Dough на клетку-грядку в день) и доли грейдов.

    crops: {'A': Crop, 'B': Crop, ...}; king: "none" | "beacon" (только маяки p/s) | "chain" (ещё и созревшие в тот же
    день соседи, если сервер обрабатывает грядки по очереди — Монте-Карло).
    """
    rng = rng or random.Random(1)
    cells = [(r, c) for r in range(len(grid)) for c in range(len(grid[0])) if crop_of(grid[r][c])]
    prod = [(r, c) for r, c in cells if grid[r][c] not in "ps"]
    nb = {rc: counts(grid, *rc) for rc in cells}
    total = {t: 0.0 for t in TIERS}
    income = harvests = pests = bags = 0.0
    for r, c in prod:
        cr = crops[crop_of(grid[r][c])]
        same, diff = nb[(r, c)]
        days, rounds = cr.cycle(fert)
        P = T.pts
        ins_pts = P["ins_per_same"] * same + (P["ins_diff_ge3"] if diff >= 3 else 0)
        pests += T.insect_chance(cr.seed, ins_pts)
        for i, (n, skipped) in enumerate(rounds):
            eff_n = n if (i == 0 or regrow == "one") else cr.stages
            f = fert if (fert != "fast" or (i == 0 and skipped)) else None
            bags += (1 if f else 0) / days
            kp = 1.0 if (king == "beacon" and beacon_ok(grid, r, c)) else 0.0
            if king == "chain":
                kp = 1.0 if beacon_ok(grid, r, c) else _chain_p(T, crops, grid, r, c, nb, f, friend, rank2,
                                                                 eff_n, skipped, trials, rng)
            pr, q, _ = tier_probs(T, cr.seed, same, diff, eff_n, f, friend, True, kp, rank2, skipped)
            rad = radiant(cr) if radiant else None
            income += cr.harvest_value(pr, q, rad) / days
            for t in TIERS:
                total[t] += pr[t] / days
            harvests += 1 / days
        income -= seed_cost / days
    n = len(cells)
    return {"per_cell_day": income / n, "harvests_per_cell_day": harvests / n, "bags_per_cell_day": bags / n,
            "share": {t: (total[t] / harvests if harvests else 0) for t in TIERS},
            "pest_per_stage": pests / max(1, len(prod)), "cells": n, "producers": len(prod)}


_chain_cache = {}


def _chain_p(T, crops, grid, r, c, nb, fert, friend, rank2, n, skipped, trials, rng):
    """Вероятность, что к созреванию клетки (r, c) в одном из её квадратов 2×2 уже созрели Наливная и Удивительная
    того же вида (все грядки созревают в один день и обрабатываются в случайном порядке)."""
    key = (tuple(grid), crops[crop_of(grid[r][c])].seed, r, c, fert, friend, rank2, n, skipped)
    if key in _chain_cache:
        return _chain_cache[key]
    me = crop_of(grid[r][c])
    region = {(a, b) for sq in squares(grid, r, c) for a, b in sq if crop_of(grid[a][b]) == me and grid[a][b] not in "ps"}
    ok = 0
    for _ in range(trials):
        state = {}
        order = list(region) + [(r, c)]
        rng.shuffle(order)
        for a, b in order:
            if (a, b) == (r, c):
                break
            s, d = nb[(a, b)]
            pr, _, _ = tier_probs(T, crops[me].seed, s, d, n, fert, friend, True, 0.0, rank2, skipped)
            x = rng.random()
            state[(a, b)] = "alien" if x < pr["alien"] else "giant" if x < pr["alien"] + pr["giant"] else "x"
        for sq in squares(grid, r, c):
            tags = {state.get(rc) for rc in sq if crop_of(grid[rc[0]][rc[1]]) == me}
            if "alien" in tags and "giant" in tags:
                ok += 1
                break
    _chain_cache[key] = ok / trials
    return ok / trials
