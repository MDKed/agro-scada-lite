#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# $json в узле query = вывод session-узла! body.* должен браться через $('parse request').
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
def get(name): return api("GET", "/workflows/" + by_name[name])
def put(w):
    api("PUT", "/workflows/" + by_name[w["name"]],
        {"name": w["name"], "nodes": w["nodes"], "connections": w["connections"], "settings": w.get("settings", {})})

w = get("dash_api_bindings")
for n in w["nodes"]:
    if n["name"] == "query":
        n["parameters"]["options"]["queryReplacement"] = (
            "={{ $('parse request').first().json.body.channel_id }},"
            "={{ $('parse request').first().json.body.post_id }},"
            "={{ $('parse request').first().json.body.range_min ?? 0 }},"
            "={{ $('parse request').first().json.body.range_max ?? 100 }},"
            "={{ $('parse request').first().json.body.display_name || '-' }},"
            "={{ $('session').first().json.session.login || 'agent' }}")
put(w); print("bindings fixed")

w = get("dash_api_object_put")
for n in w["nodes"]:
    if n["name"] == "query":
        n["parameters"]["options"]["queryReplacement"] = (
            "={{ $('parse request').first().json.body.name || '-' }},"
            "={{ $('parse request').first().json.body.object_type || '-' }},"
            "={{ $('parse request').first().json.body.lat ?? '-' }},"
            "={{ $('parse request').first().json.body.lon ?? '-' }},"
            "={{ $('parse request').first().json.query.id || $('parse request').first().json.body.id || '-' }}")
put(w); print("object_put fixed")
