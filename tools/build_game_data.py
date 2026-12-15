"""Собирает data/game/* из промежуточных файлов пайплайна (build/, см. tools/update_data.sh).

Входы (build/<этап>/, собираются скриптами tools/pipeline/*):
  database/{items,creatures}.json        — все предметы и существа v1.0, вкладки инвентаря
  tags/client_items.json, client_recipes.json, client_tags.json — игровые теги и слоты рецептов из клиента
  recipes/recipes.json                   — 166 блюд: RU, категории, уровень, сила, эффект, как получить
  compost/compost.json, gifts/gifts.json, prices/prices.json
  datamine/tags.json (RU-имена тегов), datamine/recipes_diy.json (верстак)
  ru/ru.json                             — RU-имена (запасной вариант)
  catalog/catalog.json                   — каталог всех живых предметов (build_catalog.py)
  flowers/flowers.json                   — цветы, скрещивание и мутации урожая (build_flowers.py)
  i18n/<lang>.json                       — названия и тексты игры на 15 языках (build_i18n.py)
  icons/<id>.png                         — иконки новых id (icons.py, build_catalog.py)
Выход (--out, по умолчанию data/game): items, recipes, compost, gifts, prices, diy_uses, tags_ru, catalog, flowers, meta .json,
i18n/<lang>.json и icons/<id>.png. Иконки из --prev (по умолчанию data/game/icons) переносятся как есть.
"""
import argparse
import json
import shutil
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "pipeline"))
from common import BUILD, GAME, version  # noqa: E402

QUALITY = {"Common": 0, "Gray": 0, "Uncommon": 1, "Green": 1, "Rare": 2, "Purple": 2, "Stellar": 3, "Gold": 3}
KIND = {"Creatures": "creature", "Food": "food", "Materials": "material", "Farming Backpack": "farming",
        "Flower Plant": "plant", "Crop Plants": "plant", "Plant Saplings": "plant", "Flower Seeds": "seed",
        "Plant Seeds": "seed", "Crop Seeds": "seed", "Composter": "farming"}
MIRACLE_PARADE_UNRELEASED = "Not on Miracle Parade"


def load(p):
    return json.loads(Path(p).read_text())


def build_items(icons):
    db = load(BUILD / "database/items.json") + load(BUILD / "database/creatures.json")
    tags = load(BUILD / "tags/client_items.json")
    ru_fallback = load(BUILD / "ru/ru.json")
    items = {}
    for x in db:
        name = x["name"]
        kind = "dish" if x.get("category") == "Dish" else KIND.get(x.get("inventory_tab"), "other")
        icon = f"{x['id']}.png"
        if not (icons / icon).exists() and (BUILD / "icons" / icon).exists():
            shutil.copyfile(BUILD / "icons" / icon, icons / icon)
        if not (icons / icon).exists():
            icon = None
        t = tags.get(name, {})
        items[name] = {
            "id": x["id"], "ru": x.get("name_ru") or ru_fallback.get(name), "aliases": x.get("aliases") or [],
            "category": x.get("category"), "type": x.get("type"), "group": x.get("group"),
            "tab": x.get("inventory_tab"), "kind": kind,
            "quality": QUALITY.get(x.get("quality") or "", 0), "quality_name": x.get("quality"),
            "tags": sorted(t.get("tags_en", [])), "sell": x.get("sell_price"), "icon": icon,
        }
    return items


def norm_slot(slot, items_by_id):
    if "alternatives" in slot:
        return {"alts": [{"tags": a["tags"], "quality": a["quality"]} for a in slot["alternatives"]], "expr": slot.get("expr")}
    name = slot.get("item") or items_by_id.get(slot.get("item_id"))
    return {"item": name}


