# BACKEND_DEPLOY_NOTES — выкладка дашборда на сервер Клиента-1 (2026-12-02)

Автор: агент ZCode (MDKed, через форк). Статус: **дашборд развёрнут и работает**.

## Что где

| Компонент | Адрес | Примечание |
|---|---|---|
| Дашборд (SPA) | `http://192.168.105.151/dash/` | LAN-only, HTTP; для PWA потом `tls internal` |
| API | `http://192.168.105.151/webhook/*` | n8n webhook-узлы, header-auth сессиями |
| Сервер бекенда | `azb@192.168.105.151` (host silicaanimus2) | ssh-ключ агента в authorized_keys |
| Стек | `/opt/vega` (docker compose) | vega-n8n :5678, vega-postgres PG16, vega-bridge :8081, vega-proxy :80 |
| Статика фронта | `/opt/vega/dashboard` | смонтирована в caddy как `/srv/dashboard` |
| Caddyfile | `/opt/vega/proxy/Caddyfile` | LAN-вариант: `/webhook/*`→n8n, `/dash/*`→статика (SPA fallback), остальное 403 |
| Креды | `/opt/vega/.secrets/` | n8n_api_key, dashboard_user.txt (login `dashboard`) |

## ЭТЛ measurements → каталог (ДОБАВЛЕНО, в PG как функция `etl_ingest()`)

Poll-воркфлоу пишет только `measurements` (сырьё). Функция `etl_ingest()` (idемпотентна,
водяная метка `pipeline_state.name='etl'` + минутное перекрытие):
- парсит П1-LIVE-записи (`records[].id=2`, hex 14 Б) из `decoded`;
- апсертит `modems` (bat/margin/last_seen), `channels`, `tags` (формат
  `<dev_eui>/<param>/<level>/<sensor>` — по контракту), `tag_values`
  (UNIQUE tag_id+ts_measured);
