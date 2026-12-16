#!/usr/bin/env bash
# Обновление всех игровых данных после патча Petit Planet. Подробности: tools/README.md.
#   tools/update_data.sh [--offline] [--no-pull] [--with-web] [--dry-run] [--restart]
#     --offline   без сети: без git pull, starcove и иконок (только пересборка из vendor/ и кэша)
#     --no-pull   не обновлять vendor/CozyGameData (остальная сеть — как обычно)
#     --with-web  дополнительно обновить кэш Miracle Parade (API)
#     --dry-run   собрать и показать сводку, но не заменять data/game
#     --restart   после замены перезапустить веб-интерфейс (systemctl --user restart petit-cook-ui)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PY="$ROOT/.venv/bin/python"
VENDOR="$ROOT/vendor/CozyGameData"
BUILD="$ROOT/build"
NEW="$ROOT/data/game.new"
OLD="$ROOT/data/game.old"
LANGS=(EN RU CHS CHT JP KR DE FR ES PT IT ID TH TR VI)   # TextMap всех языков клиента (build_i18n.py)
SPARSE=(/BinOutput/Json/Entities/TagToIdMappingCfg.json
        /BinOutput/Json/NewTag/TagStructure_EntityTag.json
        /BinOutput/Json/NewTag/Data/EntityTag/TagUIData.json)
for l in "${LANGS[@]}"; do SPARSE+=("/TextMap/TextMap$l.json"); done

OFFLINE=0 PULL=1 WITH_WEB=0 DRY=0 RESTART=0
for a in "$@"; do
  case "$a" in
    --offline) OFFLINE=1 PULL=0 ;;
    --no-pull) PULL=0 ;;
    --with-web) WITH_WEB=1 ;;
    --dry-run) DRY=1 ;;
    --restart) RESTART=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "неизвестный флаг: $a" >&2; exit 2 ;;
  esac
done
[ "$OFFLINE$WITH_WEB" = 11 ] && { echo "--offline и --with-web несовместимы" >&2; exit 2; }

START=$(date +%s)
step() { echo "== $* ($(( $(date +%s) - START ))s)"; }
mkdir -p "$BUILD/logs"
exec 9>"$BUILD/.lock"
flock -n 9 || { echo "update_data.sh уже запущен" >&2; exit 1; }

cleanup() { rm -rf "$NEW" "$ROOT/data/ru_game.json.new"; }
trap cleanup EXIT

# 1. датамайн клиента
step "vendor/CozyGameData"
[ -d "$VENDOR/.git" ] || { echo "нет $VENDOR (git clone --filter=blob:none --sparse https://github.com/devilr33f/CozyGameData)" >&2; exit 1; }
OLD_REV=$(git -C "$VENDOR" rev-parse --short HEAD)
listed=$(git -C "$VENDOR" sparse-checkout list)
for p in "${SPARSE[@]}"; do
  grep -qxF "$p" <<<"$listed" || { [ $OFFLINE = 1 ] && { echo "в sparse-checkout нет $p, нужен запуск без --offline" >&2; exit 1; }; git -C "$VENDOR" sparse-checkout add "$p"; }
done
if [ $PULL = 1 ]; then
  nice -n 10 git -C "$VENDOR" pull --ff-only --quiet
fi
for p in "${SPARSE[@]}"; do [ -s "$VENDOR$p" ] || { echo "нет $VENDOR$p" >&2; exit 1; }; done
NEW_REV=$(git -C "$VENDOR" rev-parse --short HEAD)
echo "   $OLD_REV → $NEW_REV: $(git -C "$VENDOR" log -1 --format=%s)"

# 2. веб-кэш (starcove ids.json; Miracle Parade с --with-web). Ошибка — не фатальна: остаётся прежний кэш.
if [ $OFFLINE = 0 ]; then
  step "веб-кэш"
  flag=(); [ $WITH_WEB = 1 ] && flag=(--with-web)
  (cd tools/pipeline && nice -n 10 "$PY" fetch_web.py "${flag[@]}") || echo "   ВНИМАНИЕ: веб-кэш не обновлён, используется прежний (tools/pipeline/cache)"
fi