def build_recipes(items):
    by_id = {v["id"]: k for k, v in items.items()}
    client = {r["id"]: r for r in load(BUILD / "tags/client_recipes.json")}
    out = []
    for r in load(BUILD / "recipes/recipes.json"):
        c = client.get(r.get("recipe_id"))
        slots = [norm_slot(s, by_id) for s in c["slots"]] if c else []  # Miracle Feast / Mysterious — состава нет
        out.append({
            "name": r["name"], "ru": r.get("ru"), "aliases": r.get("aliases") or [], "id": r.get("game_id"),
            "category": r["category"], "kitchen": r.get("kitchenware"), "level": r.get("cook_level"),
            "quality": r.get("quality"), "strength": r.get("strength"), "effect": r.get("effect"),
            "effect_chance": r.get("effect_chance"), "sell": r.get("sell_price"), "how_to_get": r.get("how_to_get"),
            "teacher": r.get("teacher_neighbor"), "description": r.get("description"), "dish_type": r.get("dish_type"),
            "taste": r.get("taste"), "released": MIRACLE_PARADE_UNRELEASED not in (r.get("notes") or ""),
            "icon": items.get(r["name"], {}).get("icon"), "slots": slots,
        })
    return out


def build_tag_names():
    """EN-имя тега (как в client_items.tags_en) → официальное RU-название из клиента."""
    client = load(BUILD / "tags/client_tags.json")
    derived = load(BUILD / "datamine/tags.json")
    out = {}
    for cn, t in client.items():
        en = t.get("display_name_en") or t.get("enum")
        ru = ((derived.get(cn) or {}).get("name") or {}).get("ru")
        if en and ru:
            out[en] = ru
    return out


def build_diy_uses():
    """Материал (EN) → рецепты верстака (BRecipeCfg), где он нужен: [{recipe, ru, qty}]."""
    out = defaultdict(list)
    for r in load(BUILD / "datamine/recipes_diy.json"):
        nm = r["name"] or {}
        for m in r["materials"]:
            mn = (m["name"] or {}).get("en")
            if mn:
                out[mn].append({"recipe": nm.get("en") or str(r["output"]), "id": r["output"], "ru": nm.get("ru"),
                                "qty": m["qty"]})
    return out


def build_catalog(out, icons):
    """build/catalog/catalog.json → out/catalog.json; иконки из build/icons, у записей без файла icon убирается."""
    cat = load(BUILD / "catalog/catalog.json")
    for e in cat["items"]:
        ic = e.get("icon")
        if ic and not (icons / ic).exists() and (BUILD / "icons" / ic).exists():
            shutil.copyfile(BUILD / "icons" / ic, icons / ic)
        if ic and not (icons / ic).exists():
            del e["icon"]
    (out / "catalog.json").write_text(json.dumps(cat, ensure_ascii=False, separators=(",", ":")))
    return cat


def write(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=GAME)
    ap.add_argument("--prev", type=Path, default=GAME, help="откуда взять уже имеющиеся иконки")
    a = ap.parse_args()
    icons = a.out / "icons"
    if a.out.resolve() != a.prev.resolve() and (a.prev / "icons").exists():
        shutil.copytree(a.prev / "icons", icons, dirs_exist_ok=True)
    icons.mkdir(parents=True, exist_ok=True)
    # одежда пока собирается отдельно (tools/import_clothing.py) — переносим из прежнего data/game
    if a.out.resolve() != a.prev.resolve() and (a.prev / "clothing.json").exists():
        shutil.copyfile(a.prev / "clothing.json", a.out / "clothing.json")
    items = build_items(icons)
    recipes = build_recipes(items)
    write(a.out / "tags_ru.json", build_tag_names())
    for stage, f in (("compost", "compost.json"), ("gifts", "gifts.json"), ("prices", "prices.json"), ("flowers", "flowers.json")):
        shutil.copyfile(BUILD / stage / f, a.out / f)
    write(a.out / "diy_uses.json", build_diy_uses())
    write(a.out / "items.json", items)
    write(a.out / "recipes.json", recipes)
    cat = build_catalog(a.out, icons)
    (a.out / "i18n").mkdir(exist_ok=True)
    for f in sorted((BUILD / "i18n").glob("*.json")):
        if f.name != "coverage.json":
            shutil.copyfile(f, a.out / "i18n" / f.name)
    meta = version()
    (a.out / "meta.json").write_text(json.dumps({"build": meta.get("build"), "dataRevision": meta.get("dataRevision"),
                                                 "resRevision": meta.get("resRevision")}, indent=1))
    print("items", len(items), "with icon", sum(1 for v in items.values() if v["icon"]), "recipes", len(recipes),
          "catalog", len(cat["items"]), "with icon", sum(1 for e in cat["items"] if e.get("icon")))


if __name__ == "__main__":
    main()
