#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 1) фикс POST /posts: NULLIF вместо CASE (PG кастует параметр до CASE -> '-'
#    ломал ::double precision); 2) создание 3 постов; 3) привязка 16 каналов.
import json, os, urllib.request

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
w = api("GET", "/workflows/" + by_name["dash_api_posts_post"])
for n in w["nodes"]:
    if n["name"] == "query":
        q = n["parameters"]["query"]
        for i in (4, 5, 6, 7):
            q = q.replace("CASE WHEN $%d = '-' THEN NULL ELSE $%d::double precision END" % (i, i),
                          "NULLIF($%d,'-')::double precision" % i)
        n["parameters"]["query"] = q
api("PUT", "/workflows/" + by_name["dash_api_posts_post"],
    {"name": w["name"], "nodes": w["nodes"], "connections": w["connections"], "settings": w.get("settings", {})})
print("posts workflow: NULLIF fix applied")

# --- рабочие вызовы через API (UTF-8 без курль-костылей) ---
def call(method, path, payload, token):
    req = urllib.request.Request("http://127.0.0.1:5678/webhook/" + path, method=method,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

# пароль — ТОЛЬКО через переменную окружения (DASH_PW='…' sudo -E python3 - < …);
# в репозиторий не записывать: репо и форк публичные
TOKEN = call("POST", "auth/login", {"login": "dashboard", "password": os.environ["DASH_PW"]}, "")["token"]

posts = [
    {"object_id": 1, "name": "Пост 1 (apilot10)", "plot_name": "apilot10"},
    {"object_id": 1, "name": "Пост 2 (apilot9)",  "plot_name": "apilot9"},
    {"object_id": 1, "name": "Пост 3 (a_pilot_3)","plot_name": "a_pilot_3"},
]
for p in posts:
    r = call("POST", "posts", p, TOKEN)
    print("post created:", r.get("id"), r.get("name"))

# привязка: все каналы модема -> его пост
modems = call("GET", "modems", None, TOKEN)
channels = call("GET", "channels", None, TOKEN)
posts = call("GET", "posts", None, TOKEN)
plot2post = {p["plot_name"]: p["id"] for p in posts if p.get("plot_name")}
n = 0
for c in channels:
    m = next((m for m in modems if m["dev_eui"] == c["dev_eui"]), None)
    pid = plot2post.get((m or {}).get("dev_name", ""))
    if not pid:
        continue
    r = call("POST", "bindings", {"channel_id": c["id"], "post_id": pid,
             "range_min": 0, "range_max": 1000}, TOKEN)
    n += 1
print("bindings created:", n)
final = call("GET", "channels", None, TOKEN)
print("channels bound:", sum(1 for c in final if c.get("bound")), "of", len(final))
