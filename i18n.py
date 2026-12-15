"""Языки: интерфейс — static/i18n/<lang>.json (ключ → строка), игра — data/game/i18n/<lang>.json (tools/pipeline/build_i18n.py).

Строка интерфейса может быть словарём форм множественного числа (CLDR: one/few/many/other) и содержать
{параметр}, {@термин} (официальный игровой термин из секции term), {@nb:Имя} (имя соседа) и {@rank:N} (качество). Чего нет в языке — берётся EN.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).parent
LANGS = ("en", "ru", "chs", "cht", "jp", "kr", "de", "fr", "es", "pt", "it", "id", "th", "tr", "vi")
UI_DIR = ROOT / "static" / "i18n"
GAME_DIR = ROOT / "data" / "game" / "i18n"


def lang_of(x):
    x = (x or "").lower()
    return x if x in LANGS else "en"


def _load(p):
    return json.loads(Path(p).read_text(encoding="utf-8")) if Path(p).exists() else {}


@lru_cache(None)
def game(lang):
    return _load(GAME_DIR / f"{lang}.json")


def g(lang, sec, k):
    """Игровая строка секции sec (n, d, nb, tag, gtag, src, rank, w, s, term); None, если нет и в EN."""
    k = str(k)
    return game(lang).get(sec, {}).get(k) or (game("en").get(sec, {}).get(k) if lang != "en" else None)


def _terms(lang, s):
    def sub(m):
        if m.group(1) == "nb:":
            return g(lang, "nb", m.group(2)) or m.group(2)
        if m.group(1) == "rank:":
            return g(lang, "rank", m.group(2)) or m.group(2)
        return g(lang, "term", m.group(2)) or m.group(0)
    return re.sub(r"\{@(nb:|rank:)?([\w ]+)\}", sub, s)


_UI = {}


def ui(lang):
    """Строки интерфейса языка lang поверх EN; перечитываются при изменении файлов (правка переводов без перезапуска)."""
    files = [UI_DIR / "en.json"] + ([UI_DIR / f"{lang}.json"] if lang != "en" else [])
    stamp = tuple(f.stat().st_mtime if f.exists() else 0 for f in files)
    if lang in _UI and _UI[lang][0] == stamp:
        return _UI[lang][1]
    d = {}
    for f in files:
        d.update(_load(f))
    out = {}
    for k, v in d.items():
        if k.startswith("_"):
            continue
        out[k] = {f: _terms(lang, x) for f, x in v.items()} if isinstance(v, dict) else _terms(lang, v)
    _UI[lang] = (stamp, out)
    return out


def plural(lang, n):
    n = abs(int(n or 0))
    if lang == "ru":
        if n % 10 == 1 and n % 100 != 11:
            return "one"
        return "few" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "many"
    if lang in ("fr", "pt"):
        return "one" if n in (0, 1) else "other"
    if lang in ("en", "de", "es", "it", "tr"):
        return "one" if n == 1 else "other"
    return "other"


GROUP = {"ru": "\u00a0", "fr": "\u202f", "de": ".", "es": ".", "pt": ".", "it": ".", "id": ".", "tr": ".", "vi": "."}


def num(lang, x):
    """Целое с разделителем разрядов языка (как Intl.NumberFormat: в es и it — с 10 000)."""
    if isinstance(x, bool) or not isinstance(x, int) or abs(x) < (10000 if lang in ("es", "it") else 1000):
        return str(x)
    return f"{x:,}".replace(",", GROUP.get(lang, ","))


def t(lang, key, **kw):
    v = ui(lang).get(key, key)
    if isinstance(v, dict):
        v = v.get(plural(lang, kw.get("n", 0))) or v.get("other") or next(iter(v.values()))
    return re.sub(r"\{(\w+)\}", lambda m: num(lang, kw[m.group(1)]) if m.group(1) in kw else m.group(0), v)


def has(lang, key):
    return key in ui(lang)


def join(lang, items):
    return t(lang, "list_sep").join(str(x) for x in items)


# ---------- игровые названия по EN-ключам приложения ----------

@lru_cache(None)
def _en_ids():
    """EN-имя → id: каталог, предметы, рецепты (имена блюд в рецептах иногда отличаются от предметов)."""
    out = {}
    cat = _load(ROOT / "data" / "game" / "catalog.json").get("items", [])
    for e in cat:
        out.setdefault(e["en"], e["id"])
    for n, v in _load(ROOT / "data" / "game" / "items.json").items():
        out.setdefault(n, v["id"])
        for a in v.get("aliases") or []:
            out.setdefault(a, v["id"])
    for r in _load(ROOT / "data" / "game" / "recipes.json"):
        if r.get("id"):
            out.setdefault(r["name"], r["id"])
            for a in r.get("aliases") or []:
                out.setdefault(a, r["id"])
    return out


@lru_cache(None)
def _ru_fallback():
    return _load(ROOT / "data" / "ru_game.json")


def name(lang, en):
    """Название предмета/существа/блюда/одежды (cloth:<id>) на языке lang; иначе EN-ключ."""
    if not en:
        return en
    if en.startswith("cloth:"):
        return g(lang, "n", en[6:]) or en
    i = _en_ids().get(en)
    v = game(lang).get("n", {}).get(str(i)) if i else None
    if not v and lang == "ru":
        v = _ru_fallback().get(en)
    return v or (g("en", "n", i) if i else None) or g(lang, "gn", en) or en


def name_id(lang, i):
    return g(lang, "n", i)


def nb(lang, en):
    return g(lang, "nb", en) or en


def tag(lang, en):
    return g(lang, "tag", en) or en


def gtag(lang, en):
    """Тег или предмет из предпочтений соседа (likes/dislikes смешивают теги и названия предметов)."""
    return g(lang, "gtag", en) or g(lang, "tag", en) or g(lang, "gn", en) or name(lang, en)


def s(lang, en):
    """Официальная игровая строка по EN-ключу (посуда, категории, слоты, магазины…); иначе перевод x.<ключ> или EN."""
    if not en:
        return en
    v = g(lang, "s", en)
    if v:
        return v
    return t(lang, "x." + en) if has(lang, "x." + en) else en


def rank(lang, r):
    return g(lang, "rank", r) or ""


def synonyms(lang):
    """Синонимы для поиска (static/i18n/syn/<lang>.json + en): слово → [слова, которые тоже искать]."""
    out = {}
    for f in dict.fromkeys(("en", lang)):
        out.update({k: v for k, v in _load(UI_DIR / "syn" / f"{f}.json").items() if not k.startswith("_")})
    return out


def client_dict(lang):
    """Словарь для браузера: строки интерфейса с подставленными терминами и синонимы поиска."""
    return json.dumps({"lang": lang, "ui": ui(lang), "syn": synonyms(lang)}, ensure_ascii=False, separators=(",", ":")).encode()
