"""Общие пути пайплайна обновления данных (tools/update_data.sh)."""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
VENDOR = Path(os.environ.get("PC_VENDOR", ROOT / "vendor" / "CozyGameData"))
EXCEL = VENDOR / "ExcelBinOutput"
TEXTMAP = VENDOR / "TextMap"
BINOUT = VENDOR / "BinOutput" / "Json"
BUILD = Path(os.environ.get("PC_BUILD", ROOT / "build"))
CACHE = Path(__file__).resolve().parent / "cache"   # последние выгрузки веб-источников (в git)
GAME = ROOT / "data" / "game"
UA = "petit-helper/1.0 (local helper app; data update)"


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def excel(name):
    return load(EXCEL / f"{name}.json")


def textmap(lang):
    return load(TEXTMAP / f"TextMap{lang}.json")


def version():
    return load(VENDOR / "version.json")


def vkey():
    v = version()
    return f"{v['build']}-d{v['dataRevision']}-r{v['resRevision']}"


def out_dir(stage):
    d = BUILD / stage
    d.mkdir(parents=True, exist_ok=True)
    return d


def dump(path, obj, **kw):
    Path(path).write_text(json.dumps(obj, ensure_ascii=False, **({"indent": 1} | kw)), encoding="utf-8")
