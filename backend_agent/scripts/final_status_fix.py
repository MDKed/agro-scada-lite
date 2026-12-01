#!/usr/bin/env python3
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
w = api("GET", "/workflows/" + by_name["dash_api_bindings"])
q = ("WITH closed AS (\n"
     "  UPDATE bindings SET valid_to = now()\n"
     "  WHERE channel_id = $1::int AND valid_to IS NULL RETURNING 1\n"
     "), st AS (\n"
     "  UPDATE channels SET status = 'assigned' WHERE id = $1::int RETURNING 1\n"
     "), ins AS (\n"
     "  INSERT INTO bindings(channel_id, post_id, display_name, range_min, range_max, created_by)\n"
     "  SELECT $1::int, $2::int, COALESCE(NULLIF($5,'-'), pd.name, 'Канал ' || $1::int), $3::double precision, $4::double precision, $6\n"
     "  FROM channels c LEFT JOIN param_dict pd ON pd.code = c.param_code\n"
     "  WHERE c.id = $1::int\n"
     "  RETURNING id, channel_id, post_id, display_name, range_min, range_max, value_offset, factor, valid_from, valid_to, created_by\n"
     ")\n"
     "SELECT COALESCE(json_agg(row_to_json(ins)), '[]'::json) AS out FROM ins")
for n in w["nodes"]:
    if n["name"] == "query":
        n["parameters"]["query"] = q
api("PUT", "/workflows/" + by_name["dash_api_bindings"],
    {"name": w["name"], "nodes": w["nodes"], "connections": w["connections"], "settings": w.get("settings", {})})
print("bindings workflow: + UPDATE channels.status='assigned'")
