#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Экспорт всех воркфлоу n8n (определения без секретов) в JSON на stdout.
Запуск с этого ПК:  ssh azb@192.168.105.151 'sudo python3 -' < export_n8n_workflows.py > out.json
"""
import json, urllib.request

N8N = "http://127.0.0.1:5678/api/v1"
KEY = open("/opt/vega/.secrets/n8n_api_key").read().strip()
req = urllib.request.Request(N8N + "/workflows?limit=250", headers={"X-N8N-API-KEY": KEY})
with urllib.request.urlopen(req, timeout=30) as r:
    data = json.load(r)
out = []
for w in sorted(data.get("data", []), key=lambda x: x["name"]):
    nodes = []
    for n in w.get("nodes", []):
        nodes.append({"name": n.get("name"), "type": n.get("type"), "typeVersion": n.get("typeVersion"),
                      "parameters": n.get("parameters"), "credentials": n.get("credentials"), "onError": n.get("onError")})
    out.append({"name": w["name"], "active": w.get("active"), "nodes": nodes,
                "connections": w.get("connections"), "settings": w.get("settings")})
print(json.dumps(out, ensure_ascii=False, indent=1))
