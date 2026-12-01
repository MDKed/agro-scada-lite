#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# Фикс: n8n queryReplacement выкидывает пустые значения → нумерация $N сдвигается.
# Замена: пустые значения передаются как '-', SQL сравнивает с '-'.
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

def get(name):
    return api("GET", "/workflows/" + by_name[name])

def put(w):
    api("PUT", "/workflows/" + by_name[w["name"]],
        {"name": w["name"], "nodes": w["nodes"], "connections": w["connections"],
         "settings": w.get("settings", {})})

# 1) channels: '-' как плейсхолдер пустого значения
w = get("dash_api_channels")
for n in w["nodes"]:
    if n["name"] == "query":
        n["parameters"]["query"] = n["parameters"]["query"].replace("$1 = ''", "$1 = '-'").replace("$2 = ''", "$2 = '-'")
        n["parameters"]["options"]["queryReplacement"] = ("={{ $('parse request').first().json.query.status || '-' }},"
            "={{ $('parse request').first().json.query.dev_eui || '-' }}")
put(w)
print("dash_api_channels fixed")

# 2) bindings: display_name '-' (пустое имя -> из param_dict)
w = get("dash_api_bindings")
for n in w["nodes"]:
    if n["name"] == "query":
        n["parameters"]["query"] = n["parameters"]["query"].replace("NULLIF($5,'')", "NULLIF($5,'-')")
        n["parameters"]["options"]["queryReplacement"] = ("={{ $json.body.channel_id }},{{ $json.body.post_id }},"
            "={{ $json.body.range_min ?? 0 }},{{ $json.body.range_max ?? 100 }},"
            "={{ $json.body.display_name || '-' }},{{ $('session').first().json.session.login || 'agent' }}")
put(w)
print("dash_api_bindings fixed")

# 3) objects-update: все пустые -> '-'
w = get("dash_api_object_put")
for n in w["nodes"]:
    if n["name"] == "query":
        q = n["parameters"]["query"]
        q = q.replace("NULLIF($1,'')", "NULLIF($1,'-')").replace("NULLIF($2,'')", "NULLIF($2,'-')")
        q = q.replace("$3 = ''", "$3 = '-'").replace("$4 = ''", "$4 = '-'").replace("NULLIF($5,'')", "NULLIF($5,'-')")
        n["parameters"]["query"] = q
        n["parameters"]["options"]["queryReplacement"] = ("={{ $json.body.name || '-' }},{{ $json.body.object_type || '-' }},"
            "={{ $json.body.lat ?? '-' }},{{ $json.body.lon ?? '-' }},"
            "={{ $('parse request').first().json.query.id || $json.body.id || '-' }}")
put(w)
print("dash_api_object_put fixed")
