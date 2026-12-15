"""Одежда → data/game/clothing.json + иконки + шаблоны вкладок (data/tab_glyphs).

Названия, описания и подписи на всех языках — data/game/i18n (tools/pipeline/build_i18n.py); здесь только EN-ключи,
id источников (BSourceCfg) и коды причин.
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


def en_list(xs):
    return [x.get("en") for x in xs or [] if isinstance(x, dict) and x.get("en")]


# коды причин (тексты — static/i18n: trade.<код>, giftr.<код>)
TRADE_CODES = [("Neighbor clothing", "neighbor"), ("Paid item", "paid"), ("Appearance item", "appearance"),
               ("Trade-In gives", "tokens"), ("No trade-in value", "novalue")]
GIFT_CODES = [("Hairstyle/eyes", "appearance"), ("Neighbor clothing: give", "neighbor"),
              ("A neighbor version exists", "twin"), ("No neighbor version", "player"), ("Internal neighbor", "internal")]


def code(reason, table):
    en = (reason or {}).get("en") or ""
    return next((c for p, c in table if p in en), None)


def main():
    rules = load(R / "dressup/clothing.json")
    icons_idx = {x["id"]: x for x in load(R / "clothing-icons/index.json")}
    sizes = {n["name"]["en"]: n.get("size") for n in rules["neighbors"]}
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
                             "wearable_by": [n["name"] for n in v.get("wearable_by") or []]})
        props = [p.get("key") for p in x.get("tag_property") or []]
        # Цена переработки (npcclothrecyclenum) бывает и у вещей, которые автомат не берёт. Проверено в игре 14.12:
        # с набором запретов 1 (биты 6,9,10) вещи сдаются, с наборами 7 (BFF/события/особые — биты 2,6,9,10,11)
        # и 15 (платные, награды за задания) — серые. Значит, сдачу запрещает бит 2 или 11.
        bits = set(x.get("forbidden_bits") or [])
        trade_ok = bool(x.get("can_trade_in")) and not ({2, 11} & bits)
        trade_reason = code(x.get("trade_in_reason"), TRADE_CODES)
        if x.get("can_trade_in") and not trade_ok:
            trade_reason = "special"  # BFF-наряд, награда события или задания: автомат не принимает
        out[str(x["id"])] = {
            "id": x["id"], "en": x["name"]["en"], "kind": x.get("kind"),
            "slot": (x.get("slot") or {}).get("en"), "rank": x.get("rank", 0),
            "icon": icon,
            # распознаём только вещи из рюкзака с собственной иконкой (копии для соседей рисуются так же, как оригинал)
            "recognize": bool(icon and ic and not ic.get("appearance") and not ic.get("same_icon_as")),
            "paid": "paid" in props,
            "sources": [s["id"] for s in x.get("sources") or [] if isinstance(s, dict) and s.get("id")],
            "can_trade_in": trade_ok, "trade_in_tokens": x.get("trade_in_tokens"),
            "trade_uncertain": False,
            "trade_in_reason": trade_reason,
            "giftable": bool(x.get("giftable_to_neighbors")), "gift_reason": code(x.get("gift_reason"), GIFT_CODES),
            "neighbor_versions": versions, "counts_for_unlock": bool(x.get("counts_for_wardrobe_unlock")),
            "player_version_id": x.get("player_version_id"),
            # у «одежды соседа» (kind == "neighbor"): размеры, цена в имидж-монетах и кому подходит
            "sizes": x.get("neighbor_sizes") or [], "token_price": x.get("token_price"),
            "wearable_by": [n["name"] for n in x.get("wearable_by") or []],
            "style": en_list(x.get("style")), "color": en_list(x.get("color")),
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