# 3. сборщики (независимые — параллельно, не больше 4)
step "сборщики"
rm -rf "$BUILD/ru" "$BUILD/database" "$BUILD/tags" "$BUILD/recipes" "$BUILD/compost" "$BUILD/gifts" "$BUILD/prices" "$BUILD/datamine" "$BUILD/catalog" "$BUILD/flowers" "$BUILD/astro" "$BUILD/i18n"
run_stage() {
  for s in $1; do
    if ! (cd "$ROOT/tools/pipeline" && nice -n 10 "$PY" "$s.py") >"$BUILD/logs/$s.log" 2>&1; then
      echo "   ОШИБКА в $s.py (build/logs/$s.log):" >&2; tail -15 "$BUILD/logs/$s.log" >&2; return 1
    fi
    echo "   $s: $(tail -1 "$BUILD/logs/$s.log" | cut -c1-150)"
  done
}
export -f run_stage; export ROOT BUILD PY
printf '%s\n' build_items_db build_ru build_tags "decode_recipes merge_recipes" build_compost build_gifts build_prices build_datamine \
  | xargs -P 4 -I{} bash -c 'run_stage "{}"' || { echo "сборка прервана, data/game не тронут" >&2; exit 1; }

# 4. иконки только для новых id
step "иконки"
iflag=(); [ $OFFLINE = 1 ] && iflag=(--offline)
(cd tools/pipeline && nice -n 10 "$PY" icons.py "${iflag[@]}")

# 4б. каталог всех живых предметов (нужны все сборщики выше; докачивает иконки мебели и прочего в build/icons)
step "каталог"
(cd tools/pipeline && nice -n 10 "$PY" build_catalog.py "${iflag[@]}") >"$BUILD/logs/build_catalog.log" 2>&1 \
  || { echo "ОШИБКА в build_catalog.py (build/logs/build_catalog.log):" >&2; tail -15 "$BUILD/logs/build_catalog.log" >&2; exit 1; }
echo "   $(tail -1 "$BUILD/logs/build_catalog.log" | cut -c1-200)"

# 4б'. цветы: виды, цвета, стадии, пары скрещивания (cache/mp_flower_pairs.json), мутации урожая
step "цветы"
(cd tools/pipeline && nice -n 10 "$PY" build_flowers.py) >"$BUILD/logs/build_flowers.log" 2>&1 \
  || { echo "ОШИБКА в build_flowers.py (build/logs/build_flowers.log):" >&2; tail -15 "$BUILD/logs/build_flowers.log" >&2; exit 1; }
echo "   $(tail -1 "$BUILD/logs/build_flowers.log" | cut -c1-200)"

# 4б''. культуры: грейды, рост, шансы, доход по раскладкам, уровни, Гринмаркет (crop_model.py; сам проверяет иконки)
step "культуры"
(cd tools/pipeline && nice -n 10 "$PY" build_crops.py) >"$BUILD/logs/build_crops.log" 2>&1 \
  || { echo "ОШИБКА в build_crops.py (build/logs/build_crops.log):" >&2; tail -15 "$BUILD/logs/build_crops.log" >&2; exit 1; }
echo "   $(tail -1 "$BUILD/logs/build_crops.log" | cut -c1-200)"

# 4б'''. Астровояж: зоны, островки, пулы существ/цветов/руды с шансами, обратный индекс предмет → где (research/astro/REPORT.md)
step "астровояж"
(cd tools/pipeline && nice -n 10 "$PY" build_astro.py) >"$BUILD/logs/build_astro.log" 2>&1 \
  || { echo "ОШИБКА в build_astro.py (build/logs/build_astro.log):" >&2; tail -15 "$BUILD/logs/build_astro.log" >&2; exit 1; }
echo "   $(tail -1 "$BUILD/logs/build_astro.log" | cut -c1-200)"

# 4в. названия и тексты игры на всех языках (TextMap по одному, ~300 МБ памяти)
step "языки"
(cd tools/pipeline && nice -n 10 "$PY" build_i18n.py) >"$BUILD/logs/build_i18n.log" 2>&1 \
  || { echo "ОШИБКА в build_i18n.py (build/logs/build_i18n.log):" >&2; tail -15 "$BUILD/logs/build_i18n.log" >&2; exit 1; }
echo "   $(tail -1 "$BUILD/logs/build_i18n.log" | cut -c1-250)"

# 5. data/game во временную папку
step "build_game_data"
rm -rf "$NEW"
nice -n 10 "$PY" tools/build_game_data.py --out "$NEW" --prev "$ROOT/data/game"
cp "$BUILD/crops/crops.json" "$NEW/crops.json"
cp "$BUILD/astro/astro.json" "$NEW/astro.json"
cp "$BUILD/ru/ru.json" "$ROOT/data/ru_game.json.new"
"$PY" - "$NEW" <<'EOF'
import json, sys
from pathlib import Path
d = Path(sys.argv[1])
need = {"items.json": 1000, "recipes.json": 100, "compost.json": 3, "gifts.json": 3, "prices.json": 5, "diy_uses.json": 50,
        "tags_ru.json": 10, "meta.json": 1}
