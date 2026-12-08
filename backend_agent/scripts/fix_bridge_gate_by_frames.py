#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Гейт «онлайн» 08.12 (фидбек владельца): при живом канале БС↔сервер WS-флаг моста
(servers_online=0) врал — кадры шли, а дашборд всем рисовал «офлайн». bridge_state теперь
= ФАКТ свежих кадров (measurements за последние 30 минут), а не WS-состояние моста.
Запуск: ssh azb@… 'python3 -' < fix_bridge_gate_by_frames.py   (правит /opt/vega/sync_etl.sh)"""
import io, sys

P = "/opt/vega/sync_etl.sh"
t = open(P, encoding="utf-8").read()
old = """# состояние моста/БС для гейта «онлайн» (08.12) — до virtual_feed
BS_ON=$(curl -s -m 5 http://127.0.0.1:8081/health | grep -o '"servers_online": *[01]' | grep -o '[01]$')
docker exec vega-postgres sh -c "psql -U \$POSTGRES_USER -d \${POSTGRES_DB:-\$POSTGRES_USER} -c \\"DELETE FROM bridge_state; INSERT INTO bridge_state VALUES (${BS_ON:-0}::int::boolean, now());\\"" >> /opt/vega/etl.log 2>&1"""
new = """# состояние связи с БС для гейта «онлайн» (08.12): по ФАКТУ свежих кадров (30 мин), не WS-флагу моста
docker exec vega-postgres sh -c "psql -U \$POSTGRES_USER -d \${POSTGRES_DB:-\$POSTGRES_USER} -c \\"DELETE FROM bridge_state; INSERT INTO bridge_state VALUES (EXISTS (SELECT 1 FROM measurements WHERE created_at > now() - interval '30 minutes'), now());\\"" >> /opt/vega/etl.log 2>&1"""
if new in t:
    print("patched already")
elif old in t:
    open(P, "w", encoding="utf-8", newline="\n").write(t.replace(old, new))
    print("sync_etl.sh patched")
else:
    print("PATTERN NOT FOUND — покажите хвост sync_etl.sh")
    sys.exit(1)
