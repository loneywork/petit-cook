"""Иконки для новых id: starcove.wiki /game/<версия>/icons/<id>-128.webp → build/icons/<id>.png.

Уже имеющиеся data/game/icons/<id>.png не трогаются и не перекачиваются. Запуск: icons.py [--offline]
"""
import io
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from PIL import Image

from common import BUILD, CACHE, GAME, UA, load, out_dir, vkey

OUT = out_dir("icons")
SC = "https://starcove.wiki/game/{}/icons/{}-128.webp"


def save_png(data, dst):
    im = Image.open(io.BytesIO(data)).convert("RGBA")
    if im.size != (128, 128):
        im.thumbnail((128, 128), Image.LANCZOS)
        bg = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
        bg.paste(im, ((128 - im.width) // 2, (128 - im.height) // 2), im)
        im = bg
    tmp = dst.with_suffix(".tmp")
    im.save(tmp, "PNG")
    tmp.replace(dst)


def get(url):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=30) as r:
                if r.headers.get("content-type", "").startswith("image"):
                    return r.read()
                return None
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(2 * (attempt + 1))
    return None


def fetch(e, versions):
    dst = OUT / f"{e['id']}.png"
    for v in versions:
        for i in dict.fromkeys((e["id"], e["icon_id"])):
            data = get(SC.format(v, i))
            if data:
                save_png(data, dst)
                return e["id"], True
    return e["id"], False


def main():
    offline = "--offline" in sys.argv
    ents = load(BUILD / "database/items.json") + load(BUILD / "database/creatures.json")
    todo = [e for e in ents if not (GAME / "icons" / f"{e['id']}.png").exists() and not (OUT / f"{e['id']}.png").exists()]
    if not todo:
        print("icons: nothing new")
        return
    if offline:
        print(f"icons: {len(todo)} new ids without icon (offline, skipped):", ", ".join(e["name"] for e in todo[:20]))
        return
    versions = list(dict.fromkeys([vkey(), load(CACHE / "starcove_ids.json")["version"]]))
    with ThreadPoolExecutor(4) as ex:
        res = dict(ex.map(lambda e: fetch(e, versions), todo))
    miss = [e["name"] for e in todo if not res[e["id"]]]
    print(f"icons: downloaded {len(todo) - len(miss)}, missing {len(miss)}", miss[:20])


if __name__ == "__main__":
    main()
