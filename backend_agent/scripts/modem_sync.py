#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Синк реестра Vega → каталог дашборда (cron перед etl_ingest, каждые 5 мин; вызывающий скрипт — sync_etl.sh).

1. bridge /devices → UPSERT modems (dev_eui, dev_name; object_id=1).
2. Сэмпл /data_dedup?devEui=…&limit=1 → modem_ids (id_dev → dev_eui): так ЭТЛ и синк знают,
   какому EUI принадлежат кадры с данным id_dev.
3. Исторические 'undefined' в measurements (poll до фикса 04.12.2026 писал dev_eui='undefined',
   см. fix_poll_dev_eui.py):
   - «близнецы» (тот же кадр уже лежит под настоящим EUI) — удаляем;
   - остальные переносим по modem_ids, если атрибутированного кадра ещё нет.
4. Модемам, у которых уже есть каналы: свой пост «Пост (<имя>)» + привязка каналов
   (пользователь может переразнести в «Настройки → Привязка каналов»). Пост без каналов не создаём.
5. Статусы каналов по факту активной привязки.

Пишет SQL в /tmp/modem_sync.sql БЕЗ BEGIN/COMMIT: каждый шаг коммитится сам, ошибка одного
шага не откатывает остальные (04.12: один дубль кадра валил весь синк через ROLLBACK).
"""
import json, urllib.request

BRIDGE = "http://127.0.0.1:8081"
# не создавать посты для служебных/чужих устройств:
NO_POST = ("0800F7FF5052AFAD", "333133376F385A0C")  # tester1, td11


def get(url):
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.load(r)


reg = get(BRIDGE + "/devices").get("devices") or []
devs = []
for d in reg:
    eui = d.get("devEui")
    if eui:
        devs.append((eui, d.get("devName") or ""))

no_post = "','".join(NO_POST)
sql = [
    "CREATE TABLE IF NOT EXISTS modem_ids(id_dev bigint PRIMARY KEY, dev_eui text NOT NULL, "
    "seen_at timestamptz DEFAULT now());",
]

# 1) реестр -> modems (dev_name реальный с сервера; object_id=1 по умолчанию)
for eui, name in devs:
    sql.append(
        "INSERT INTO modems(dev_eui, dev_name, object_id, link_status) "
        "VALUES ('%s', '%s', 1, 'online') "
        "ON CONFLICT (dev_eui) DO UPDATE SET dev_name = COALESCE(NULLIF(EXCLUDED.dev_name,''), modems.dev_name);"
        % (eui, name.replace("'", "''")))

# 2) сэмпл id_dev для устройств реестра
known = 0
for eui, _ in devs:
    try:
        d = get(BRIDGE + f"/data_dedup?devEui={eui}&limit=1")
        it = (d.get("data_list") or [{}])[0]
        id_dev = (it.get("decoded") or {}).get("id_dev")
        if id_dev:
            known += 1
            sql.append(
                "INSERT INTO modem_ids(id_dev, dev_eui) VALUES (%d, '%s') "
                "ON CONFLICT (id_dev) DO UPDATE SET dev_eui = EXCLUDED.dev_eui, seen_at = now();"
                % (int(id_dev), eui))
    except Exception:
        pass  # устройства без истории отвечают 400 — нечего сэмплить

# 3) исторические 'undefined': близнецы → удалить, остальные → перенести
sql.append(
    "WITH tw AS (\n"
    "  DELETE FROM measurements m USING measurements m2\n"
    "   WHERE m.dev_eui = 'undefined' AND m2.dev_eui <> 'undefined'\n"
    "     AND m.fcnt = m2.fcnt AND m.port = m2.port AND m.payload_hex = m2.payload_hex\n"
    "  RETURNING 1)\n"
    "UPDATE measurements m SET dev_eui = mi.dev_eui FROM modem_ids mi\n"
    " WHERE m.dev_eui = 'undefined' AND m.decoded->>'id_dev' = mi.id_dev::text\n"
    "   AND NOT EXISTS (SELECT 1 FROM measurements m2\n"
    "                    WHERE m2.dev_eui <> 'undefined' AND m2.fcnt = m.fcnt AND m2.port = m2.port);")

# 4) модемам С каналами — свой пост + привязка их каналов
sql.append(
    "INSERT INTO posts(object_id, name, plot_name)\n"
    "SELECT 1, 'Пост (' || m.dev_name || ')', m.dev_name FROM modems m\n"
    "WHERE m.dev_name <> '' AND m.dev_eui NOT IN ('" + no_post + "')\n"
    "  AND EXISTS (SELECT 1 FROM channels c WHERE c.dev_eui = m.dev_eui)\n"
    "  AND NOT EXISTS (SELECT 1 FROM posts p WHERE p.plot_name = m.dev_name);")
sql.append(
    "INSERT INTO bindings(channel_id, post_id, display_name, range_min, range_max, created_by)\n"
    "SELECT c.id, p.id, COALESCE(pd.name, 'Параметр ' || c.param_code), 0, 10000, 'modem_sync'\n"
    "FROM channels c JOIN modems m ON m.dev_eui = c.dev_eui\n"
    "JOIN posts p ON p.plot_name = m.dev_name\n"
    "LEFT JOIN param_dict pd ON pd.code = c.param_code\n"
    "WHERE m.dev_eui NOT IN ('" + no_post + "')\n"
    "AND NOT EXISTS (SELECT 1 FROM bindings b WHERE b.channel_id = c.id AND b.valid_to IS NULL);")

# 5) статусы каналов по факту привязки
sql.append(
    "UPDATE channels c SET status = CASE WHEN EXISTS("
    "SELECT 1 FROM bindings b WHERE b.channel_id = c.id AND b.valid_to IS NULL) "
    "THEN 'assigned' ELSE 'unassigned' END;")

open("/tmp/modem_sync.sql", "w", encoding="utf-8").write("\n".join(sql) + "\n")
print("devices in registry:", len(devs), "| id_dev sampled:", known, "| statements:", len(sql))
