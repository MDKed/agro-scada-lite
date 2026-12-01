#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Генератор dash_api воркфлоу для привязки каналов (Настройки → Привязка каналов)
# и смежных GET-разделов настроек. Паттерн клонирован с dash_api_objects.
# Запуск НА СЕРВЕРЕ: читает n8n_api_key, создаёт воркфлоу через API, активирует.
import json, urllib.request, sys

N8N = "http://127.0.0.1:5678/api/v1"
KEY = open("/opt/vega/.secrets/n8n_api_key").read().strip()
CRED = {"postgres": {"id": "klqYIZF2uLE4jl4n", "name": "vega PG (n8n)"}}
AUTH_SQL = ("SELECT COALESCE((SELECT json_build_object('user_id', u.id, 'login', u.login)\n"
            "  FROM sessions s JOIN users u ON u.id = s.user_id\n"
            "  WHERE s.token_hash = encode(digest($1, 'sha256'), 'hex') AND s.expires_at > now() LIMIT 1),\n"
            "  'null'::json) AS session")


def api(method, path, payload=None):
    req = urllib.request.Request(N8N + path, method=method,
        data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def mk(name, path, method, query=None, repl=None):
    parse_js = (
        "const q = ($json.query || {});\n"
        "const b = ($json.body || {});\n"
        "const auth = ($json.headers && ($json.headers.authorization || '')) || '';\n"
        "const m = /^Bearer\\s+(.+)$/i.exec(auth);\n"
        "const devs = {'1195136912':'000090573C470968','1195136944':'0000B0573C470968','1195136956':'0000BC573C470968'};\n"
        "return [{ json: { token: m ? m[1].trim() : '', query: q, body: b,\n"
        "  login: ((() => { try { const s = JSON.parse($json.session || 'null'); return s && s.login ? s.login : 'agent'; } catch(e){ return 'agent'; } })()) } }];")
    # login берётся из session-узла ниже, поэтому простой заглушки хватит не везде —
    # в 'Сборка' login подставляется из session-узла expression'ом.
    nodes = [
        {"id": "wh1", "name": "WH " + path, "type": "n8n-nodes-base.webhook", "typeVersion": 2,
         "position": [-880, 0], "webhookId": (path + "-" + method.lower()).replace("/", "-"),
         "parameters": {"httpMethod": method, "path": path, "responseMode": "responseNode", "options": {}}},
        {"id": "p1", "name": "parse request", "type": "n8n-nodes-base.code", "typeVersion": 2,
         "position": [-700, 0], "parameters": {"jsCode": parse_js}},
        {"id": "i1", "name": "has token?", "type": "n8n-nodes-base.if", "typeVersion": 2,
         "position": [-520, 0], "parameters": {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2}, "conditions": [{"id": "c1", "leftValue": "={{ $json.token.length > 0 }}", "operator": {"type": "boolean", "operation": "true", "singleValue": True}}], "combinator": "and"}, "options": {}}},
        {"id": "r401a", "name": "R401", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
         "position": [-340, 140], "parameters": {"respondWith": "json", "responseBody": "{\"error\":{\"code\":\"UNAUTHORIZED\",\"message\":\"Токен отсутствует или истёк\"}}", "options": {"responseCode": 401}}},
        {"id": "s1", "name": "session", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6,
         "position": [-340, 0], "parameters": {"operation": "executeQuery", "query": AUTH_SQL,
         "options": {"queryReplacement": "={{ $json.token }}"}}, "credentials": CRED},
        {"id": "i2", "name": "session ok?", "type": "n8n-nodes-base.if", "typeVersion": 2,
         "position": [-160, 0], "parameters": {"conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "loose", "version": 2}, "conditions": [{"id": "c2", "leftValue": "={{ Boolean($json.session) }}", "operator": {"type": "boolean", "operation": "true", "singleValue": True}}], "combinator": "and"}, "options": {}}},
        {"id": "r401b", "name": "R401 expired", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
         "position": [20, 140], "parameters": {"respondWith": "json", "responseBody": "{\"error\":{\"code\":\"UNAUTHORIZED\",\"message\":\"Токен отсутствует или истёк\"}}", "options": {"responseCode": 401}}},
    ]
    conns = {
        "WH " + path: {"main": [[{"node": "parse request", "type": "main", "index": 0}], []]},
        "parse request": {"main": [[{"node": "has token?", "type": "main", "index": 0}], []]},
        "has token?": {"main": [[{"node": "session", "type": "main", "index": 0}], [{"node": "R401", "type": "main", "index": 0}]]},
        "session": {"main": [[{"node": "session ok?", "type": "main", "index": 0}], []]},
        "session ok?": {"main": [[{"node": "query" if query else "R200", "type": "main", "index": 0}], [{"node": "R401 expired", "type": "main", "index": 0}]]},
    }
    if query:
        nodes.append({"id": "q1", "name": "query", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6,
                      "position": [20, 0], "parameters": {"operation": "executeQuery", "query": query,
                      "options": {"queryReplacement": repl or ""}}, "credentials": CRED})
        nodes.append({"id": "w1", "name": "wrap", "type": "n8n-nodes-base.code", "typeVersion": 2,
                      "position": [200, 0], "parameters": {"jsCode": "return [{ json: { out: $json.out } }];"}})
        nodes.append({"id": "r200", "name": "R200", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                      "position": [380, 0], "parameters": {"respondWith": "json", "responseBody": "={{ JSON.stringify($json.out) }}", "options": {"responseCode": 200}}})
        conns["query"] = {"main": [[{"node": "wrap", "type": "main", "index": 0}], []]}
        conns["wrap"] = {"main": [[{"node": "R200", "type": "main", "index": 0}], []]}
    else:
        nodes.append({"id": "r200", "name": "R200", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
                      "position": [200, 0], "parameters": {"respondWith": "json", "responseBody": "{\"status\":\"ok\"}", "options": {"responseCode": 200}}})
    return {"name": name, "nodes": nodes, "connections": conns, "settings": {}}


WF = []
# 1) GET /posts
WF.append(mk("dash_api_posts", "posts", "GET",
    "SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json) AS out\n"
    "FROM (SELECT id, object_id, name, plot_name, lat, lon, scene_x, scene_y FROM posts ORDER BY id) q"))
# 2) GET /modems
WF.append(mk("dash_api_modems", "modems", "GET",
    "SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json) AS out\n"
    "FROM (SELECT dev_eui, dev_name, object_id, lorawan_class, uplink_interval_s, fw_version,\n"
    "             bat_mv, margin_db, last_seen, link_status FROM modems ORDER BY dev_eui) q"))
# 3) GET /channels?status=&dev_eui=
WF.append(mk("dash_api_channels", "channels", "GET",
    "SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json) AS out\n"
    "FROM (SELECT c.id, c.dev_eui, c.param_code, c.level_cm, c.sensor_no, c.last_value, c.last_ts, c.status,\n"
    "             EXISTS(SELECT 1 FROM bindings b WHERE b.channel_id = c.id AND b.valid_to IS NULL) AS bound\n"
    "      FROM channels c\n"
    "      WHERE ($1 = '' OR c.status = $1) AND ($2 = '' OR c.dev_eui = $2)\n"
    "      ORDER BY c.id) q",
    "={{ $('parse request').first().json.query.status || '' }},{{ $('parse request').first().json.query.dev_eui || '' }}"))
# 4) POST /bindings
WF.append(mk("dash_api_bindings", "bindings", "POST",
    "WITH closed AS (\n"
    "  UPDATE bindings SET valid_to = now()\n"
    "  WHERE channel_id = $1 AND valid_to IS NULL RETURNING 1\n"
    "), ins AS (\n"
    "  INSERT INTO bindings(channel_id, post_id, display_name, range_min, range_max, created_by)\n"
    "  SELECT $1, $2, COALESCE(NULLIF($5,''), pd.name, 'Канал ' || $1), $3, $4, $6\n"
    "  FROM channels c LEFT JOIN param_dict pd ON pd.code = c.param_code\n"
    "  WHERE c.id = $1\n"
    "  RETURNING id, channel_id, post_id, display_name, range_min, range_max, value_offset, factor, valid_from, valid_to, created_by\n"
    ")\n"
    "SELECT COALESCE(json_agg(row_to_json(ins)), '[]'::json) AS out FROM ins",
    "={{ $json.body.channel_id }},{{ $json.body.post_id }},{{ $json.body.range_min ?? 0 }},{{ $json.body.range_max ?? 100 }},{{ $json.body.display_name || '' }},{{ $('session').first().json.session ? JSON.parse($('session').first().json.session).login : 'agent' }}"))
# 5) GET /settings/channels
WF.append(mk("dash_api_settings_channels", "settings/channels", "GET",
    "SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json) AS out\n"
    "FROM (SELECT id, dev_eui, param_code, level_cm, sensor_no, first_seen, last_value, last_ts, status FROM channels ORDER BY id) q"))
# 6) GET /settings/param_dict
WF.append(mk("dash_api_settings_param_dict", "settings/param_dict", "GET",
    "SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json) AS out FROM (SELECT code, name, unit FROM param_dict ORDER BY code) q"))
# 7-10) пустые разделы настроек (MVP: справочники ещё не заводились)
for sec in ["command_defs", "alarm_defs", "chains", "actuators"]:
    WF.append(mk("dash_api_settings_" + sec, "settings/" + sec, "GET",
        "SELECT '[]'::json AS out"))
# 11) GET /settings/client
WF.append(mk("dash_api_settings_client", "settings/client", "GET",
    "SELECT COALESCE((SELECT row_to_json(cs) FROM client_settings cs LIMIT 1), '{}'::json) AS out"))
# 12) PUT /settings/client (MVP: no-op, отвечаем текущим)
WF.append(mk("dash_api_settings_client_put", "settings/client", "PUT",
    "SELECT COALESCE((SELECT row_to_json(cs) FROM client_settings cs LIMIT 1), '{}'::json) AS out"))
# 13) PUT /objects/:id (webhook path c :id не матчится в n8n — берём id из query/body)
WF.append(mk("dash_api_object_put", "objects-update", "PUT",
    "UPDATE objects SET\n"
    "  name = COALESCE(NULLIF($1,''), name),\n"
    "  object_type = COALESCE(NULLIF($2,''), object_type),\n"
    "  lat = CASE WHEN $3 = '' THEN lat ELSE $3::double precision END,\n"
    "  lon = CASE WHEN $4 = '' THEN lon ELSE $4::double precision END\n"
    "WHERE id = NULLIF($5,'')::int\n"
    "RETURNING (SELECT COALESCE(json_agg(row_to_json(q)), '[]'::json)\n"
    "           FROM (SELECT id, farm_id, name, object_type, lat, lon, tz FROM objects WHERE id = NULLIF($5,'')::int) q) AS out",
    "={{ $json.body.name || '' }},{{ $json.body.object_type || '' }},{{ $json.body.lat ?? '' }},{{ $json.body.lon ?? '' }},{{ $('parse request').first().json.query.id || $json.body.id || '' }}"))

created, failed = [], []
for w in WF:
    try:
        existing = api("GET", "/workflows?limit=100")
        dup = [x for x in existing.get("data", []) if x["name"] == w["name"]]
        if dup:
            wid = dup[0]["id"]
            api("PUT", "/workflows/" + wid, {"name": w["name"], "nodes": w["nodes"],
                "connections": w["connections"], "settings": w.get("settings", {})})
            created.append(w["name"] + " (updated)")
        else:
            r = api("POST", "/workflows", {"name": w["name"], "nodes": w["nodes"],
                    "connections": w["connections"], "settings": w.get("settings", {})})
            wid = r["id"]
            created.append(w["name"])
        try:
            api("POST", "/workflows/%s/activate" % wid)
        except Exception:
            pass
    except Exception as e:
        failed.append((w["name"], str(e)[:200]))

print("created/updated:", len(created))
for c in created:
    print("  +", c)
print("failed:", len(failed))
for n, e in failed:
    print("  -", n, e)
