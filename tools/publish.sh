#!/usr/bin/env bash
# Выкладывает текущий HEAD в публичный репозиторий github.com/loneywork/petit-helper.
# Публичная копия — отдельный git (../petit-cook-public) со своей историей: без samples/ и кэша сайтов
# (см. .gitattributes export-ignore). Использование: tools/publish.sh "сообщение коммита"
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PUB=${PUB:-$ROOT/../petit-cook-public}
MSG=${1:-"Обновление"}
REMOTE=https://github.com/loneywork/petit-helper.git
NAME=loneywork
EMAIL=305209476+loneywork@users.noreply.github.com

[ -z "$(git -C "$ROOT" status --porcelain)" ] || { echo "в $ROOT есть незакоммиченные изменения" >&2; exit 1; }
# номер версии (дата-время) — по нему программа сверяется с GitHub
VER=$(date +%Y.%m.%d-%H%M)
echo "$VER" > "$ROOT/VERSION"
git -C "$ROOT" add VERSION
git -C "$ROOT" -c user.name=petit-cook -c user.email=local@localhost commit --quiet -m "Версия $VER"
if [ ! -d "$PUB/.git" ]; then
  git clone --quiet "$REMOTE" "$PUB" 2>/dev/null || { mkdir -p "$PUB"; git -C "$PUB" init --quiet -b main; git -C "$PUB" remote add origin "$REMOTE"; }
fi
find "$PUB" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
git -C "$ROOT" archive HEAD | tar -x -C "$PUB"
cp "$ROOT/.gitignore" "$PUB/.gitignore"
cd "$PUB"
git add -A
if git diff --cached --quiet; then echo "изменений нет"; exit 0; fi
git -c user.name="$NAME" -c user.email="$EMAIL" commit --quiet -m "$MSG"
git push --quiet -u origin main
echo "опубликовано: https://github.com/loneywork/petit-helper ($(git rev-parse --short HEAD), версия $VER)"
