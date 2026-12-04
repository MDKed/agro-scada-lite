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
