#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Фикс tags/history: agg_pts/raw_pts ссылались на колонки CTE rng вне GROUP BY.
# Замена: прямые выражения от параметров $2/$4/$5 (константы — GROUP BY не нужен).
import json, urllib.request
N8N = "http://127.0.0.1:5678/api/v1"
KEY = open("/tmp/n8n_api_key").read().strip()
def api(method, path, payload=None):
    req = urllib.request.Request(N8N + path, method=method,
        data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)
lst = api("GET", "/workflows?limit=100").get("data", [])
by_name = {w["name"]: w["id"] for w in lst}
w = api("GET", "/workflows/" + by_name["dash_api_tags_history"])
q = ("WITH raw_pts AS (\n"
     "  SELECT tv.tag_id, jsonb_build_array(tv.ts_measured, tv.value, tv.quality) AS pt\n"
     "  FROM tag_values tv\n"
     "  WHERE tv.tag_id = ANY(string_to_array($1, ';'))\n"
     "        AND tv.ts_measured BETWEEN $2::timestamptz AND $3::timestamptz\n"
     "        AND $4 = 'raw'\n"
     "), agg_pts AS (\n"
     "  SELECT tv.tag_id,\n"
     "         jsonb_build_array(date_bin(CASE $5 WHEN '15m' THEN interval '15 minutes' WHEN '1d' THEN interval '1 day' ELSE interval '1 hour' END, tv.ts_measured, $2::timestamptz),\n"
     "                           CASE $4 WHEN 'min' THEN min(tv.value) WHEN 'max' THEN max(tv.value) ELSE avg(tv.value) END,\n"
     "                           CASE WHEN bool_or(tv.quality <> 'good') THEN 'sensor_error' ELSE 'good' END) AS pt\n"
     "  FROM tag_values tv\n"
     "  WHERE tv.tag_id = ANY(string_to_array($1, ';'))\n"
     "        AND tv.ts_measured BETWEEN $2::timestamptz AND $3::timestamptz\n"
     "        AND $4 <> 'raw'\n"
     "  GROUP BY tv.tag_id, date_bin(CASE $5 WHEN '15m' THEN interval '15 minutes' WHEN '1d' THEN interval '1 day' ELSE interval '1 hour' END, tv.ts_measured, $2::timestamptz)\n"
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
for n in w["nodes"]:
    if n["name"] == "query":
        n["parameters"]["query"] = q
api("PUT", "/workflows/" + by_name["dash_api_tags_history"],
    {"name": w["name"], "nodes": w["nodes"], "connections": w["connections"], "settings": w.get("settings", {})})
print("tags/history query fixed")
