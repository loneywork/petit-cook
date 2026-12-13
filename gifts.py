"""Подарки соседям по данным клиента (data/game/gifts.json, собран из BNpcEmotionCfg / BIdCfg.tag_*).

«Обожает» — конкретные предметы, «нравится»/«не нравится» — теги предмета. Реакция каждого соседя на каждый предмет
уже посчитана в item_reactions; если предмет и любим, и нелюбим по тегам, считаем его нелюбимым (так безопаснее).
Дарить можно один подарок в сутки каждому соседу; нелюбимый сосед возвращает.
"""
import json

from recognize import DATA

G = json.loads((DATA / "game" / "gifts.json").read_text(encoding="utf-8"))
REACT = G["item_reactions"]
INFO = G["item_info"]
TAG_RU = {}
for t in G["meta"]["tag_ids"].values():
    if t.get("label_ru"):
        TAG_RU[t["label_en"]] = t["label_ru"]
        if t.get("wiki_alias"):
            TAG_RU[t["wiki_alias"]] = t["label_ru"]
NEIGHBORS = {n: v for n, v in G["neighbors"].items() if v.get("gifts_active_1_0")}


def reaction(name, neighbor):
    r = REACT.get(name)
    if not r:
        return None
    for verdict in ("dislike", "love", "like"):
        if neighbor in r.get(verdict, []):
            return verdict
    return None


def why(name, neighbor, verdict):
    """Какие теги предмета совпали с предпочтениями соседа."""
    tags = set((INFO.get(name) or {}).get("in_game_tags") or [])
    pref = NEIGHBORS[neighbor]["likes" if verdict == "like" else "dislikes"] if verdict in ("like", "dislike") else []
    return sorted(tags & set(pref))


def suggest(inv, cookable, missing_neighbors=()):
    out = []
    for n, v in NEIGHBORS.items():
        if n in missing_neighbors:
            continue
        res = {"name": n, "birthday": v.get("birthday"), "loves": v.get("loves") or [],
               "likes": v.get("likes") or [], "dislikes": v.get("dislikes") or [],
               "love_have": [], "like_have": [], "love_cook": [], "like_cook": [], "dislike_have": []}
        for name, cnt in inv.items():
            verdict = reaction(name, n)
            if verdict:
                res[f"{verdict}_have"].append({"name": name, "count": cnt, "why": why(name, n, verdict)})
        for name in cookable:
            if name in inv:
                continue
            verdict = reaction(name, n)
            if verdict in ("love", "like"):
                res[f"{verdict}_cook"].append({"name": name, "why": why(name, n, verdict)})
        res["like_have"].sort(key=lambda x: -x["count"])
        out.append(res)
    return out
