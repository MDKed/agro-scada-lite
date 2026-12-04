#!/bin/bash
# почему сервер дашборда перезагружается: журнал предыдущих загрузок, авто-обновления, ИБП
echo "=== boots"; journalctl --list-boots --no-pager 2>/dev/null | tail -7
for b in -1 -2; do
  echo "--- boot $b: последние строки журнала (чем закончилась)"; journalctl -b $b --no-pager -n 7 -o short-iso 2>/dev/null | cut -c1-190
done
echo "=== unattended-upgrades: авто-ребут?"; grep -h -i 'Automatic-Reboot' /etc/apt/apt.conf.d/50unattended-upgrades 2>/dev/null | grep -v '^\s*//' ; ls -la /var/run/reboot-required* 2>/dev/null || echo "reboot-required: нет"
echo "=== timed shutdown/reboot в журнале (все загрузки)"; journalctl --no-pager -o short-iso -g 'Stopping session|Reached target Reboot|Reached target Power-Off|Shutting down|reboot: Restarting|Power key|poweroff|systemd-shutdown' -n 12 2>/dev/null | cut -c1-170
echo "=== UPS/NUT"; which upsc nut-upsc apcaccess 2>/dev/null; upower -e 2>/dev/null | head -3; ls /dev/hidraw* 2>/dev/null | head -3; echo "(пусто = служба ИБП не настроена)"
echo "=== kernel errors (прошлая загрузка)"; journalctl -k -b -1 --no-pager -p err -n 10 -o short-iso 2>/dev/null | cut -c1-200
echo "=== temperature / hardware"; sensors 2>/dev/null | grep -i -e 'Package' -e 'temp1' -e 'Core 0' | head -4; cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null
echo "=== PG после ребута (последняя запись)"; docker exec vega-postgres psql -U vega -d vega -Atc "select 'measurements='||count(*)||' last='||to_char((max(ts) at time zone 'MSK'),'YYYY-MM-DD HH24:MI') from measurements" 2>&1 | tail -1
docker exec vega-postgres psql -U vega -d vega -Atc "select 'tag_values='||count(*)||' last='||to_char((max(ts) at time zone 'MSK'),'YYYY-MM-DD HH24:MI') from tag_values" 2>&1 | tail -1
echo "=== etl tail"; tail -5 /opt/vega/etl.log | cut -c1-200
