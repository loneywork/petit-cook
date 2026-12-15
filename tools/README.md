# tools

## Обновление данных после патча игры

```
tools/update_data.sh            # обычный запуск
tools/update_data.sh --dry-run  # только собрать и показать сводку, data/game не трогать
systemctl --user restart petit-cook-ui   # или запуск с --restart
```

Что делает скрипт (≈2 с без сети, ≈8 с с `--with-web`):

1. `git pull` в `vendor/CozyGameData`: датамайн клиента, sparse-клон github.com/devilr33f/CozyGameData.
   Берутся ExcelBinOutput, TextMap всех 15 языков (для `data/game/i18n/`, этап `build_i18n.py`, см. `docs/i18n.md`) и три файла BinOutput: дерево тегов `NewTag/TagStructure_EntityTag.json`,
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
   Затем `build_catalog.py` собирает `build/catalog/catalog.json` — каталог всех живых предметов (см. ниже) и
   докачивает иконки мебели, инструментов и прочего (2 потока, пауза 0,25 с; только id со starcove).
4в. `build_flowers.py` собирает `build/flowers/flowers.json` для вкладки «Цветы»: виды цветов (`BItemCfg.setid` →
   `BIdCfg` type 500), цвета и стадии (семена → росток → бутон → растение → цветок: `BItemUseCfg`, `BTreePlantCfg`,
   `BFlowerDropCfg`), теги цвета для мутаций урожая (`tag_property` 变异X), таблицы `BCropMutant*`, правила полива
   гостями и соседями. Пары скрещивания — `cache/mp_flower_pairs.json` (Miracle Parade, записи игроков; обновляется с
   `--with-web`): в клиенте их нет. Разбор механики — `research/flowers/REPORT.md` (локально).
4г. `build_crops.py` собирает `build/crops/crops.json` для раздела «Сад → Овощи» (копируется в `data/game/crops.json`
   после `build_game_data.py`): 17 культур, грейды и цены (`BCropPlantCfg`, `BCropFruitCfg`, `BItemCfg`,
   `BCropPriceRangeCfg`), шансы и доход на грядку в день по раскладкам (модель `crop_model.py` по `BCropRankCfg`,
   `BCropGradeCfg`, `BCropFruitQuantityCfg`, `BCropInsectCfg`), Сияющие варианты и источники цвета, уровни фермерства
   (`BCropPlantLevelCfg`/`RightsCfg`), Гринмаркет с расписанием недель (`BMarketTimeCfg`). Сам проверяет иконки.
   Разбор механики и что в ней выведено — `research/crops/REPORT.md` (локально).
4д. `build_astro.py` собирает `build/astro/astro.json` для вкладки «Астровояж» (копируется в `data/game/astro.json`):
   зоны — слои Звёздного моря (`BStellarSeaLayerCfg`), 36 островков (`BStellarSeaStarCfg`: веса уровня островка и гарант,
   открытие после N разных островков, превью существ и диковинок), пулы зоны по уровню островка и времени суток
   (`BStellarSeaZoneCfg` → `BRandomPoolCfg`), условия пулов (`BinOutput/Json/Tracker/trackercfg.json` → `BHabitatCfg`),
   кусты цветов по уровню, руда с шансом за удар (`BDropStone2Cfg`), сундучки семян, сюрприз-боксы зон и прочие
   источники (`BItemCfg.sourceid`); обратный индекс «предмет → где». Строки зон и островков — секция `astro` в
   `build_i18n.py`. Заметки сборки — `build/astro/notes.json`. Разбор механики — `research/astro/REPORT.md` (локально).
5. `tools/build_game_data.py --out data/game.new` собирает items, recipes, compost, gifts, prices, diy_uses,
   tags_ru, catalog, meta и icons. После этого проверяются размеры файлов (catalog: ≥ 3000 записей, ≤ 8 МБ,
   ≥ 80% с «как получить»).
6. `summary.py` печатает сводку: новые, удалённые и переименованные предметы и рецепты, смены RU-имён и полей,
   новые иконки.
7. `data/game` заменяется целиком переименованием папки. При любой ошибке выход ненулевой, `data/game` не тронут.

Флаги: `--offline` (без сети: без pull, starcove и иконок), `--no-pull`, `--with-web`, `--dry-run`, `--restart`.

Веб-кэш лежит в `tools/pipeline/cache/` и хранится только в рабочем (приватном) git — в публичный репозиторий он не попадает, поэтому полная пересборка возможна только у автора. Из него берутся только перекрёстные проверки, алиасы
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
- Новые источники (`BSourceCfg`), магазины или валюты: RU-названия магазинов и страниц — `SHOP_RU`/`PAGE_RU`
  в `build_catalog.py`, среды обитания существ — `HABITAT_RU`.
- Новые теги ингредиентов или блюда с новыми тегами требуют правки словарей в `build_tags.py` (`APP_TAGS`,
  `WIKI_LABEL`) и `decode_recipes.py` (`TAG`). Новые теги подарков — `TAGS` в `build_gifts.py`.

## Каталог (`data/game/catalog.json`)

`{"meta": {version, count, kinds: {ключ: {en, ru, count}}, rarity, schema}, "items": [...]}`, компактный JSON
(пустые поля опущены). Что попадает: предметы и существа из `build/database` (их фильтр «живости»), вся одежда из
`data/game/clothing.json` и всё остальное с `BItemCfg.bagtype`, что есть на starcove (мебель, инструменты, карты идей
и рецептов, предметы заданий, наборы, валюты…). Одинаковые имена одного вида сливаются в одну запись (`ids`).

Поля записи: `id, ids, en, ru, kind, sub_en, sub, slot, rank, rarity, icon, sell, stars, greenmarket, get, shop, diy,
recipe_card, teaches, seed, plant, grows, harvest, where, gift, react, trade_in, cook, compost, diy_uses, desc`.
Расшифровка — `meta.schema`. Откуда что:

- `get`: `BItemCfg.sourceid` → `BSourceCfg` (RU), у одежды — `sources` из clothing.json; плюс рецепт верстака
  (`BRecipeCfg`), посадки (`BCropPlantCfg`, `BItemUseCfg` → `BTreePlantCfg` → `BTreeCfg`/`BFlowerDropCfg`), рубка и
  встряхивание деревьев (`BTreeCfg` → `BRandomPoolCfg`/`BTreeShackedDropCfg`), наборы (`BItemUseCfg` → `BRandomPoolCfg`),
  источник рецепта блюда. Источник «магазин N» убирается, если есть строка в `shop` (prices.json `shop`, по `store_row`).
- `where` (существа): `BItemCfg.area/galaxy/appeartime/appearweather/appearseason`; ключи галактики, времени и погоды —
  хэш Java `String.hashCode` → TextMap, среды обитания и сезоны — словари в `build_catalog.py`.
- `gift`: бит 10 маски `BForbiddenActionsCfg` = «нельзя подарить», доверие — `BItemFavorCfg`; у одежды — clothing.json.
  `react` — `gifts.json item_reactions`, только для того, что можно подарить.
- `cook`: число вышедших рецептов, в слот которых предмет подходит (как `petit_cook.fits`). `diy_uses` — рецепты
  верстака с живым результатом.
