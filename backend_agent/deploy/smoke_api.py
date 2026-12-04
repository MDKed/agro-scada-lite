#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Смоук API дашборда по контрактным URL (с этого ПК). Пароль — через DASH_PW.
Проверяет: новые GET из таблиц, PUT /posts/{id} (tri-state + hex + аудит), PUT /objects/{id},
POST/PUT /dashboards, 404/501, logout."""
import json, os, sys, urllib.request, urllib.error

BASE = "http://192.168.105.151/webhook"
PW = os.environ["DASH_PW"]
TOKEN = None


def call(method, path, body=None, auth=True):
    req = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body, ensure_ascii=False).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **({"Authorization": "Bearer " + TOKEN} if auth and TOKEN else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip() else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, raw[:200]


st, j = call("POST", "/auth/login", {"login": "dashboard", "password": PW}, auth=False)
print("login:", st)
TOKEN = j["token"]
fails = []


def check(label, ok, detail=""):
    print("  %s %s %s" % ("OK  " if ok else "FAIL", label, detail))
    if not ok:
        fails.append(label)


st, j = call("GET", "/modems")
print("GET /modems:", st)
for m in j:
    print("   %-10s id_dev=%-11s bat=%-5s link=%-7s rx=%-28s ch=%s/%s  last=%s" % (
        m.get("dev_name"), m.get("id_dev"), m.get("bat_mv"), m.get("link_status"),
        json.dumps(m.get("receptions")), m.get("channels_assigned"), m.get("channels_unassigned"),
        (m.get("last_seen") or "")[:16]))
check("modems: 8 rows, id_dev + real link_status", st == 200 and len(j) == 8 and j[0].get("id_dev") is not None
      and any(m["link_status"] == "offline" for m in j) and any(m["link_status"] == "online" for m in j))

st, j = call("GET", "/posts")
print("GET /posts:", st, [(p["id"], p["name"], p.get("worst_status")) for p in j])
check("posts: worst_status computed", st == 200 and all("worst_status" in p for p in j))

for p in ("/actuators", "/commands?actuator_id=1&limit=10", "/alarms", "/rules", "/schedules",
          "/dashboards?object_id=1", "/audit?limit=100&offset=0", "/channels?status=unassigned", "/settings/actuators"):
    st, j = call("GET", p)
    check("GET %s -> 200 list" % p, st == 200 and isinstance(j, list), "-> %s %s" % (st, str(j)[:80]))

# --- PUT /posts/9: координаты + имя с запятой/кавычкой (hex), потом вернуть как было
st, j = call("PUT", "/posts/9", {"lat": 44.5345, "lon": 33.6251, "name": 'Пост, "тест"'})
print("PUT /posts/9:", st, j)
check("PUT /posts/9 coords+name", st == 200 and j.get("lat") == 44.5345 and j.get("name") == 'Пост, "тест"')
st, j = call("PUT", "/posts/9", {"lat": None, "lon": None, "name": "Пост (apilot7)"})
check("PUT /posts/9 explicit null lat/lon", st == 200 and j.get("lat") is None and j.get("name") == "Пост (apilot7)", str(j)[:120])
st, j = call("PUT", "/posts/9999", {"lat": 1})
check("PUT /posts/9999 -> 404 NOT_FOUND", st == 404 and isinstance(j, dict) and j.get("error", {}).get("code") == "NOT_FOUND",
      "-> %s %s" % (st, str(j)[:100]))

# --- PUT /objects/1 (не менять данные — то же имя)
st, j = call("PUT", "/objects/1", {"name": "Золотая Балка"})
check("PUT /objects/1 -> 200 object", st == 200 and isinstance(j, dict) and j.get("id") == 1, str(j)[:140])

# --- dashboards
layout = [{"i": "w1", "x": 0, "y": 0, "w": 4, "h": 3, "type": "card", "tagId": "x", "name": "Тест, с запятой"}]
st, j = call("POST", "/dashboards", {"object_id": 1, "name": "Тест, дашборд", "layout": layout})
print("POST /dashboards:", st, str(j)[:200])
check("POST /dashboards", st == 200 and isinstance(j, dict) and j.get("id") is not None and j.get("layout") == layout)
did = j.get("id") if isinstance(j, dict) else None
if did:
    layout2 = [{"i": "w2", "x": 4, "y": 0, "w": 4, "h": 3}]
    st, j = call("PUT", "/dashboards/%s" % did, {"layout": layout2})
    check("PUT /dashboards/{id}", st == 200 and isinstance(j, dict) and j.get("layout") == layout2, str(j)[:160])

# --- 501 / logout
st, j = call("POST", "/rules", {"name": "x"})
check("POST /rules -> 501 NOT_IMPLEMENTED", st == 501 and isinstance(j, dict) and j["error"]["code"] == "NOT_IMPLEMENTED", str(j)[:140])
st, j = call("GET", "/audit?limit=20&offset=0")
print("GET /audit:", st, [(e["event"], e["entity"], e["entity_id"], e["actor"]) for e in j][:10] if isinstance(j, list) else str(j)[:200])
check("audit has post.update entries", st == 200 and isinstance(j, list) and any(e["event"] == "post.update" for e in j))
st, j = call("GET", "/audit?from=2026-12-04T00:00:00.000%2B03:00&to=2026-12-05T00:00:00.000%2B03:00&entity=post&limit=5&offset=0")
check("audit with filters", st == 200 and isinstance(j, list) and len(j) <= 5)
st, j = call("POST", "/auth/logout")
check("POST /auth/logout -> 204", st == 204, str(st))
st, j = call("GET", "/posts")
check("token invalid after logout -> 401", st == 401)
print("TEST_DASHBOARD_ID=%s" % did)
print("RESULT:", "ALL OK" if not fails else "FAILED: %s" % fails)