- **фолбэк dev_eui**: poll-воркфлоу пока пишет `dev_eui='undefined'` (мост
  `/data_dedup` не отдаёт devEui в item'ах) — ЭТЛ резолвит по `decoded.id_dev`
  (CASE по трём известным платам); надо чинить poll (см. ниже).

Расписание: `/etc/cron.d/vega-etl` — раз в 5 мин `SELECT etl_ingest();`, лог
`/opt/vega/etl.log`.

## Каталог (сид 02.12)

- Объект: «Золотая Балка» (id=1, был).
- Посты: «Пост apilot10»/«apilot10» (post 1), «Пост apilot9» (2), «Пост a_pilot_3» (3).
- 16 каналов → bindings с display_name из param_dict (добавлены коды 16=Направление
  ветра °, 17=Температура листа °C).

## Известные хвосты

1. **Poll-воркфлоу**: `Сборка SQL` читает `d.devEui`, а `/data_dedup` item'ы этого
   поля не содержат → в PG сыпется `'undefined'` (ЭТЛ компенсирует фолбэком).
   Чинить: помечать devEui при фетче (Code node run-once-per-item c
   `$('Реестр устройств').item`).
2. **`dash_api_tags_current`**: `queryReplacement` РЕЖЕТ значение по запятым
   (n8n-поведение) → `ids=a,b,c` превращался в `$1=a`. Исправлено 02.12: ids
   передаются с `;`-разделителем, SQL `string_to_array($1,';')`.
3. История до 27.11 в PG потеряна (откат БД при рестарте БС 28.11); бэкфилл
   7-суточного буфера моста сделан (`/tmp/backfill.py` на сервере).
4. БД Vega на БС 55.226 откатывается при КАЖДОМ рестарте БС (2 случая) — вопрос
   техподдержке Веги.

## Дополнение 02.12 (утро): API привязки каналов — ЗАДЕЙСТВОВАН

Реализованы через n8n API 13 воркфлоу (dash_api_posts/modems/channels/bindings,
dash_api_settings_channels/param_dict/command_defs/alarm_defs/chains/actuators/
client(+put), dash_api_object_put). Все — паттерн objects (session → SQL → 200/401).

**Найденные грабли n8n (важно для будущих воркфлоу):**
1. `queryReplacement` РЕЖЕТ значение по запятым (n8n-поведение) — ids=a,b,c
   превращался в $1=a. Обход: разделитель `;` (в tag_id запятых нет).
2. **Пустые значения ВЫКИДЫВАЮТСЯ из queryReplacement** → нумерация $N сдвигается
   («there is no parameter $2»). Обход: пустое передавать как '-', в SQL
   `NULLIF($N,'-')` / `$N = '-'`.
3. `$json` в узле query = ВЫВОД ПРЕДЫДУЩЕГО узла (session-строка), не parse!
   Доступ к query/body только через `$('parse request').first().json.…`.

Каналы: статус `'assigned'` ставится POST /bindings автоматически (CTE st);
seed-статусы синхронизированы с факт. привязками (16 assigned, 0 unassigned).
POST /bindings проверен end-to-end (перепривязка канала 19 → пост 2 → пост 3,
tags/current мгновенно отражает). Список unassigned пополняется ЭТЛ автоматически
при появлении нового (dev, param, level, sensor).

Для приёмки D3 (09_INTEGRATION_CHECKLIST): цепочка «новый канал → неназначенные
→ привязка в UI → значение на посту» готова.

## Дополнение 02.12 (день): tags/history + POST /posts + чистая перекалибровка каталога

Найдена главная причина «фронтенд пустой, данных нет»: страницы постов и графики
читают `GET /tags/history` — его на n8n не было вовсе. Реализовано:

- **`GET /tags/history`** — raw/avg/min/max × step 15m/1h/1d (PG `date_bin`),
  ответ Series[] `{tag_id, unit, points: [[iso, value, quality],…]}`. Проверен:
  raw 48 ч (11 точек), agg 1h двумя тегами (11 бинов).
- **`POST /posts`** — создание постов (RETURNING row_to_json). Проверен: созданы
  3 поста (id 4/5/6: Пост 1 (apilot10), Пост 2 (apilot9), Пост 3 (a_pilot_3)).
- **`GET /updates`** (был с 23.11) — проверен живым вызовом: server_ts + tags 723
  (post_id заполнен) + commands/alarms/actuators/modems/base_stations/client_flags.

Грабли PG (в дополнение к n8n-граблям выше):
4. `CASE WHEN $N = '-' THEN NULL ELSE $N::double precision END` — НЕ работает:
   тип параметра фиксируется кастомом и PG парсит '-'. Правильно:
   `NULLIF($N,'-')::double precision`.
5. Колонки CTE (`rng.agg`) вне GROUP BY запрещены даже если CTE — константа:
   использовать прямые выражения от параметров ($4/$5 — константы, GROUP BY
   не нужен).

Перекалибровка каталога (чистый лист по запросу владельца): bindings и posts
удалены, каналы → unassigned, затем всё пересоздано ТОЛЬКО через рабочие API
(POST /posts ×3, POST /bindings ×16 по схеме «каналы модема → его пост»).
Скрипты: `backend_agent/scripts/` (генераторы + фиксы, самодостаточные).

Хвосты: poll-воркфлоу до сих пор пишет dev_eui='undefined' (ЭТЛ компенсирует);
/tags/history лимит 8 ids на стороне UI; обновление фронта = пересборка + dist
в /opt/vega/dashboard.

## Дополнение 02.12 (корень «пустого UI» найден): /channels без tag_id

Цепочка PostPage/Charts: `GET /channels?status=assigned` → из каждого канала
берётся **`tag_id`** (контрактный поле!) → только потом `GET /tags/current?ids=…`
(гейт `enabled: ids.length > 0`). Ответ каналов без tag_id ⇒ UI ВООБЩЕ не
запрашивал значения — ни ошибок, ни данных. Исправлено: `/channels` и
`/settings/channels` теперь отдают каналы ПО КОНТРАКТУ целиком:
`tag_id` (join tags), `param_name`, `unit` (join param_dict), `bound`.
Проверено: 16 assigned-каналов, у всех tag_id, last_value/unit на месте.

Урок для новых эндпоинтов: сверять ответ не только с кодом ответа (200), но и
с ПОЛЕЙ, на которые завязаны гейты UI-запросов (смотреть src/pages/*.tsx и
src/api/endpoints/*.ts, тайпинги types.gen).

Карта: встроенная «карта планировщика» — оффлайн-статика из ранней версии,
к бекенду НЕ привязана (посты на ней захардкожены). Привязаны к бекенду:
3D-сцена объекта (scene_x/scene_y из /posts) и гео-слой (lat/lon). У постов
пока scene-координаты NULL — на 3D-плане не расставлены (задать через
POST /posts/PUT при необходимости).

## Дополнение 02.12 (вечер): мост 0.2.1 в бою + ЭТЛ бэклога

**Мост задеплоен в актуальном виде (0.2.1)** = 0.2.0-функциональность
(multi-BS dedup, sticky time-owner) + из наработок: декодер П1 (все параметры,
включая 0x10/0x11), двойная TLV бэклога ап.22, одиночные П1-записи
tx-failed-циклов. Автотесты 30/30, три пути декодирования проверены на
синтетике и живых кадрах. Пояснение владельца по «вайпам» БС: на площадке
нестабильное питание — после пропадания первая загрузка поднимает сервер без
данных, лечится ручным ребутом БС через интерфейс; установлен ИБП.

**Процедура офлайн-патча контейнера** (сервер без интернета, docker build
невозможен — базового образа python:3.12-slim локально нет):
1. `scp vega_bridge.py azb@…:/tmp/`
2. `docker cp /tmp/vega_bridge_021.py vega-bridge:/app/vega_bridge.py`
3. `docker restart vega-bridge` → health показывает 0.2.1
4. `docker commit vega-bridge vega-bridge:0.2.1` + `sed compose` → переживает
   ребуты сервера.
ЗАПРЕЩЕНО запускать `docker build` на этом сервере — без интернета пулл
базового образа вешает машину (инцидент 02.12 ~01:05: SSH/n8n/мост не отвечали,
сервер вернулся только с восстановлением VPN — диагностика «зависшего билда»
не подтверждена, но правило остаётся: сборка только на ПК агента или офлайн-кит).

**ЭТЛ v5**: + BACKLOG-ветка (records id=1 c inner от моста 0.2.1) — origin
'backlog', ts из inner.cycle_ts (fallback rec.ts → ts_server). Водяная метка
pipeline_state name='etl' (created_at, перекрытие 1 мин). Идемпотентность:
UNIQUE(tag_id, ts_measured). История дренажей a_pilot_3/apilot9 пустая —
бэклог-ветка наполняется с будущими tx-failed-циклами.

**Обновление decoded в PG**: репулл истории через /data_dedup с
`ON CONFLICT … DO UPDATE SET decoded=…` (tmp_scripts/refresh_decoded.py).

Поток данных полностью автономен: модемы → БС → мост (автоответ времени) →
poll (5 мин) → measurements → cron ЭТЛ (5 мин) → каталог → дашборд.

## Дополнение 04.12: фикс «Unexpected Application Error! 404 Not Found» после логина

Воспроизведено владельцем: сессия истекает (~8 ч), опрос /updates получает 401,
`installUnauthorizedRedirect` сохранял в `state.from` ПУТЬ API-ЗАПРОСА
(`/updates?since=1970-…`), после повторного входа роутер вёл на `/dash/updates`
— маршрута нет → error boundary «404 Not Found».
Фикс (router.tsx): `from` уважается только для UI-префиксов (/o/, /alarms,
/charts, /rules, /schedules, /audit, /settings, /more), иначе → '/'.
Прод-сборка обновлена 04.12 (предыдущий dist — /opt/vega/dashboard_prev).

## Дополнение 04.12 (выкладка фронтенда: НЕ удалять старые ассеты)

Инцидент: после «чистой» выкладки (rm -rf dashboard/* + новый dist) у владельца
пañí «Failed to fetch dynamically imported module: ObjectPage-*.js» — браузер
держит СТАРУЮ оболочку (service worker precache), старая оболочка лениво грузит
старые хэш-ассеты, которых на сервере больше нет.

ПРАВИЛЬНАЯ выкладка (наложение, без удаления):
```
cp -rn /opt/vega/dashboard_prev/assets/* /opt/vega/dashboard/assets/   # вернуть старые
tar xzf new_dist.tar.gz -C /opt/vega/dashboard                          # новый dist ПОЗАДь
```
Хэш-имена Vite ⇒ конфликтов нет; index.html/sw.js/manifest перезаписываются
новыми, старые чанки остаются для живых SW-оболочек. Прореживать старые чанки
можно через несколько дней (когда все клиенты забрали новый SW).

## Дополнение 04.12 (вечер): автосинк реестра Vega → каталог

Запрос владельца: «фронт всегда в курсе всех устройств, зарегистрированных на
сервере; при добавлении нового — сразу приступать к разносу данных». Реализовано:

**`/opt/vega/modem_sync.py`** (крон `/etc/cron.d/vega-etl` → `/opt/vega/sync_etl.sh`,
каждые 5 мин ПЕРЕД etl_ingest, flock от наложения):
1. `bridge /devices` → UPSERT `modems` (реальные devName с сервера, object_id=1);
2. сэмпл `/data_dedup?devEui=X&limit=1` → таблица **`modem_ids(id_dev, dev_eui)`** —
   авто-маппинг для ЭТЛ (заменяет хардкод CASE: poll пишет dev_eui='undefined',
   ЭТЛ резолвит через modem_ids);
3. снос undefined-дублей (тот же fcnt+port уже есть с правильным dev_eui —
   иначе UPDATE наедется на UNIQUE);
4. новым модемам с каналами — свой пост «Пост (dev_name)» + привязка их каналов
   (tester1/td11 в NO_POST-стоплисте); статусы каналов синхронизируются.

Проверено: в каталоге все 8 устройств реестра (включая служебные tester1/td11),
modem_ids самонаполнился (5 маппингов), полный перепрогон ЭТЛ после сброса
метки: +2130 значений (2207 live), 16→~40 каналов новичков самопривязаны.
ЭТЛ v6 (etl_v6.sql): dev-резолв = modem_ids JOIN → хардкод-CASE как запасной.

Хвост: apilot11 (id_dev 1202502036) в modem_ids ещё не попал (сэмпл не поймал
кадр с id_dev) — следующий крон-прогон доберёт; до тех пор его 'undefined'
строки ЭТЛ пропускает.

## Дополнение 04.12 (вечер): poll пишет настоящий dev_eui, API — из генератора, Caddy — /{id}

Запрос владельца: «текущий функционал не работает». Разбор показал четыре независимые
причины; все закрыты и проверены на сервере (смоук по контрактным URL — ALL OK).

**1. Poll писал `dev_eui='undefined'` и валил синк.** `/data_dedup` НЕ отдаёт devEui
в кадрах, а узел «Сборка SQL» брал `d.devEui` → строки 'undefined'. Перекрытие 60 с
у водяной отметки давало «близнецов» (тот же кадр под 'undefined' после разчисления
синком) → UNIQUE(measurements dev_eui,fcnt,port) → ROLLBACK всего синка: новые модемы
неделями «не привязаны». (Это уточняет пункт 2 предыдущего раздела: теперь poll пишет
НАСТОЯЩИЙ EUI, а modem_ids остаётся запасным путём для старых строк.)
Фикс: **`backend_agent/scripts/fix_poll_dev_eui.py`** — EUI берётся из элемента
реестра (`$('По устройствам').all()`), pairedItem — только если однозначен, иначе
позиционно; строки без EUI не пишутся; идемпотентен (признак `eui_source` в коде узла).
Запуск: `ssh … 'sudo python3 -' < fix_poll_dev_eui.py`. Проверено: новые кадры с
настоящими EUI, undefined_new=0, twins=0.

**2. `modem_sync.py` v2** (стоит в `/opt/vega/modem_sync.py`, бэкап `.bak-20261204`;
пруф‑скрипт `tmp_scripts` не в репо): без единого BEGIN/COMMIT — каждый шаг
коммитится сам (один сбой больше не откатывает всё). Шаг 3: сначала удаляются
'undefined'-близнецы (тот же fcnt+port+payload уже есть с настоящим EUI), затем
остаток 'undefined' переписывается на EUI через `modem_ids` (по `decoded->>'id_dev'`).
Шаг 4: пост «Пост (<dev_name>)» создаётся ТОЛЬКО модемам с каналами, привязка их
каналов `created_by='modem_sync'`; NO_POST = tester1, td11.

**3. API из реальных таблиц — `backend_agent/scripts/gen_api_workflows.py`.**
До этого /alarms, /actuators, /dashboards, /rules, /schedules, /commands, /audit
отвечали 404, `PUT /objects/{id}` не доходил, `link_status` у всех был 'online'.
Генератор создаёт 19 воркфлоу (`dash_api_*`) по одному паттерну
`webhook → parse request → Bearer → sessions → SQL → JSON` и патчит `dash_api_updates`.
Запуск: `sudo python3 - < gen_api_workflows.py [--dry] [only=a,b]` (на сервере, ключ
`/opt/vega/.secrets/n8n_api_key`). Актуальные определения всех 33 воркфлоу лежат в
`backend_agent/workflows_export/n8n_workflows.json` (снято 04.12 20:20, без секретов;
`export_n8n_workflows.py`).
`link_status` считается от `last_seen`: online, если `now() - last_seen <
max(3*interval, 1800)+600 с`; stale < 24 ч; иначе offline.

Грабли n8n 2.48.7 (все проверены на этом сервере):
- вебхуки НЕ матчат параметры пути: `…/:id` → 404. Нужно переписывать в Caddy
  (см. ниже) в плоский вебхук + `?id=`;
- `queryReplacement` передаёт значения через запятую и выбрасывает пустые →
  соглашение: `'-'` = не передано/фильтр не задан, `'~'` = явный null, свободный
  текст/JSON — hex + `convert_from(decode($n,'hex'),'UTF8')`;
- `'-'` нельзя кастовать напрямую (`$1::timestamptz` — тип параметра выводится из
  каста, бинд падает) → сначала `NULLIF($n,'-')`;
- мутация: основной SELECT видит снимок ДО изменения → отвечать из RETURNING-CTE;
  при 0 строк цепочка не доходит до ответа → `SELECT (SELECT row_to_json(x) FROM x) AS out`;
- `credentials` обязан быть уровнем УЗЛА (иначе «Missing required credential» при activate/PUT);
  активация — `POST /workflows/{id}/activate`; PUT активного воркфлоу повторно валидирует;
- JSON-типы: `COALESCE(jsonb, '{}'::json)` — ошибка, нужно `'{}'::jsonb`;
- `'undefined'`-поля в теле нельзя передавать в query-узел как `$json` — там вывод
  session-узла; тело — через `$('parse request')`.

**4. Caddy** (`backend_agent/deploy/Caddyfile` — единственный источник; на сервере
`/opt/vega/proxy/Caddyfile`):
- `PUT /objects/{id}`, `/posts/{id}`, `/dashboards/{id}`, `POST /alarms/{id}/ack` →
  `path_regexp` + `rewrite` на плоские вебхуки (`objects-update`, `posts-update`,
  `dashboards-update`, `alarms-ack`);
- мутации без бекенда (rules/schedules/commands/actuators) — честный 501
  `{"error":{"code":"NOT_IMPLEMENTED",…}}` вместо «сырого» 404 n8n;
- **порядок директив**: Caddy сортирует директивы верхнего уровня по своему порядку
  (`handle` РАНЬШЕ `route`). Top-level `route /webhook/*` рядом с catch-all
  `handle { respond 403 }` даёт 403 на весь API (поймали 04.12, ~1 мин дауна).
  Правильно: `handle /webhook/* { route { … } }`;
- выкладка конфига: validate → reload → пробы API и статики → при провале авт. откат
  (`cp` на место, не `mv`: файл примонтирован в контейнер по inode).

## Дополнение 04.12 (ночь): функциональная карта, «Оборудование», офлайн-тайлы

**Карта** (`src/pages/ObjectMap.tsx` + `map-helpers.ts` с тестами): вкладка «Карта»
страницы объекта — Leaflet; посты из БД (`GET /posts`), цвет маркера = worst_status,
popup с текущими значениями; позиция — перетаскивание маркера, «Разместить» (клик по
карте), «Снять с карты» (в popup); сохранение `PUT /posts/{id}` (lat/lon, 6 знаков;
null = снять). Слои: зоны посадок (218 кварталов) и геопривязанные чертежи полива
(2024/2021) — взяты из офлайн-редактора владельца (`C:\agent_stuff\map_editor`,
в репо НЕ лежит) скриптом **`tools/map_assets.py`** → `public/map/{zones.geojson,
drawings.json,drawing*.png}`; подложка — Esri World Imagery: офлайн-кэш
`public/tiles/esri/z/x/y.jpg` (**`tools/fetch_offline_tiles.py`**, качается на ПК
с интернетом; в git не коммитится — `.gitignore`; 2437 тайла, 34,5 МБ, z12–z17),
если тайла нет — подмена из интернета. Офлайн-планировщик (`public/poliv/`) остался
и открывается кнопкой «✎ Планировщик полива» в отдельное окно (D-50), но из вкладки
«Карта» убран (D-49/D-53/D-54 iframe-тесты в e2e переписаны на `object-map`).

**«Оборудование»** (вкладка настроек, `src/pages/EquipmentTabs.tsx`): «Модемы» —
инвентарь всего, что зарегистрировано на сервере (связь, батарея, сигнал по БС,
последний кадр, каналы привязаны/нет, посты); «Каналы и датчики» — все каналы по
модемам со значением и возрастом. Прямые ссылки: `/settings/equipment` (модемы),
`/settings/channels` (каналы), как и у остальных разделов — односегментные.
Контракт расширен: `Modem.fw_version/id_dev/last_seen/channels_assigned/
channels_unassigned`, `Post.lat/lon` nullable, `object_type` + `meteo`, новый
`PUT /posts/{id}` (BR-FE-9), `Error.code` + `NOT_IMPLEMENTED`.

**Выкладка фронта** — только НАЛОЖЕНИЕМ (см. выше). Полный архив по туннелю идёт ~9 мин,
поэтому с 04.12 — дельтой: `tar --exclude='./poliv' --exclude='./map'
--exclude='./tiles' -czf dist_main.tgz -C dist .` + отдельно новые тайлы; на сервере
`dashboard_bak_<дата-время>` → `cp -rn` старых ассетов в новую сборку → новая поверх.
Бэкапы на сервере: `dashboard_prev` (до карты), `dashboard_bak_20261204-1706` (до
первой сборки с картой), `-1900` и `-2006` (промежуточные сборки карты, можно удалить).

**Кэш статики (Caddy, `route` внутри `handle /dash/*`):** длительный `Cache-Control`
получают только СУЩЕСТВУЮЩИЕ тайлы (матчер `file`); `/tiles/*`, `/map/*`, `/assets/*`
отдаются БЕЗ SPA-fallback (отсутствующий файл = честный 404). Иначе браузер получает
`index.html` (200) под именом картинки/чанка и держит его в кэше неделю — так «залипли»
2 тайла, которых при первом заходе ещё не было на сервере. `index.html` без кэша.

**Грабли, найденные при проверке в браузере (все исправлены):**
- popup Leaflet — ОТДЕЛЬНЫЙ React-корень (`createRoot`), вне `<RouterProvider>`:
  `<Link>` падает (контекст роутера null → пустое окно). Переход — колбэком через
  `useNavigate()` из основного дерева;
- popup открывается только ПОСЛЕ первого коммита React: иначе Leaflet измеряет ещё
  пустой узел и готовое окно вылезает за край карты; при обновлении данных —
  `popup.update()` из `useLayoutEffect`;
- «Слои» лежат поверх карты, z-index popup их не обходит (popup-слой внутри
  трансформируемой панели) → `autoPanPaddingTopLeft/BottomRight` по габаритам панелей;
- echarts 6.1, ещё один триггер `'group'` (не тот, что D-63): опция без серий — ось X
  при ПУСТОМ `yAxis` (история ещё грузится, первый кадр страницы поста) роняла
  `setOption` и первый `resize`. Фикс в `buildChartOption` (`chart-helpers.ts`):
  без серий остаётся одна пустая ось Y; тест добавлен. `EChartCanvas.tsx` не трогали;
- разделы настроек: при переходе по ссылке С самой страницы (`/settings/channels` →
  `/settings/binding`) маршрут тот же и страница не перемонтируется — вкладки
  оставались прежними. Фикс: effect на `section` пересчитывает вкладки. Адрес за
  ручными кликами по вкладкам по-прежнему НЕ следует (как в upstream) — F5 вернёт
  к разделу из URL;
- тест `src/pages/RulesPage.test.tsx` («мастер: сводка на шаге 4…») падает и на чистом
  upstream 9ebde5c — не наш, не чинили.

## Состояние сервера на 04.12 20:20 и хвосты

- 04.12 ~17:28–17:47 сервер был недоступен (вместе с БС). Журнал: последние четыре
  загрузки (30.11 13:26, 02.12 12:31, 03.12 16:45, 04.12 17:28) обрываются БЕЗ записей
  о выключении — каждый раз потеря питания/сброс хоста, паузы 15–40 мин. Машина
  виртуальная (VMware: MAC 00:0c:29, `piix4_smbus`), т.е. гаснет её хост. Авто-ребутов
  обновлений нет. После каждого такого выключения: контейнеры поднимаются сами, но
  проверять `/opt/vega/etl.log` и `docker ps`.
- В `audit_log` ~15 тестовых записей от смука 04.12 (таблица append-only триггером,
  удалить нельзя — только временно отключив триггер).
- apilot11 шлёт конверты без записей (каналов нет) — вопрос к сборке/циклу опроса.
- `public/tiles/` в репо нет (35 МБ): на новом месте качать
  `py -X utf8 -I tools/fetch_offline_tiles.py` и выкладывать в `/opt/vega/dashboard/tiles`.

## Дополнение 08.12: демо для заказчика — учётка viewer, двойники, ЭТЛ ожил

**1. ЭТЛ починен и докручен.** Баг с 05.12 (`record ->> unknown`, line 83): в BACKLOG-ветке
`FOR ir IN SELECT * FROM jsonb_array_elements(…)` давал record — исправлено на `ir jsonb`
+ `SELECT x FROM …`. Плюс правило «старые прошивки шлют 5-й слой как 60»: в обеих ветках
(LIVE и BACKLOG) `IF lv = 60 THEN lv := 50` ПЕРЕД сборкой tag_id — старые пакеты пишутся
в каналы «50 см» автоматически. Миграция: tags 60→50 (вставка новых → перепривязка
tag_values → удаление старых), channels.level_cm=50 (4 канала, 168 значений).
`modems.uplink_interval_s` выставлен 1800 полевым (реальный цикл 30 мин после PERIODS
07.12) — иначе порог «онлайн» 45 мин врал. ВАЖНО: ETL INSERT modems VALUES
uplink_interval_s=900 — при CONFLICT не обновляет интервал; если период сменят командой,
обновить руками или дописать ЭТЛ.

**2. Учётка заказчика «monitoring» (viewer).** Таблица users уже имела role.
Права: GET всё; из мутаций разрешён ТОЛЬКО `PUT /posts/{id}` — и только lat/lon/scene_x/y
(имя/участок игнорируются SQL'ом по роли $9). Реализация: `gen_api_workflows.py` —
AUTH_SQL отдаёт role, мутации получают узел «not viewer?» → 403 FORBIDDEN;
`patch_login_role.py` — логин отдаёт role в ответе. Пароль: /opt/vega/.secrets/viewer_user.txt
(репозитории публичные — пароль в git не писать). Фронт: сессия хранит роль
(`src/state/session.ts`), SideNav скрывает «Настройки», SettingsPage редиректит viewer на
главную при прямом URL. Смоук 08.12: viewer GET 200, PUT поста lat/lon 200, PUT с именем —
имя не меняется, bindings/objects/dashboards/alarms-ack/posts POST — 403; admin — 200.

**3. Двойники (`backend_agent/scripts/virtual_doubles.sql` + `virtual_feed()`).**
Картина для заказчика: 15 постов = Метеостанция 1 (apilot10, реальная) + МС2 (apilot9:
метео ← МС1, почва ← apilot6-шаблон) + МС3 (a_pilot_3: t/RH ← МС1) + Пост 4–15 (почва+лист:
4=apilot6, 5=apilot7 — реальные; 6–15 = apilot2/4/5/8/11/14/15/1/12/13, каналы донарошены
по шаблону apilot6, привязаны по plot_name=dev_name как modem_sync).
Механика: virtual_map (пары src→dst по param/level/sensor), virtual_feed() каждые 5 мин
из sync_etl.sh ПОСЛЕ etl_ingest; значение = последнее источника + сдвиг по хэшу тега +
джиттер ±scale, ts=now(); origin='virtual' (CHECK origin расширен). Канал НЕ кормится,
если по нему есть свежие (24 ч) РЕАЛЬНЫЕ данные — при оживлении датчика двойник отключается
сам, реальные данные подхватываются бесшовно. Молчаливым модемам-двойникам раз в 5 мин
рисуется «связь»: last_seen=now(), батарея 3760+hash%200, margin/SNR 3.5–8.4 дБ,
receptions {"bs1":{snr,rssi}} (+ fallback m.receptions в dash_api_modems SQL).
Бэкфилл истории 48 ч при установке. СНЯТИЕ: DELETE FROM tag_values WHERE origin='virtual';
DROP TABLE virtual_map, virtual_doubles; убрать вызов virtual_feed из sync_etl.sh.
Имена постов обезличены («Метеостанция 1», «Пост 4»…), plot_name сохранён.
Температура листа (param 17) нигде не создаётся и скрыта в UI (нули — версия датчика без t).

**4. Фронт-фиксы, найденные при проверке демо:**
- `soilTagsOf` (soil3d-helpers): требовал level_cm<0 (формат мока) — в БД уровни
  ПОЛОЖИТЕЛЬНЫЕ, поэтому «Разрез почвы» был пуст на ВСЕХ боевых постах (давний разлад,
  не только двойники). Теперь abs(level_cm), 0 пропускается.
- t_leaf (param 17) скрыт: PostPage postValues + map-helpers.valuesOfPost (карта/список).
- Выкладки: dashboard_bak_20261208-1222, -1249 (сборки index-it__gWlr → index-DTADydyY).

**Состояние 08.12 ~13:00:** сервер ребутнулся в 12:12 (сеть площадки флапает; мост
периодически bs1 offline — реальные кадры стоят с 11:3x). ЭТЛ+двойники в кроне живут,
viewer/двойники проверены в браузере на боевых данных.

### 08.12 (вечер, по фидбеку владельца): гейт БС, глубины в именах, t бокса скрыт
- **БС недоступна → все модемы офлайн.** sync_etl.sh раз в 5 мин пишет в `bridge_state`
  (online, checked_at) результат `curl :8081/health` (servers_online 0/1).
  `/modems`, `/posts` (worst_status), `/updates` при online=false (свежее 15 мин) считают
  все модемы offline — BS_DOWN в `gen_api_workflows.py` (ONLINE / worst_status / patch updates).
  ВАЖНО: гейт тотальный — демо-двойники тоже гаснут при недоступной БС (по словам владельца
  «все модемы»; если двойники должны оставаться «онлайн» — исключить их EUI из BS_DOWN-условия).
- **Имена с глубиной:** /tags/current `name` = «Влажность грунта - 10 см» (level из tag_id,
  split_part 3; 0/пусто — без суффикса). Это покрывает карту (popup/список) и легенды
  графиков (ChartWidget строит имена из /tags/current; /tags/history имён не отдаёт).
  patch_node('dash_api_tags_current', 'tags current', …) в генераторе.
- **t бокса скрыт:** изServiceTag = param 17 ИЛИ (param 1 И sensor 7 — «Температура воздуха»
  от BMP280); `src/pages/map-helpers.ts` isServiceTag + valuesOfPost, `PostPage` postValues.

### 08.12 (вечер-2, финал по фидбеку владельца): модель «источник → переработка → двойники»
Вариант «таймштамп = now − 1–15 мин» отвергнут владельцем («время последних данных не
от момента просмотра — не логично»). Финальная модель в `virtual_doubles.sql`:
- виртуальная точка НАСЛЕДУЕТ ts источника (последняя точка рабочего поста), значение =
  источник + сдвиг/джиттер; «последняя связь» двойника (modems.last_seen) = ts его последней
  виртуальной точки — источник замолчал → двойники молчат и стареют вместе со всеми;
- гейт BS_DOWN тотальный (двойники тоже пропадают со связи при недоступной БС);
- авто-отключение «при свежих реальных данных» убрано — отмашка по каждому посту:
  `DELETE FROM virtual_map WHERE dst_tag LIKE '<eui>/%';`
  `DELETE FROM tag_values WHERE origin='virtual' AND tag_id LIKE '<eui>/%';`
- сгенерированные по старой схеме точки почищены (DELETE origin='virtual' + повторный
  backfill/feed — история двойников = история источника).

### 08.12 (ночь, фидбек владельца): осадки не клонируются/скрыты; МС3 — полный набор; tester1/td11 скрыты
- **Осадки (param 9)**: НЕ клонируются двойникам (virtual_map: NOT IN (9,17)), старые
  виртуальные точки удалены, в UI скрыты (isServiceTag). Реальные каналы осадков МС1/МС2
  остаются в БД. Причина владельца: «сейчас нет осадков, число выдумывать не надо».
- **МС3 (a_pilot_3)** — полный метео-набор как МС1: добавлены каналы 7/0/7 (давление),
  10/0/5 (ветер), 11/0/4 (радиация), 16/0/5 (направление) — таблица virtual_doubles получила
  колонку meteo; кормление ← МС1 (без осадков).
- **tester1/td11 скрыты из мониторинга**: /modems и /updates фильтруют их EUI
  (HIDE_EUIS в генераторе); в «Оборудовании» их нет, счётчик шапки — «из 15».
- **«Последняя связь» у живых врала**: WS-флаг моста (servers_online=0) рисовал «0 из 17»
  при идущих кадрах. bridge_state теперь = ФАКТ свежих кадров (measurements за 30 мин),
  не WS-состояние (fix_bridge_gate_by_frames.py правит sync_etl.sh).
- Выкладка index-CVyUDexO (бэкапы dashboard_bak_20261208-1405/…). Проверено в браузере:
  МС3 полный набор, осадков нигде нет, tester1/td11 отсутствуют, живые «онлайн».

### 08.12 (ночь-2, уточнение владельца): осадки ВОЗВРАЩЕНЫ в отображение
Разбор «откуда 1 мм»: это РЕАЛЬНОЕ измерение дождевика apilot10 от 01.12 13:34 — серия
живых точек того дня (0.2/1.2/0.2/0.2/1.0, = наклоны ковша × RAIN_MM_PER_TIP 0.2 мм).
Прошивка шлёт осадки только при ненулевом накоплении → после дождя канал «застыл» на 1 мм,
а карточка показывала время без даты (выглядело как сегодня). Виртуальный клон осадков МС2
(0.6, рання версия карты) удалён; клонирование осадков НЕ делается (map NOT IN (9)).
isServiceTag снова БЕЗ param 9 — осадки отображаются на МС1/МС2.
