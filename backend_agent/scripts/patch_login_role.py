#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Логин отдаёт роль (universal/viewer) — учётка заказчика «monitoring» (08.12).
Правит dash_api_auth_login: SQL «check user» (+role) и код «login response» (role в ответе).
Запуск: ssh azb@… 'sudo python3 -' < patch_login_role.py"""
import json, urllib.request

N8N = "http://127.0.0.1:5678/api/v1"
KEY = open("/opt/vega/.secrets/n8n_api_key").read().strip()

def api(method, path, payload=None):
    req = urllib.request.Request(N8N + path, method=method,
        data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)

w = next(x for x in api("GET", "/workflows?limit=250")["data"] if x["name"] == "dash_api_auth_login")
full = api("GET", "/workflows/" + w["id"])
changed = []
for n in full["nodes"]:
    if n["name"] == "check user" and "SELECT id, login FROM users" in n["parameters"].get("query", ""):
        n["parameters"]["query"] = n["parameters"]["query"].replace(
            "SELECT id, login FROM users",
            "SELECT id, login, COALESCE(role, 'universal') AS role FROM users")
        changed.append(n["name"])
    if n["name"] == "login response" and "role" not in n["parameters"].get("jsCode", ""):
        n["parameters"]["jsCode"] = n["parameters"]["jsCode"].replace(
            "user: { id: u.id, login: u.login }",
            "user: { id: u.id, login: u.login, role: u.role || 'universal' }")
        changed.append(n["name"])
if not changed:
    print("patched already / nothing to do")
    raise SystemExit(0)
body = {"name": full["name"], "nodes": full["nodes"], "connections": full["connections"],
        "settings": full.get("settings") or {}}
if full.get("staticData") is not None:
    body["staticData"] = full["staticData"]
api("PUT", "/workflows/" + full["id"], body)
api("POST", "/workflows/%s/activate" % full["id"])
print("patched:", ", ".join(changed))
