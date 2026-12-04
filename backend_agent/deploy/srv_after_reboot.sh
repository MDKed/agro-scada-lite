#!/bin/bash
# состояние сервера дашборда после (само)перебутки: контейнеры, cron, мост, БС, статика
echo "=== uptime / boot"; uptime; who -b 2>/dev/null; last -x reboot 2>/dev/null | head -4
echo "=== containers"; docker ps --format 'table {{.Names}}\t{{.Status}}\t{{.Image}}'
echo "=== bridge health"; curl -s -m 8 http://127.0.0.1:8081/health | cut -c1-300; echo
echo "=== BS reachable (host -> 192.168.55.226)"; curl -s -m 6 -o /dev/null -w '%{http_code} in %{time_total}s\n' http://192.168.55.226/ || echo "BS no answer"
echo "=== cron etl"; cat /etc/cron.d/vega-etl 2>/dev/null | grep -v '^#'; ls -la /opt/vega/*.log 2>/dev/null | tail -5
echo "=== last etl log lines"; tail -6 /opt/vega/sync_etl.log 2>/dev/null || ls /opt/vega | head -30
echo "=== dashboard dirs"; ls -d /opt/vega/dashboard* | while read d; do printf '%-45s %s\n' "$d" "$(sudo du -sh "$d" | cut -f1)"; done
echo "=== disk"; df -h /opt | tail -1
echo "=== tiles header now"; T=$(find /opt/vega/dashboard/tiles -name '*.jpg' | head -1); curl -sI "http://127.0.0.1/dash/${T#/opt/vega/dashboard/}" | grep -i -e '^HTTP' -e cache-control
echo "=== map on server"; ls -la /opt/vega/dashboard/map
echo "=== index hash on server"; grep -o 'index-[A-Za-z0-9_-]*\.js' /opt/vega/dashboard/index.html | head -1
echo "=== PG quick"; docker exec vega-postgres psql -U vega -d vega -Atc "select 'measurements='||count(*)||' last='||to_char(max(ts) at time zone 'MSK','YYYY-MM-DD HH24:MI') from measurements" 2>&1 | tail -2
