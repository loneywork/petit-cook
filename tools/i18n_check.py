"""Проверка переводов: static/i18n/<lang>.json против en.json и покрытие игровых строк data/game/i18n.

  python3 tools/i18n_check.py          # сводка по всем языкам; код выхода 1 при ошибках
Ошибки: нет ключа, лишний ключ, другие {параметры}/{@термины}/HTML-теги, неизвестный {@термин}, кириллица не в ru;
формы множественного числа: у объекта форм есть все категории CLDR языка, строка «{n} сущ.» в языке с формами — объект
(кроме NOUN_OK); игровые сезоны и среды обитания в CJK/тайском переведены (нет латиницы, в CHS/CHT — 春夏秋冬).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI = ROOT / "static" / "i18n"
GAME = ROOT / "data" / "game" / "i18n"
LANGS = ("en", "ru", "chs", "cht", "jp", "kr", "de", "fr", "es", "pt", "it", "id", "th", "tr", "vi")


# категории CLDR (cardinal) по языкам; остальным языкам хватает other
CATS = {"en": {"one", "other"}, "de": {"one", "other"}, "tr": {"one", "other"}, "ru": {"one", "few", "many", "other"},
        "fr": {"one", "many", "other"}, "es": {"one", "many", "other"}, "pt": {"one", "many", "other"}, "it": {"one", "many", "other"}}
# языки, где существительное после числа меняет форму (в tr/id/vi и CJK — нет)
NOUN_LANGS = ("en", "ru", "de", "fr", "es", "pt", "it")
# «{n} слово», где слово не зависит от числа: сокращения, прилагательные-наречия, неизменяемые термины
NOUN_OK = {"st.unsure", "unsure_pending", "tr.sell", "tr.sell_diy", "tr.compost_diy", "tr.cook_more", "hist_more", "cp_put",
           "cat_shown", "found_of", "cl_need", "src.manna", "hist_compost", "tri_diy", "cook_n", "cat_note", "show_all_n",
           "cp_done_sum", "cp_locked", "blocked.level", "src.chef", "src.bond", "need_lvl"}
SEASONS = {"Spring": "春", "Summer": "夏", "Autumn": "秋", "Winter": "冬"}


def plural_errs(lang, k, v, v_en):
    need = CATS.get(lang, {"other"})
    if isinstance(v, dict):
        return [f"{k}: нет форм {sorted(need - set(v))}"] if need - set(v) else []
    if lang in NOUN_LANGS and k not in NOUN_OK and re.search(r"\{n\}\s+(?!\{)[^\W\d_]{3,}", v):
        return [f"{k}: «{{n}} сущ.» без форм множественного числа"]
    return []


def game_errs(lang, game):
    s = game.get("s", {})
    out = []
    if lang in ("chs", "cht", "jp", "kr", "th"):
        for k in (*SEASONS, "InlandRiver", "Sea"):
            if re.search(r"[A-Za-z]", s.get(k, "")):
                out.append(f"игра s.{k}: не переведено ({s.get(k)})")
    if lang in ("chs", "cht"):
        out += [f"игра s.{k}: «{s.get(k)}» — не сезон" for k, c in SEASONS.items() if c not in s.get(k, "")]
    return out


def forms(v):
    return list(v.values()) if isinstance(v, dict) else [v]


def marks(s):
    return (sorted(set(re.findall(r"\{\w+\}", s))), sorted(set(re.findall(r"</?\w+>", s))))


def main():
    en = json.loads((UI / "en.json").read_text(encoding="utf-8"))
    terms = set(json.loads((GAME / "en.json").read_text(encoding="utf-8"))["term"])
    bad = 0
    for lang in LANGS:
        f = UI / f"{lang}.json"
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        errs = []
        missing = [k for k in en if not k.startswith("_") and k not in d]
        extra = [k for k in d if k not in en]
        for k, v in d.items():
            if k not in en or k.startswith("_"):
                continue
            for s in forms(v):
                p_en = set().union(*(set(marks(x)[0]) for x in forms(en[k])))
                p, tags = marks(s)
                if set(p) - p_en:
                    errs.append(f"{k}: лишние параметры {sorted(set(p) - p_en)}")
                if tags != marks(forms(en[k])[0])[1]:
                    errs.append(f"{k}: HTML-теги {tags} ≠ {marks(forms(en[k])[0])[1]}")
                for t in re.findall(r"\{@(?:nb:|rank:)?([\w ]+)\}", s):
                    if not re.match(r"(nb|rank):", t) and t not in terms and not re.search(r"\{@(nb|rank):" + re.escape(t), s):
                        errs.append(f"{k}: неизвестный термин {{@{t}}}")
                if lang != "ru" and re.search(r"[\u0400-\u04FF]", s):
                    errs.append(f"{k}: кириллица")
            errs += plural_errs(lang, k, v, en[k])
        game = json.loads((GAME / f"{lang}.json").read_text(encoding="utf-8")) if (GAME / f"{lang}.json").exists() else {}
        errs += game_errs(lang, game)
        game_en = json.loads((GAME / "en.json").read_text(encoding="utf-8"))
        cov = " ".join(f"{s} {100 * len(game.get(s, {})) / max(1, len(game_en.get(s, {}))):.0f}%" for s in ("n", "d", "term"))
        print(f"{lang}: интерфейс {len(en) - 1 - len(missing)}/{len(en) - 1}"
              + (f", нет {len(missing)}: {missing[:5]}" if missing else "")
              + (f", лишние: {extra[:5]}" if extra else "") + f" · игра: {cov}")
        for e in errs[:20]:
            print("   ", e)
        bad += len(errs) + len(extra) + (len(missing) if lang != "en" else 0)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
