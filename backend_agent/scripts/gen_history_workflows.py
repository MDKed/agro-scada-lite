#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# GET /tags/history (контракт: до 8 ids, from/to, agg raw|avg|min|max, step 15m|1h|1d)
# и POST /posts. Паттерн dash_api_objects; параметры через ';' и '-' (грабли n8n).
import json, urllib.request

N8N = "http://127.0.0.1:5678/api/v1"
KEY = open("/tmp/n8n_api_key").read().strip()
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


def mk(name, path, method, query, repl):
    parse_js = (
        "const q = ($json.query || {});\n"
        "const b = ($json.body || {});\n"
        "const auth = ($json.headers && ($json.headers.authorization || '')) || '';\n"
        "const m = /^Bearer\\s+(.+)$/i.exec(auth);\n"
        "return [{ json: { token: m ? m[1].trim() : '', query: q, body: b } }];")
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
        {"id": "q1", "name": "query", "type": "n8n-nodes-base.postgres", "typeVersion": 2.6,
         "position": [20, 0], "parameters": {"operation": "executeQuery", "query": query,
         "options": {"queryReplacement": repl}}, "credentials": CRED},
        {"id": "w1", "name": "wrap", "type": "n8n-nodes-base.code", "typeVersion": 2,
         "position": [200, 0], "parameters": {"jsCode": "return [{ json: { out: $json.out } }];"}},
        {"id": "r200", "name": "R200", "type": "n8n-nodes-base.respondToWebhook", "typeVersion": 1.1,
         "position": [380, 0], "parameters": {"respondWith": "json", "responseBody": "={{ JSON.stringify($json.out) }}", "options": {"responseCode": 200}}},
    ]
    conns = {
        "WH " + path: {"main": [[{"node": "parse request", "type": "main", "index": 0}], []]},
        "parse request": {"main": [[{"node": "has token?", "type": "main", "index": 0}], []]},
        "has token?": {"main": [[{"node": "session", "type": "main", "index": 0}], [{"node": "R401", "type": "main", "index": 0}]]},
        "session": {"main": [[{"node": "session ok?", "type": "main", "index": 0}], []]},
        "session ok?": {"main": [[{"node": "query", "type": "main", "index": 0}], [{"node": "R401 expired", "type": "main", "index": 0}]]},
        "query": {"main": [[{"node": "wrap", "type": "main", "index": 0}], []]},
        "wrap": {"main": [[{"node": "R200", "type": "main", "index": 0}], []]},
    }
    return {"name": name, "nodes": nodes, "connections": conns, "settings": {}}


HISTORY_SQL = (
    "WITH rng AS (\n"
    "  SELECT $2::timestamptz AS f, $3::timestamptz AS t,\n"
    "         CASE $5 WHEN '15m' THEN interval '15 minutes' WHEN '1d' THEN interval '1 day' ELSE interval '1 hour' END AS bin,\n"
    "         $4 AS agg\n"
    "), raw_pts AS (\n"
    "  SELECT tv.tag_id, jsonb_build_array(tv.ts_measured, tv.value, tv.quality) AS pt\n"
    "  FROM tag_values tv, rng\n"
    "  WHERE tv.tag_id = ANY(string_to_array($1, ';')) AND tv.ts_measured BETWEEN rng.f AND rng.t\n"
    "        AND rng.agg = 'raw'\n"
    "), agg_pts AS (\n"
    "  SELECT tv.tag_id,\n"
    "         jsonb_build_array(date_bin(rng.bin, tv.ts_measured, rng.f),\n"
    "                           CASE rng.agg WHEN 'min' THEN min(tv.value) WHEN 'max' THEN max(tv.value) ELSE avg(tv.value) END,\n"
    "                           CASE WHEN bool_or(tv.quality <> 'good') THEN 'sensor_error' ELSE 'good' END) AS pt\n"
    "  FROM tag_values tv, rng\n"
    "  WHERE tv.tag_id = ANY(string_to_array($1, ';')) AND tv.ts_measured BETWEEN rng.f AND rng.t\n"
    "        AND rng.agg <> 'raw'\n"
    "  GROUP BY tv.tag_id, date_bin(rng.bin, tv.ts_measured, rng.f)\n"
    "), pts AS (\n"
    "  SELECT * FROM raw_pts UNION ALL SELECT * FROM agg_pts\n"
    ")\n"
    "SELECT COALESCE(json_agg(row_to_json(x) ORDER BY x.tag_id), '[]'::json) AS out\n"
    "FROM (\n"
    "  SELECT p.tag_id, COALESCE(pd.unit, '') AS unit,\n"
    "         json_agg(p.pt ORDER BY (p.pt->>0)::timestamptz) AS points\n"
    "  FROM pts p\n"
    "  LEFT JOIN tags t ON t.id = p.tag_id\n"
    "  LEFT JOIN param_dict pd ON pd.code = NULLIF(split_part(p.tag_id, '/', 2), '')::smallint\n"
    "  GROUP BY p.tag_id, pd.unit\n"
    ") x")

POSTS_SQL = (
    "INSERT INTO posts(object_id, name, plot_name, lat, lon, scene_x, scene_y)\n"
    "SELECT NULLIF($1,'-')::int, $2, NULLIF($3,'-'),\n"
    "       CASE WHEN $4 = '-' THEN NULL ELSE $4::double precision END,\n"
    "       CASE WHEN $5 = '-' THEN NULL ELSE $5::double precision END,\n"
    "       CASE WHEN $6 = '-' THEN NULL ELSE $6::double precision END,\n"
    "       CASE WHEN $7 = '-' THEN NULL ELSE $7::double precision END\n"
    "RETURNING row_to_json(posts) AS out")

existing = api("GET", "/workflows?limit=100").get("data", [])
by_name = {w["name"]: w["id"] for w in existing}
for spec in [
    ("dash_api_tags_history", "tags/history", "GET", HISTORY_SQL,
     "={{ $('parse request').first().json.query.ids.split(',').join(';') }},"
     "={{ $('parse request').first().json.query.from }},"
     "={{ $('parse request').first().json.query.to }},"
     "={{ $('parse request').first().json.query.agg || '-' }},"
     "={{ $('parse request').first().json.query.step || '-' }}"),
    ("dash_api_posts_post", "posts", "POST", POSTS_SQL,
     "={{ $('parse request').first().json.body.object_id || '-' }},"
     "={{ $('parse request').first().json.body.name || '-' }},"
     "={{ $('parse request').first().json.body.plot_name || '-' }},"
     "={{ $('parse request').first().json.body.lat || '-' }},"
     "={{ $('parse request').first().json.body.lon || '-' }},"
     "={{ $('parse request').first().json.body.scene_x || '-' }},"
     "={{ $('parse request').first().json.body.scene_y || '-' }}"),
]:
    name, path, method, q, repl = spec
    w = mk(name, path, method, q, repl)
    if name in by_name:
        api("PUT", "/workflows/" + by_name[name],
            {"name": name, "nodes": w["nodes"], "connections": w["connections"], "settings": {}})
        print("updated:", name)
    else:
        r = api("POST", "/workflows", {"name": name, "nodes": w["nodes"],
                "connections": w["connections"], "settings": {}})
        try:
            api("POST", "/workflows/%s/activate" % r["id"])
        except Exception:
            pass
        print("created:", name)
