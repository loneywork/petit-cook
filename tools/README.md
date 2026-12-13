# tools

## Обновление данных после патча игры

```
tools/update_data.sh            # обычный запуск
tools/update_data.sh --dry-run  # только собрать и показать сводку, data/game не трогать
systemctl --user restart petit-cook-ui   # или запуск с --restart
```

Что делает скрипт (≈2 с без сети, ≈8 с с `--with-web`):

1. `git pull` в `vendor/CozyGameData`: датамайн клиента, sparse-клон github.com/devilr33f/CozyGameData.
   Берутся ExcelBinOutput, TextMap EN/RU/CHS и три файла BinOutput: дерево тегов `NewTag/TagStructure_EntityTag.json`,
   `NewTag/Data/EntityTag/TagUIData.json` и `Entities/TagToIdMappingCfg.json`. Скрипт сам добавляет их в sparse-checkout.
2. `tools/pipeline/fetch_web.py` обновляет `starcove.wiki/en/ids.json` (список живого контента). С `--with-web` ещё
   и Miracle Parade API (`/v1/export`, `/v1/datasets/cooking`). Если сеть недоступна, остаётся прежний кэш.
3. Сборщики `tools/pipeline/*.py` пишут в `build/<этап>/` (папка в .gitignore), независимые идут параллельно
   по 4 под `nice -n 10`. Логи лежат в `build/logs/`.
   - `build_items_db.py`: предметы и существа (BIdCfg + BItemCfg);
   - `build_tags.py`: теги ингредиентов и слоты рецептов;
   - `decode_recipes.py` → `merge_recipes.py`: блюда;
   - `build_compost.py`, `build_gifts.py`, `build_prices.py`;
   - `build_datamine.py`: RU-имена тегов и верстак (BRecipeCfg → diy_uses);
   - `build_ru.py`: запасной словарь RU-имён (`data/ru_game.json`).
4. `icons.py` скачивает иконки starcove 128px только для id, у которых нет `data/game/icons/<id>.png`.
5. `tools/build_game_data.py --out data/game.new` собирает items, recipes, compost, gifts, prices, diy_uses,
   tags_ru, meta и icons. После этого проверяются размеры файлов.
6. `summary.py` печатает сводку: новые, удалённые и переименованные предметы и рецепты, смены RU-имён и полей,
   новые иконки.
7. `data/game` заменяется целиком переименованием папки. При любой ошибке выход ненулевой, `data/game` не тронут.

Флаги: `--offline` (без сети: без pull, starcove и иконок), `--no-pull`, `--with-web`, `--dry-run`, `--restart`.

Веб-кэш лежит в `tools/pipeline/cache/` и хранится в git. Из него берутся только перекрёстные проверки, алиасы
старых имён и «живость» предметов. Основа данных — датамайн.

- `starcove_ids.json`: обновляется всегда.
- `mp_*.json`, `recipes/miracleparade.json`, `item_sources.json["miracleparade"]`: обновляются с `--with-web`.
- Остальное заморожено (снимок 13.12.2026): fextralife, gamenavi, petitplanetrecipes, petitplanetwiki.net/.co,
  critpick, games.gg, petitplanetgame.org, petitorial, petitplanet.wiki (`wiki_*.json`, переименования
  бета → 1.0 в `wiki_renames.json`). Пайплайн их не опрашивает. petitplanet.wiki и petitorial.com запрещают
  ИИ-ботов в robots.txt, gamewith просит не парсить.

После патча стоит проверить:

- Новый предмет попадает в базу, если он есть на starcove (ids.json) или в кэше сайтов. Предметы «только в
  датамайне» исключаются, их список — `build/database/dropped_datamine_only.json`.
- Если starcove ещё не выложил иконки новой версии, предмет останется без иконки (строка «Предметы без иконки»
  в сводке). Повторный запуск позже докачает её.
- Новые теги ингредиентов или блюда с новыми тегами требуют правки словарей в `build_tags.py` (`APP_TAGS`,
  `WIKI_LABEL`) и `decode_recipes.py` (`TAG`). Новые теги подарков — `TAGS` в `build_gifts.py`.