for f, n in need.items():
    v = json.loads((d / f).read_text())
    if len(v) < n:
        sys.exit(f"проверка: {f} подозрительно мал ({len(v)})")
cat = json.loads((d / "catalog.json").read_text())["items"]
kinds = {e["kind"] for e in cat}
mb = (d / "catalog.json").stat().st_size / 2**20
if len(cat) < 3000 or not {"creature", "furniture", "clothing", "dish", "crop"} <= kinds or mb > 8:
    sys.exit(f"проверка: catalog.json подозрителен ({len(cat)} записей, {mb:.1f} МБ, виды {sorted(kinds)})")
if sum(1 for e in cat if e.get("get") or e.get("shop")) < 0.8 * len(cat):
    sys.exit("проверка: в catalog.json меньше 80% записей с «как получить»")
fl = json.loads((d / "flowers.json").read_text())
if len(fl["species"]) < 10 or len(fl["variants"]) < 60 or len(fl["pairs"]) < 30:
    sys.exit(f"проверка: flowers.json подозрителен ({len(fl['species'])} видов, {len(fl['variants'])} цветов, {len(fl['pairs'])} пар)")
icons = {p.name for p in (d / "icons").glob("*.png")}
need = {v[k] for v in fl["variants"] for k in ("flower", "plant", "bud", "seedling", "seed") if v.get(k)}
if (no := sorted(i for i in need if f"{i}.png" not in icons)):
    sys.exit(f"проверка: у цветов нет иконок {no[:10]}")
ast = json.loads((d / "astro.json").read_text())
if len(ast["zones"]) < 3 or len(ast["islands"]) < 30 or len(ast["items"]) < 200:
    sys.exit(f"проверка: astro.json подозрителен ({len(ast['zones'])} зон, {len(ast['islands'])} островков, {len(ast['items'])} предметов)")
if (no := sorted(i for i, v in ast["items"].items() if not v.get("icon") or v["icon"] not in icons)):
    sys.exit(f"проверка: у предметов Астровояжа нет иконок {no[:10]}")
ru_astro = json.loads((d / "i18n" / "ru.json").read_text()).get("astro", {})
if (no := sorted(set(ast["strings"]) - set(ru_astro))):
    sys.exit(f"проверка: в i18n/ru.json нет строк Астровояжа {no[:10]}")
langs = sorted(p.stem for p in (d / "i18n").glob("*.json"))
if len(langs) != 15:
    sys.exit(f"проверка: в i18n не 15 языков ({langs})")
for lang in langs:
    n = json.loads((d / "i18n" / f"{lang}.json").read_text())["n"]
    if len(n) < 0.95 * len(cat):
        sys.exit(f"проверка: i18n/{lang}.json — названий {len(n)} на {len(cat)} записей каталога")
EOF

# 6. сводка изменений
step "сводка изменений (data/game → новое)"
"$PY" tools/pipeline/summary.py "$ROOT/data/game" "$NEW"
cmp -s "$ROOT/data/ru_game.json" "$ROOT/data/ru_game.json.new" || echo "data/ru_game.json: изменился"

if [ $DRY = 1 ]; then
  step "--dry-run: data/game не заменён"
  exit 0
fi

# 7. замена: data/game.new → data/game
step "замена data/game"
rm -rf "$OLD"
mv "$ROOT/data/game" "$OLD"
mv "$NEW" "$ROOT/data/game" || { mv "$OLD" "$ROOT/data/game"; echo "замена не удалась, data/game восстановлен" >&2; exit 1; }
mv "$ROOT/data/ru_game.json.new" "$ROOT/data/ru_game.json"
rm -rf "$OLD"
step "готово"
if [ $RESTART = 1 ]; then
  if systemctl --user is-active -q petit-cook-ui; then systemctl --user restart petit-cook-ui && echo "petit-cook-ui перезапущен"; else echo "интерфейс не запущен — новые данные подхватятся при следующем запуске"; fi
else
  echo "Перезапустите интерфейс, чтобы он подхватил данные: systemctl --user restart petit-cook-ui"
fi
