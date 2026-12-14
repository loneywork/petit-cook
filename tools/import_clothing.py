"""Одежда → data/game/clothing.json + иконки + шаблоны вкладок (data/tab_glyphs).

Источники (исследования по датамайну live_1.0, папка research/ не в git):
  research/dressup/clothing.json       — правила: сдача в «Соседский гардероб», версии для соседей, размеры, источники
  research/clothing-icons/index.json   — иконки starcove по id, какие из них различимы для распознавания
  research/clothing-icons/glyphs/      — значки вкладок рюкзака для определения вкладки на скриншоте
Пока это разовый импорт; tools/build_game_data.py переносит clothing.json из прежнего data/game при обновлении.
"""
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
R = ROOT / "research"
GAME = ROOT / "data" / "game"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def ru_list(xs):
    return [x.get("ru") or x.get("en") for x in xs or [] if isinstance(x, dict)]


def main():
    rules = load(R / "dressup/clothing.json")
    icons_idx = {x["id"]: x for x in load(R / "clothing-icons/index.json")}
    sizes = {n["name"]["en"]: n.get("size") for n in rules["neighbors"]}
    nb_ru = {n["name"]["en"]: n["name"]["ru"] for n in rules["neighbors"]}
    by_id = {x["id"]: x for x in rules["items"]}
    out = {}
    (GAME / "icons").mkdir(parents=True, exist_ok=True)
    for x in rules["items"]:
        if not x.get("live"):
            continue
        ic = icons_idx.get(x["id"])
        icon = None
        if ic and (R / "clothing-icons" / ic["icon_file"]).exists():
            icon = f"{x['id']}.png"
            shutil.copyfile(R / "clothing-icons" / ic["icon_file"], GAME / "icons" / icon)
        versions = []
        for vid in x.get("neighbor_version_ids") or []:
            v = by_id.get(vid, {})
            versions.append({"id": vid, "sizes": v.get("neighbor_sizes") or [], "token_price": v.get("token_price"),
                             "wearable_by": [nb_ru.get(n["name"], n["name"]) for n in v.get("wearable_by") or []]})
        props = [p.get("key") for p in x.get("tag_property") or []]
        # Цена переработки (npcclothrecyclenum) бывает и у вещей, которые автомат не берёт. Проверено в игре 14.12:
        # с набором запретов 1 (биты 6,9,10) вещи сдаются, с наборами 7 (BFF/события/особые — биты 2,6,9,10,11)
        # и 15 (платные, награды за задания) — серые. Значит, сдачу запрещает бит 2 или 11.
        bits = set(x.get("forbidden_bits") or [])
        trade_ok = bool(x.get("can_trade_in")) and not ({2, 11} & bits)
        trade_reason = (x.get("trade_in_reason") or {}).get("ru")
        if x.get("can_trade_in") and not trade_ok:
            trade_reason = "Особая вещь (BFF-наряд, награда события или задания): автомат её не принимает"
        out[str(x["id"])] = {
            "id": x["id"], "en": x["name"]["en"], "ru": x["name"]["ru"], "kind": x.get("kind"),
            "slot": (x.get("slot") or {}).get("ru"), "rank": x.get("rank", 0), "rarity": (x.get("rarity") or {}).get("ru"),
            "icon": icon,
            # распознаём только вещи из рюкзака с собственной иконкой (копии для соседей рисуются так же, как оригинал)
            "recognize": bool(icon and ic and not ic.get("appearance") and not ic.get("same_icon_as")),
            "paid": "paid" in props,
            "sources": ru_list(x.get("sources")),
            "can_trade_in": trade_ok, "trade_in_tokens": x.get("trade_in_tokens"),
            "trade_uncertain": False,
            "trade_in_reason": trade_reason,
            "giftable": bool(x.get("giftable_to_neighbors")), "gift_reason": (x.get("gift_reason") or {}).get("ru"),
            "neighbor_versions": versions, "counts_for_unlock": bool(x.get("counts_for_wardrobe_unlock")),
            "player_version_id": x.get("player_version_id"),
            # у «одежды соседа» (kind == "neighbor"): размеры, цена в имидж-монетах и кому подходит
            "sizes": x.get("neighbor_sizes") or [], "token_price": x.get("token_price"),
            "wearable_by": [nb_ru.get(n["name"], n["name"]) for n in x.get("wearable_by") or []],
            "style": ru_list(x.get("style")), "color": ru_list(x.get("color")),
        }
    (GAME / "clothing.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    glyphs = ROOT / "data" / "tab_glyphs"
    if glyphs.exists():
        shutil.rmtree(glyphs)
    shutil.copytree(R / "clothing-icons" / "glyphs", glyphs)
    rec = sum(1 for v in out.values() if v["recognize"])
    print("clothing", len(out), "recognize", rec, "trade-in", sum(v["can_trade_in"] for v in out.values()),
          "counts_for_unlock", sum(v["counts_for_unlock"] for v in out.values()), "sizes", sizes)


if __name__ == "__main__":
    main()
