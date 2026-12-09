#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Генератор воркфлоу API дашборда (n8n). Единый паттерн:

    webhook → parse request → Bearer → sessions → SQL (Postgres) → JSON

Запуск НА СЕРВЕРЕ:  sudo python3 - < gen_api_workflows.py [--dry] [only=name1,name2]
Идемпотентен: создаёт или обновляет воркфлоу по имени, держит активным.

Важно (проверено на n8n 2.48.7): вебхуки НЕ матчат параметры пути — PUT /posts/5 в n8n
не зарегистрировать. Фронт ходит по контракту (/posts/{id}), а Caddy переписывает такие
маршруты в плоские вебхуки + ?id= (objects-update, posts-update, dashboards-update,
alarms-ack) — см. ../deploy/Caddyfile.

Параметры SQL (queryReplacement): значения через запятую, n8n режет по запятым и выбрасывает
пустые → в parse request всё нормализуется:
  '-'  — поле не передано (не менять) или фильтр не задан;
  '~'  — явный null;
  hex  — свободный текст/JSON (имена, layout) идёт hex-ом и раскрывается в SQL
         convert_from(decode($n,'hex'),'UTF8') — запятые и кавычки не ломают параметры.
"""
import json, sys, time, urllib.error, urllib.request

DRY = "--dry" in sys.argv[1:]
ONLY = None
for a in sys.argv[1:]:
    if a.startswith("only="):
        ONLY = set(a[5:].split(","))

N8N = "http://127.0.0.1:5678/api/v1"
KEY = open("/opt/vega/.secrets/n8n_api_key").read().strip()
CRED = {"postgres": {"id": "klqYIZF2uLE4jl4n", "name": "vega PG (n8n)"}}
AUTH_SQL = ("SELECT COALESCE((SELECT json_build_object('user_id', u.id, 'login', u.login, 'role', COALESCE(u.role, 'universal'))\n"
            "  FROM sessions s JOIN users u ON u.id = s.user_id\n"
            "  WHERE s.token_hash = encode(digest($1, 'sha256'), 'hex') AND s.expires_at > now() LIMIT 1),\n"
            "  'null'::json) AS session")
ERR401 = '{"error":{"code":"UNAUTHORIZED","message":"Токен отсутствует или истёк"}}'
ERR403 = '{"error":{"code":"FORBIDDEN","message":"Учётная запись только для просмотра"}}'
ERR404 = '{"error":{"code":"NOT_FOUND","message":"Не найдено"}}'

PARSE_BASE = r"""
const q = ($json.query || {});
const b = ($json.body && typeof $json.body === 'object' && !Array.isArray($json.body)) ? $json.body : {};
const auth = ($json.headers && ($json.headers.authorization || '')) || '';
const m = /^Bearer\s+(.+)$/i.exec(auth);
const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
// три состояния поля: '-' не передано, '~' явный null, иначе — значение строкой
const tri = (k) => (has(b, k) ? (b[k] === null || b[k] === undefined ? '~' : String(b[k])) : '-');
const num = (v) => (v === null || v === undefined || v === '' ? '-' : String(v));
// текст: hex, чтобы запятые/кавычки не ломали queryReplacement
const txt = (k) => (has(b, k) ? (b[k] === null || b[k] === undefined ? '~' : Buffer.from(String(b[k]), 'utf8').toString('hex')) : '-');
const hex = (v) => Buffer.from(JSON.stringify(v === undefined ? null : v), 'utf8').toString('hex');
const id = String(q.id || b.id || '-');
const p = {};
__EXTRA__
return [{ json: { token: m ? m[1].trim() : '', query: q, body: b, p: p } }];
"""
WRAP_LIST = "return [{ json: { out: $json.out } }];"
WRAP_SINGLE = ("const out = $json.out;\n"
               "return [{ json: { out: out, found: out !== null && out !== undefined } }];")
LOGIN = "={{ $('session').first().json.session ? $('session').first().json.session.login : 'agent' }}"

# «связь» модема считаем от last_seen, а не от поля link_status (его пишут 'online' все подряд).
# 08.12: если мост не видит БС (bridge_state, заполняет sync_etl.sh каждые 5 мин), ВСЕ модемы
# считаются недоступными — независимо от их last_seen. Двойники тоже (решение владельца
# 08.12 вечер: «двойники должны тоже пропадать со связи», таймштампы наследуются от источника).
BS_DOWN = ("(SELECT COALESCE(BOOL_OR(NOT online), false) FROM bridge_state "
           "WHERE checked_at > now() - interval '15 minutes')")
ONLINE = ("CASE WHEN {bs} THEN 'offline' "
          "WHEN {a}.last_seen IS NULL THEN 'offline' "
          "WHEN {a}.last_seen > now() - make_interval(secs => GREATEST(COALESCE({a}.uplink_interval_s, 900) * 3, 1800) + 600) THEN 'online' "
          "WHEN {a}.last_seen > now() - interval '24 hours' THEN 'stale' ELSE 'offline' END")
ONLINE = ONLINE.replace('{bs}', BS_DOWN)
LAST_RX = ("LEFT JOIN LATERAL (SELECT m2.receptions AS rep FROM measurements m2 "
           "WHERE m2.dev_eui = {a}.dev_eui AND m2.port = 2 AND m2.receptions IS NOT NULL "
           "AND m2.receptions <> '{{}}'::jsonb ORDER BY m2.ts_server DESC LIMIT 1) {j} ON true")


def P(k):
    return "={{ $('parse request').first().json.p.%s }}" % k


def Q(k):
    return "={{ $('parse request').first().json.query.%s || '-' }}" % k


def cond(expr):
    return {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2},
            "conditions": [{"id": "c", "leftValue": "={{ %s }}" % expr,
                            "operator": {"type": "boolean", "operation": "true", "singleValue": True}}],
            "combinator": "and"}


def mk(name, path, method, sql, repl="", extra="", single=False, gate=True, code=200,
       viewer=None):
    """viewer: None = авто (мутации получают запрет для роли viewer, GET — без проверки);
    'limited' (posts-update) — без гейта, поля ограничивает сам SQL по роли ($N = роль)."""
    nodes, conns = [], {}
    x = [-1000]

    def nx(y=0):
        x[0] += 200
        return [x[0], y]

    def link(a, b, idx=0):
        outs = conns.setdefault(a, {"main": [[], []]})["main"]
        while len(outs) <= idx:
            outs.append([])
        outs[idx].append({"node": b, "type": "main", "index": 0})

    nodes.append({"id": "wh", "name": "WH " + path, "type": "n8n-nodes-base.webhook", "typeVersion": 2,
                  "position": nx(), "webhookId": (path + "-" + method.lower()).replace("/", "-"),
                  "parameters": {"httpMethod": method, "path": path, "responseMode": "responseNode", "options": {}}})
    nodes.append({"id": "parse", "name": "parse request", "type": "n8n-nodes-base.code", "typeVersion": 2,
                  "position": nx(), "parameters": {"jsCode": PARSE_BASE.replace("__EXTRA__", extra)}})
    link("WH " + path, "parse request")
    prev = "parse request"
    if gate:
        nodes.append({"id": "i1", "name": "has token?", "type": "n8n-nodes-base.if", "typeVersion": 2,
                      "position": nx(), "parameters": {"conditions": cond("$json.token.length > 0"), "options": {}}})
        nodes.append({"id": "r401a", "name": "R401", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                      "position": nx(180), "parameters": {"respondWith": "json", "responseBody": ERR401, "options": {"responseCode": 401}}})
        nodes.append({"id": "sess", "name": "session", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6,
                      "position": nx(), "credentials": CRED,
                      "parameters": {"operation": "executeQuery", "query": AUTH_SQL,
                                     "options": {"queryReplacement": "={{ $json.token }}"}}})
        nodes.append({"id": "i2", "name": "session ok?", "type": "n8n-nodes-base.if", "typeVersion": 2,
                      "position": nx(), "parameters": {"conditions": cond("Boolean($json.session)"), "options": {}}})
        nodes.append({"id": "r401b", "name": "R401 expired", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                      "position": nx(180), "parameters": {"respondWith": "json", "responseBody": ERR401, "options": {"responseCode": 401}}})
        link("parse request", "has token?")
        link("has token?", "session")
        link("has token?", "R401", 1)
        link("session", "session ok?")
        link("session ok?", "R401 expired", 1)
        prev = "session ok?"
        if method != "GET" and viewer is None:
            # роль viewer: любая мутация, кроме явно разрешённой, → 403 (08.12, учётка заказчика)
            nodes.append({"id": "i4", "name": "not viewer?", "type": "n8n-nodes-base.if", "typeVersion": 2,
                          "position": nx(), "parameters": {"conditions": cond(
                              "($json.session && $json.session.role) !== 'viewer'"), "options": {}}})
            nodes.append({"id": "r403", "name": "R403 viewer", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                          "position": nx(180), "parameters": {"respondWith": "json", "responseBody": ERR403, "options": {"responseCode": 403}}})
            link(prev, "not viewer?")
            link("not viewer?", "R403 viewer", 1)
            prev = "not viewer?"
    if sql:
        nodes.append({"id": "q1", "name": "query", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6,
                      "position": nx(), "credentials": CRED,
                      "parameters": {"operation": "executeQuery", "query": sql,
                                     "options": {"queryReplacement": repl}}})
        nodes.append({"id": "w1", "name": "wrap", "type": "n8n-nodes-base.code", "typeVersion": 2,
                      "position": nx(), "parameters": {"jsCode": WRAP_SINGLE if single else WRAP_LIST}})
        link(prev, "query")
        link("query", "wrap")
        prev = "wrap"
    if single:
        nodes.append({"id": "i3", "name": "found?", "type": "n8n-nodes-base.if", "typeVersion": 2,
                      "position": nx(), "parameters": {"conditions": cond("$json.found"), "options": {}}})
        nodes.append({"id": "r404", "name": "R404", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                      "position": nx(180), "parameters": {"respondWith": "json", "responseBody": ERR404, "options": {"responseCode": 404}}})
        link(prev, "found?")
        link("found?", "R404", 1)
        prev = "found?"
    if code == 204:
        nodes.append({"id": "r204", "name": "R204", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                      "position": nx(), "parameters": {"respondWith": "noData", "options": {"responseCode": 204}}})
        link(prev, "R204")
    else:
        nodes.append({"id": "r200", "name": "R200", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                      "position": nx(), "parameters": {"respondWith": "json", "responseBody": "={{ JSON.stringify($json.out) }}",
                                                       "options": {"responseCode": code}}})
        link(prev, "R200")
    return {"name": name, "nodes": nodes, "connections": conns, "settings": {}}


def lst(inner):
    return "SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json) AS out FROM (%s) q" % inner


AUDIT_INS = ('INSERT INTO audit_log(actor, event, entity, entity_id, "before", "after") '
             "SELECT %s, '%s', '%s', %s, (SELECT j FROM prev), row_to_json(upd) FROM upd RETURNING 1")

WF = []

# 08.12 (владелец): тестовые устройства в «мониторинге» не показываются
# (tester1, td11 — отладочные, в Веге остаются)
HIDE_EUIS = "('0800F7FF5052AFAD', '333133376F385A0C')"

# ---------- модемы: реальная связь + последние RSSI/SNR + счётчики каналов ----------
MODEM_COLS = ("m.dev_eui, m.dev_name, m.object_id, m.lorawan_class, m.uplink_interval_s, m.fw_version, m.bat_mv, "
              "mi.id_dev,\n"
              "CASE WHEN m.margin_db IS NULL OR m.margin_db >= 254 THEN NULL ELSE m.margin_db END AS margin_db,\n"
              "COALESCE(mx.rep, NULLIF(m.receptions, '{}'::jsonb), '{}'::jsonb) AS receptions, m.last_seen,\n" + ONLINE.format(a="m") + " AS link_status,\n"
              "(SELECT count(*) FROM channels c WHERE c.dev_eui = m.dev_eui AND c.status = 'assigned') AS channels_assigned,\n"
              "(SELECT count(*) FROM channels c WHERE c.dev_eui = m.dev_eui AND c.status <> 'assigned') AS channels_unassigned")
WF.append(mk("dash_api_modems", "modems", "GET", lst(
    "SELECT " + MODEM_COLS + "\nFROM modems m LEFT JOIN modem_ids mi ON mi.dev_eui = m.dev_eui\n"
    + LAST_RX.format(a="m", j="mx")
    + "\nWHERE m.dev_eui NOT IN " + HIDE_EUIS + "\nORDER BY m.dev_name")))

# ---------- посты: worst_status считается (тревога → offline по связи/БС → ok) ----------
WF.append(mk("dash_api_posts", "posts", "GET", lst(
    "SELECT p.id, p.object_id, p.name, p.plot_name, p.lat, p.lon, p.scene_x, p.scene_y,\n"
    "  CASE\n"
    "    WHEN EXISTS (SELECT 1 FROM alarms a WHERE a.post_id = p.id AND a.state IN ('active_unacked','active_acked')) THEN 'alarm'\n"
    "    WHEN " + BS_DOWN + " OR ls.seen IS NULL THEN 'offline'\n"
    "    WHEN NOT (" + BS_DOWN + ") AND ls.seen > now() - make_interval(secs => GREATEST(COALESCE(ls.iv, 900) * 3, 1800) + 600) THEN 'ok'\n"
    "    ELSE 'offline' END AS worst_status\n"
    "FROM posts p\n"
    "LEFT JOIN LATERAL (SELECT max(m.last_seen) AS seen, max(m.uplink_interval_s) AS iv FROM modems m\n"
    "  WHERE m.dev_eui IN (SELECT c.dev_eui FROM bindings b JOIN channels c ON c.id = b.channel_id\n"
    "                      WHERE b.post_id = p.id AND b.valid_to IS NULL)) ls ON true\n"
    "ORDER BY p.id")))

# ---------- каналы (как было развёрнуто 02.12: join tags + param_dict) ----------
WF.append(mk("dash_api_channels", "channels", "GET", lst(
    "SELECT c.id, c.dev_eui, c.param_code,\n"
    "COALESCE(pd.name, 'Параметр ' || c.param_code) AS param_name,\n"
    "COALESCE(pd.unit, '') AS unit,\n"
    "c.level_cm, c.sensor_no, c.last_value, c.last_ts, c.status,\n"
    "t.id AS tag_id,\n"
    "EXISTS(SELECT 1 FROM bindings b WHERE b.channel_id = c.id AND b.valid_to IS NULL) AS bound\n"
    "FROM channels c\n"
    "LEFT JOIN tags t ON t.channel_id = c.id\n"
    "LEFT JOIN param_dict pd ON pd.code = c.param_code\n"
    "WHERE ($1 = '-' OR c.status = $1) AND ($2 = '-' OR c.dev_eui = $2)\n"
    "ORDER BY c.id"), ",".join([Q("status"), Q("dev_eui")])))

# ---------- POST /bindings (+ аудит) ----------
WF.append(mk("dash_api_bindings", "bindings", "POST", (
    "WITH closed AS (\n"
    "  UPDATE bindings SET valid_to = now() WHERE channel_id = $1::int AND valid_to IS NULL RETURNING 1\n"
    "), st AS (\n"
    "  UPDATE channels SET status = 'assigned' WHERE id = $1::int RETURNING 1\n"
    "), prev AS (\n"
    "  SELECT json_build_object('post_id', b.post_id, 'display_name', b.display_name) AS j FROM bindings b\n"
    "  WHERE b.channel_id = $1::int ORDER BY b.valid_from DESC LIMIT 1\n"
    "), ins AS (\n"
    "  INSERT INTO bindings(channel_id, post_id, display_name, range_min, range_max, created_by)\n"
    "  SELECT $1::int, $2::int,\n"
    "         CASE WHEN $5 = '-' THEN COALESCE(pd.name, 'Канал ' || $1::int) ELSE convert_from(decode($5,'hex'),'UTF8') END,\n"
    "         $3::double precision, $4::double precision, $6\n"
    "  FROM channels c LEFT JOIN param_dict pd ON pd.code = c.param_code\n"
    "  WHERE c.id = $1::int\n"
    "  RETURNING id, channel_id, post_id, display_name, range_min, range_max, value_offset, factor, valid_from, valid_to, created_by\n"
    "), aud AS (\n"
    "  INSERT INTO audit_log(actor, event, entity, entity_id, \"before\", \"after\")\n"
    "  SELECT $6, 'binding.create', 'binding', ins.id::text, (SELECT j FROM prev), row_to_json(ins) FROM ins RETURNING 1)\n"
    "SELECT COALESCE(json_agg(row_to_json(ins)), '[]'::json) AS out FROM ins"),
    ",".join([P("channel_id"), P("post_id"), P("range_min"), P("range_max"), P("display_name"), LOGIN]),
    extra="p.channel_id = tri('channel_id'); p.post_id = tri('post_id');\n"
          "p.range_min = num(b.range_min === undefined ? 0 : b.range_min);\n"
          "p.range_max = num(b.range_max === undefined ? 100 : b.range_max);\n"
          "p.display_name = txt('display_name');"))

# ---------- POST /posts (+ аудит) ----------
COORDS = ("p.object_id = tri('object_id'); p.name = txt('name'); p.plot_name = txt('plot_name');\n"
          "p.lat = tri('lat'); p.lon = tri('lon'); p.scene_x = tri('scene_x'); p.scene_y = tri('scene_y');")
WF.append(mk("dash_api_posts_post", "posts", "POST", (
    "WITH ins AS (\n"
    "  INSERT INTO posts(object_id, name, plot_name, lat, lon, scene_x, scene_y)\n"
    # параметры «-»/«~» нельзя кастовать напрямую: тип параметра выводится из каста и бинд падает
    # ещё до выполнения → NULLIF(…) первым делает параметр текстом
    "  SELECT CASE WHEN $1 IN ('-','~') THEN NULL ELSE NULLIF($1,'~')::int END,\n"
    "         CASE WHEN $2 IN ('-','~') THEN 'Пост' ELSE convert_from(decode($2,'hex'),'UTF8') END,\n"
    "         CASE WHEN $3 IN ('-','~') THEN NULL ELSE convert_from(decode($3,'hex'),'UTF8') END,\n"
    "         CASE WHEN $4 IN ('-','~') THEN NULL ELSE NULLIF($4,'~')::double precision END,\n"
    "         CASE WHEN $5 IN ('-','~') THEN NULL ELSE NULLIF($5,'~')::double precision END,\n"
    "         CASE WHEN $6 IN ('-','~') THEN NULL ELSE NULLIF($6,'~')::double precision END,\n"
    "         CASE WHEN $7 IN ('-','~') THEN NULL ELSE NULLIF($7,'~')::double precision END\n"
    "  RETURNING *),\n"
    "aud AS (\n"
    "  INSERT INTO audit_log(actor, event, entity, entity_id, \"after\")\n"
    "  SELECT $8, 'post.create', 'post', ins.id::text, row_to_json(ins) FROM ins RETURNING 1)\n"
    # всегда ровно одна строка (иначе цепочка не дойдёт до ответа): NULL = не найдено
    "SELECT (SELECT row_to_json(ins) FROM ins) AS out"),
    ",".join([P(k) for k in ("object_id", "name", "plot_name", "lat", "lon", "scene_x", "scene_y")] + [LOGIN]),
    extra=COORDS, single=True))

# ---------- PUT /posts/{id} (BR-FE-9: позиция поста lat/lon + scene_x/y, имя, участок) ----------
# Роль в $9: viewer может менять ТОЛЬКО lat/lon/scene_x/y (демо-учётка заказчика, 08.12)
WF.append(mk("dash_api_posts_put", "posts-update", "PUT", (
    "WITH prev AS (SELECT row_to_json(p) AS j FROM posts p WHERE id = NULLIF($1,'')::int),\n"
    "upd AS (\n"
    "  UPDATE posts SET\n"
    "    name      = CASE WHEN $9 = 'viewer' THEN name WHEN $2 = '-' THEN name ELSE convert_from(decode($2,'hex'),'UTF8') END,\n"
    "    plot_name = CASE WHEN $9 = 'viewer' THEN plot_name WHEN $3 = '-' THEN plot_name WHEN $3 = '~' THEN NULL ELSE convert_from(decode($3,'hex'),'UTF8') END,\n"
    "    lat       = CASE WHEN $4 = '-' THEN lat ELSE NULLIF($4,'~')::double precision END,\n"
    "    lon       = CASE WHEN $5 = '-' THEN lon ELSE NULLIF($5,'~')::double precision END,\n"
    "    scene_x   = CASE WHEN $6 = '-' THEN scene_x ELSE NULLIF($6,'~')::double precision END,\n"
    "    scene_y   = CASE WHEN $7 = '-' THEN scene_y ELSE NULLIF($7,'~')::double precision END\n"
    "  WHERE id = NULLIF($1,'')::int RETURNING *),\n"
    # Ответ мутации — из RETURNING (upd): основной SELECT видит снимок ДО изменения,
    # повторное чтение таблицы вернуло бы старые значения. Всегда одна строка (NULL = не найдено).
    "aud AS (" + AUDIT_INS % ("$8", "post.update", "post", "$1") + ")\n"
    "SELECT (SELECT row_to_json(q) FROM (SELECT id, object_id, name, plot_name, lat, lon, scene_x, scene_y FROM upd) q) AS out"),
    ",".join([P(k) for k in ("id", "name", "plot_name", "lat", "lon", "scene_x", "scene_y")]
            + ["={{ $('session').first().json.session ? $('session').first().json.session.login : 'agent' }}",
               "={{ $('session').first().json.session ? $('session').first().json.session.role : 'universal' }}"]),
    extra="p.id = id;\n" + COORDS.replace("p.object_id = tri('object_id'); ", ""), single=True, viewer="limited"))

# ---------- PUT /objects/{id} (+ аудит; tri-state координат) ----------
WF.append(mk("dash_api_object_put", "objects-update", "PUT", (
    "WITH prev AS (SELECT row_to_json(o) AS j FROM objects o WHERE id = NULLIF($5,'')::int),\n"
    "upd AS (\n"
    "  UPDATE objects SET\n"
    "    name = CASE WHEN $1 = '-' THEN name ELSE convert_from(decode($1,'hex'),'UTF8') END,\n"
    "    object_type = CASE WHEN $2 = '-' THEN object_type ELSE convert_from(decode($2,'hex'),'UTF8') END,\n"
    "    lat = CASE WHEN $3 = '-' THEN lat ELSE NULLIF($3,'~')::double precision END,\n"
    "    lon = CASE WHEN $4 = '-' THEN lon ELSE NULLIF($4,'~')::double precision END\n"
    "  WHERE id = NULLIF($5,'')::int RETURNING *),\n"
    "aud AS (" + AUDIT_INS % ("$6", "object.update", "object", "$5") + ")\n"
    "SELECT (SELECT row_to_json(q) FROM (SELECT id, farm_id, name, object_type, lat, lon, tz FROM upd) q) AS out"),
    ",".join([P("name"), P("object_type"), P("lat"), P("lon"), P("id"), LOGIN]),
    extra="p.id = id; p.name = txt('name'); p.object_type = tri('object_type'); p.lat = tri('lat'); p.lon = tri('lon');",
    single=True))

# ---------- исполнители / команды (таблицы есть, движка команд нет) ----------
ACT_SQL = lst(
    "SELECT a.id, a.dev_eui, a.output_no, a.type, a.name, a.post_id, a.mode, a.mode_changed_at,\n"
    "       a.set_state, a.fact_state, a.fact_until, a.default_duration_s, a.max_duration_s,\n"
    "       COALESCE((SELECT json_agg(json_build_object('id', d.id, 'actuator_id', d.actuator_id, 'action', d.action,\n"
    "                                             'confirm_policy', d.confirm_policy) ORDER BY d.id)\n"
    "                 FROM command_defs d WHERE d.actuator_id = a.id), '[]'::json) AS commands\n"
    "FROM actuators a ORDER BY a.id")
WF.append(mk("dash_api_actuators", "actuators", "GET", ACT_SQL))
WF.append(mk("dash_api_settings_actuators", "settings/actuators", "GET", ACT_SQL))
WF.append(mk("dash_api_commands", "commands", "GET", lst(
    "SELECT c.uuid, c.cmd_id, c.command_def_id, c.source, c.duration_s, c.status, c.status_history,\n"
    "       c.result_code, c.expires_at, c.created_by, c.created_at\n"
    "FROM commands c JOIN command_defs d ON d.id = c.command_def_id\n"
    "WHERE ($1 = '-' OR d.actuator_id = NULLIF($1,'')::int)\n"
    "ORDER BY c.created_at DESC LIMIT COALESCE(NULLIF($2,'')::int, 50)"), ",".join([Q("actuator_id"), Q("limit")])))

# ---------- тревоги ----------
ALARM_COLS = ("a.id, a.alarm_def_id, d.type, COALESCE(d.priority, 3) AS priority, a.object_id, a.post_id, a.message,\n"
              "            a.state, a.value, a.raised_at, a.acked_by, a.acked_at, a.cleared_at, a.escalation_step")
WF.append(mk("dash_api_alarms", "alarms", "GET", lst(
    "SELECT " + ALARM_COLS + "\nFROM alarms a LEFT JOIN alarm_defs d ON d.id = a.alarm_def_id\n"
    "ORDER BY a.raised_at DESC, a.id DESC LIMIT 500")))
WF.append(mk("dash_api_alarms_ack", "alarms-ack", "POST", (
    "WITH upd AS (\n"
    "  UPDATE alarms SET\n"
    "    state = CASE state WHEN 'active_unacked' THEN 'active_acked' WHEN 'cleared_unacked' THEN 'closed' ELSE state END,\n"
    "    acked_by = convert_from(decode($2,'hex'),'UTF8'), acked_at = now()\n"
    "  WHERE id = NULLIF($1,'')::int RETURNING *)\n"
    "SELECT (SELECT row_to_json(q) FROM (SELECT " + ALARM_COLS + "\n"
    "  FROM upd a LEFT JOIN alarm_defs d ON d.id = a.alarm_def_id) q) AS out"),
    ",".join([P("id"), "={{ Buffer.from($('session').first().json.session ? $('session').first().json.session.login : 'agent', 'utf8').toString('hex') }}"]),
    extra="p.id = id;", single=True))

# ---------- правила / расписания: только чтение (движок не подключён — мутации Caddy отвечает 501) ----------
WF.append(mk("dash_api_rules", "rules", "GET", lst(
    "SELECT id, name, condition, action, hysteresis, min_pause_s, on_no_data, fallback_schedule_id, enabled,\n"
    "       approval_status, approved_by, approved_at, last_fired_at FROM rules ORDER BY id")))
WF.append(mk("dash_api_schedules", "schedules", "GET", lst(
    "SELECT id, command_def_id, time, days, duration_s, enabled, approval_status, approved_by, approved_at\n"
    "FROM schedules ORDER BY id")))

# ---------- дашборды (layout виджетов объекта) ----------
WF.append(mk("dash_api_dashboards", "dashboards", "GET", lst(
    "SELECT id, object_id, name, layout FROM dashboards\n"
    "WHERE ($1 = '-' OR object_id = NULLIF($1,'')::int) ORDER BY id"), Q("object_id")))
WF.append(mk("dash_api_dashboards_post", "dashboards", "POST", (
    "WITH ins AS (\n"
    "  INSERT INTO dashboards(object_id, name, layout)\n"
    "  SELECT CASE WHEN $1 IN ('-','~') THEN NULL ELSE NULLIF($1,'~')::int END,\n"
    "         CASE WHEN $2 IN ('-','~') THEN 'Дашборд' ELSE convert_from(decode($2,'hex'),'UTF8') END,\n"
    "         convert_from(decode($3,'hex'),'UTF8')::jsonb\n"
    "  RETURNING *),\n"
    "aud AS (\n"
    "  INSERT INTO audit_log(actor, event, entity, entity_id, \"after\")\n"
    "  SELECT $4, 'dashboard.create', 'dashboard', ins.id::text, row_to_json(ins) FROM ins RETURNING 1)\n"
    "SELECT (SELECT row_to_json(ins) FROM ins) AS out"),
    ",".join([P("object_id"), P("name"), P("layout"), LOGIN]),
    extra="p.object_id = tri('object_id'); p.name = txt('name'); p.layout = hex(b.layout === undefined ? [] : b.layout);",
    single=True))
WF.append(mk("dash_api_dashboards_put", "dashboards-update", "PUT", (
    "WITH prev AS (SELECT row_to_json(d) AS j FROM dashboards d WHERE id = NULLIF($1,'')::int),\n"
    "upd AS (\n"
    "  UPDATE dashboards SET\n"
    "    name   = CASE WHEN $2 = '-' THEN name ELSE convert_from(decode($2,'hex'),'UTF8') END,\n"
    "    layout = CASE WHEN $3 = '-' THEN layout ELSE convert_from(decode($3,'hex'),'UTF8')::jsonb END\n"
    "  WHERE id = NULLIF($1,'')::int RETURNING *),\n"
    "aud AS (" + AUDIT_INS % ("$4", "dashboard.update", "dashboard", "$1") + ")\n"
    "SELECT (SELECT row_to_json(upd) FROM upd) AS out"),
    ",".join([P("id"), P("name"), P("layout"), LOGIN]),
    extra="p.id = id; p.name = txt('name'); p.layout = tri('layout') === '-' ? '-' : hex(b.layout);", single=True))

# ---------- журнал аудита ----------
WF.append(mk("dash_api_audit", "audit", "GET", lst(
    "SELECT id, ts, actor, event, entity, entity_id, \"before\", \"after\" FROM audit_log\n"
    # NULLIF первым: «$1::timestamptz» с параметром '-' падает на бинде (тип выводится из каста)
    "WHERE (NULLIF($1,'-') IS NULL OR ts >= NULLIF($1,'-')::timestamptz)\n"
    "  AND (NULLIF($2,'-') IS NULL OR ts <= NULLIF($2,'-')::timestamptz)\n"
    "  AND ($3 = '-' OR entity = $3) AND ($4 = '-' OR actor = $4)\n"
    "ORDER BY ts DESC, id DESC LIMIT COALESCE(NULLIF($5,'')::int, 100) OFFSET COALESCE(NULLIF($6,'')::int, 0)"),
    ",".join([P(k) for k in ("from", "to", "entity", "actor", "limit", "offset")]),
    extra="p.from = num(q.from); p.to = num(q.to); p.entity = num(q.entity); p.actor = num(q.actor);\n"
          "p.limit = num(q.limit); p.offset = num(q.offset);"))

# ---------- POST /auth/logout: удалить сессию, 204 ----------
WF.append(mk("dash_api_auth_logout", "auth/logout", "POST",
             "DELETE FROM sessions WHERE token_hash = encode(digest($1, 'sha256'), 'hex')", "={{ $json.token }}",
             gate=False, code=204))


def api(method, path, payload=None):
    req = urllib.request.Request(N8N + path, method=method,
        data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        # тело ошибки n8n («Cannot publish workflow: … Missing required credential») — в исключение
        raise RuntimeError("%s %s -> HTTP %s: %s" % (method, path, e.code, e.read().decode("utf-8", "replace")[:400]))


def patch_node(wf_name, node_name, old, new, required=True):
    """Точечная правка SQL в существующем узле (без пересоздания воркфлоу). Идемпотентна."""
    w = next(x for x in api("GET", "/workflows?limit=250")["data"] if x["name"] == wf_name)
    full = api("GET", "/workflows/" + w["id"])
    node = next(n for n in full["nodes"] if n["name"] == node_name)
    sql = node["parameters"]["query"]
    if new in sql:
        print("patched already:", wf_name)
        return
    if old not in sql:
        if required:
            raise RuntimeError("unexpected SQL in %s/%s — refusing to patch" % (wf_name, node_name))
        print("patch not applicable (skip):", wf_name)
        return
    node["parameters"]["query"] = sql.replace(old, new)
    if DRY:
        print("DRY patch:", wf_name)
        return
    body = {"name": full["name"], "nodes": full["nodes"], "connections": full["connections"],
            "settings": full.get("settings") or {}}
    if full.get("staticData") is not None:
        body["staticData"] = full["staticData"]
    api("PUT", "/workflows/" + full["id"], body)
    print("patched:", wf_name)


existing = {w["name"]: w for w in api("GET", "/workflows?limit=250")["data"]}
created, failed = [], []
for w in WF:
    if ONLY and w["name"] not in ONLY:
        continue
    try:
        if DRY:
            created.append(w["name"] + " (dry)")
            continue
        if w["name"] in existing:
            wid = existing[w["name"]]["id"]
            cur = api("GET", "/workflows/" + wid)
            body = dict(w)
            if cur.get("staticData") is not None:
                body["staticData"] = cur["staticData"]
            api("PUT", "/workflows/" + wid, body)
            created.append(w["name"] + " (updated)")
        else:
            wid = api("POST", "/workflows", w)["id"]
            created.append(w["name"] + " (created)")
        try:
            api("POST", "/workflows/%s/activate" % wid)
        except Exception as e:
            print("  activate:", str(e)[:120])
    except Exception as e:
        failed.append((w["name"], str(e)[:240]))

# /updates: связь модемов — тот же расчёт от last_seen, что и в /modems
if not ONLY or "dash_api_updates" in ONLY:
    patch_node("dash_api_updates", "updates",
               "SELECT dev_eui, dev_name, object_id, lorawan_class, uplink_interval_s,\n"
               "             bat_mv, margin_db, receptions, last_seen, link_status\n"
               "      FROM modems WHERE last_seen > $1",
               "SELECT mm.dev_eui, mm.dev_name, mm.object_id, mm.lorawan_class, mm.uplink_interval_s,\n"
               "             mm.bat_mv, CASE WHEN mm.margin_db IS NULL OR mm.margin_db >= 254 THEN NULL ELSE mm.margin_db END AS margin_db,\n"
               "             COALESCE(mm.receptions, '{}'::jsonb) AS receptions, mm.last_seen,\n"
               "             " + ONLINE.format(a="mm") + " AS link_status\n"
               "      FROM modems mm WHERE mm.last_seen > $1 AND mm.dev_eui NOT IN " + HIDE_EUIS, required=False)
    # тип receptions в measurements/modems — jsonb: '{}'::json внутри COALESCE даёт ошибку типов
    patch_node("dash_api_updates", "updates", "COALESCE(mm.receptions, '{}'::json) AS receptions",
               "COALESCE(mm.receptions, '{}'::jsonb) AS receptions", required=False)
    # 08.12: БС недоступна → все модемы офлайн (bridge_state пишет sync_etl.sh)
    patch_node("dash_api_updates", "updates",
               "CASE WHEN mm.last_seen IS NULL THEN 'offline'",
               "CASE WHEN " + BS_DOWN + " THEN 'offline' WHEN mm.last_seen IS NULL THEN 'offline'",
               required=False)
    # 09.12: tags — только ПОСЛЕДНЕЕ значение тега (по ts_measured), а не все строки с
    # ts_received > since. Первый опрос поллера идёт с since=1970: ~30 тыс. строк / ~10 МБ,
    # JSON.stringify в Respond падал по таймауту выражения (500) → баннер «Нет связи» после
    # каждой загрузки/входа. Результат для клиента тот же (он брал последнюю строку тега),
    # правило как в /tags/current; 165 строк за ~3 мс при любом since (LATERAL по индексу).
    # Грабли 09.12: v.tag_id обязателен в SELECT латерали — tv.tag_id читается снаружи; без него
    # узел отвечал 500 (~2 мин на проде). Перед PUT полный текст запроса проверять EXPLAIN'ом
    # в psql ($1 → литерал): --dry проверяет только совпадение old, не сам SQL.
    patch_node("dash_api_updates", "updates",
               "      FROM tag_values tv\n"
               "      JOIN tags t ON t.id = tv.tag_id\n"
               "      LEFT JOIN bindings b ON b.channel_id = t.channel_id AND b.valid_to IS NULL\n"
               "      LEFT JOIN param_dict pd ON pd.code = (split_part(tv.tag_id, '/', 2))::smallint\n"
               "      WHERE tv.ts_received > $1\n",
               "      FROM tags t\n"
               "      JOIN LATERAL (SELECT v.tag_id, v.value, v.quality, v.origin, v.ts_measured, v.ts_received\n"
               "                    FROM tag_values v WHERE v.tag_id = t.id\n"
               "                    ORDER BY v.ts_measured DESC LIMIT 1) tv ON true\n"
               "      LEFT JOIN bindings b ON b.channel_id = t.channel_id AND b.valid_to IS NULL\n"
               "      LEFT JOIN param_dict pd ON pd.code = (split_part(tv.tag_id, '/', 2))::smallint\n"
               "      WHERE tv.ts_received > $1\n",
               required=True)
    # 08.12: /tags_current — имя с глубиной (split_part 3 = level_cm; 0/пусто — без суффикса).
    # required=False: ниже этот же фрагмент расширяется «(24 ч)», и при повторном запуске ни old,
    # ни new здесь уже не совпадают — это не ошибка SQL (неожиданный SQL поймает следующий патч)
    patch_node("dash_api_tags_current", "tags current",
               "COALESCE(b.display_name, pd.name, tv.tag_id) AS name,",
               "CASE WHEN NULLIF(split_part(tv.tag_id, '/', 3), '')::int > 0\n"
               "       THEN COALESCE(b.display_name, pd.name, tv.tag_id) || ' - '\n"
               "            || NULLIF(split_part(tv.tag_id, '/', 3), '')::int || ' см'\n"
               "       ELSE COALESCE(b.display_name, pd.name, tv.tag_id) END AS name,",
               required=False)
    # 08.12 (владелец): осадки — СУММА за последние 24 ч, а не «последнее застывшее значение»
    patch_node("dash_api_tags_current", "tags current",
               "         tv.value,\n         tv.quality,",
               "         CASE WHEN split_part(tv.tag_id, '/', 2) = '9'\n"
               "              THEN COALESCE((SELECT sum(v2.value) FROM tag_values v2\n"
               "                             WHERE v2.tag_id = tv.tag_id\n"
               "                               AND v2.ts_measured > now() - interval '24 hours'), 0)\n"
               "              ELSE tv.value END AS value,\n"
               "         tv.quality,",
               required=True)
    patch_node("dash_api_tags_current", "tags current",
               "ELSE COALESCE(b.display_name, pd.name, tv.tag_id) END AS name,",
               "WHEN split_part(tv.tag_id, '/', 2) = '9'\n"
               "       THEN COALESCE(b.display_name, pd.name, tv.tag_id) || ' (24 ч)'\n"
               "       ELSE COALESCE(b.display_name, pd.name, tv.tag_id) END AS name,",
               required=True)

print("ok:", len(created))
for c in created:
    print("  +", c)
print("failed:", len(failed))
for n, e in failed:
    print("  -", n, e)
