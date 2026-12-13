"""Сводка изменений data/game: summary.py <старая папка> <новая папка>."""
import json
import sys
from pathlib import Path

LIMIT = 40


def load(d, f):
    p = Path(d) / f
    return json.loads(p.read_text()) if p.exists() else None


def show(title, rows):
    if not rows:
        return
    print(f"  {title} ({len(rows)}):")
    for r in rows[:LIMIT]:
        print("    " + r)
    if len(rows) > LIMIT:
        print(f"    … ещё {len(rows) - LIMIT}")


def compare(kind, old, new, fields):
    """old/new: {name: record с полем id}."""
    o_id = {v["id"]: n for n, v in old.items() if v.get("id")}
    n_id = {v["id"]: n for n, v in new.items() if v.get("id")}
    renamed = sorted(f"{o_id[i]} → {n_id[i]} (id {i})" for i in o_id.keys() & n_id.keys() if o_id[i] != n_id[i])
    ren_old = {o_id[i] for i in o_id.keys() & n_id.keys()}
    ren_new = {n_id[i] for i in o_id.keys() & n_id.keys()}
    added = sorted(f"{n} [{new[n].get('ru') or '-'}]" for n in new.keys() - old.keys() - ren_new)
    removed = sorted(n for n in old.keys() - new.keys() - ren_old)
    ru = sorted(f"{n}: {old[n].get('ru')} → {new[n].get('ru')}" for n in old.keys() & new.keys()
                if old[n].get("ru") != new[n].get("ru"))
    changed = []
    for n in sorted(old.keys() & new.keys()):
        d = [f"{f} {old[n].get(f)!r}→{new[n].get(f)!r}" for f in fields if old[n].get(f) != new[n].get(f)]
        if d:
            changed.append(f"{n}: " + "; ".join(d))
    print(f"{kind}: {len(old)} → {len(new)}")
    show("новые", added)
    show("удалены", removed)
    show("переименованы", renamed)
    show("RU-имя изменилось", ru)
    show("изменились поля", changed)
    return bool(added or removed or renamed or ru or changed)


def main():
    old_d, new_d = sys.argv[1], sys.argv[2]
    any_change = False
    oi, ni = load(old_d, "items.json") or {}, load(new_d, "items.json")
    any_change |= compare("Предметы", oi, ni, ("category", "type", "quality", "sell", "tags", "tab", "group"))
    orc = {r["name"]: r for r in load(old_d, "recipes.json") or []}
    nrc = {r["name"]: r for r in load(new_d, "recipes.json")}
    any_change |= compare("Рецепты", orc, nrc, ("category", "kitchen", "level", "quality", "strength", "effect",
                                                "sell", "released", "slots", "how_to_get"))
    for f in ("compost.json", "gifts.json", "prices.json", "diy_uses.json", "tags_ru.json"):
        o, n = (Path(old_d) / f), (Path(new_d) / f)
        if not o.exists() or o.read_bytes() != n.read_bytes():
            print(f"{f}: {'новый файл' if not o.exists() else 'изменился'}")
            any_change = True
    og, ng = load(old_d, "gifts.json"), load(new_d, "gifts.json")
    if og and og != ng:
        ok, nk = set(og["neighbors"]), set(ng["neighbors"])
        show("соседи: новые", sorted(nk - ok))
        show("соседи: удалены", sorted(ok - nk))
    old_icons = {p.name for p in (Path(old_d) / "icons").glob("*.png")}
    new_icons = sorted(p.name for p in (Path(new_d) / "icons").glob("*.png") if p.name not in old_icons)
    if new_icons:
        print(f"Новые иконки: {len(new_icons)}")
        any_change = True
    no_icon = sorted(n for n, v in ni.items() if not v.get("icon"))
    show("Предметы без иконки", no_icon)
    om, nm = load(old_d, "meta.json"), load(new_d, "meta.json")
    print(f"Версия данных: {om} → {nm}" if om != nm else f"Версия данных: {nm}")
    if not any_change:
        print("Изменений в данных нет.")


if __name__ == "__main__":
    main()
