#!/bin/bash
# Выкладка фронта 04.12 (дельтой): НАЛОЖЕНИЕ, как rollout_e_front.sh, но архив лёгкий —
# без poliv/, map/ и tiles/ (они уже на сервере и не менялись), докачиваются только новые тайлы.
# С этого ПК:  tar --exclude='./poliv' --exclude='./map' --exclude='./tiles' -czf /tmp/dist_main.tgz -C dist .
#              tar -czf /tmp/tiles_delta.tgz -C public $(cd public && find tiles -type f -newer /tmp/tiles_marker)
#              scp /tmp/dist_main.tgz /tmp/tiles_delta.tgz azb@192.168.105.151:/tmp/
#              ssh azb@192.168.105.151 'bash -s' < rollout_f_front_delta.sh
set -u
TS=$(date +%Y%m%d-%H%M)
echo "=== 1) unpack"
rm -rf /tmp/dist_new && mkdir -p /tmp/dist_new
tar -xzf /tmp/dist_main.tgz -C /tmp/dist_new
[ -f /tmp/tiles_delta.tgz ] && tar -xzf /tmp/tiles_delta.tgz -C /tmp/dist_new
ls /tmp/dist_new | tr '\n' ' '; echo
NEWIDX=$(grep -o 'index-[A-Za-z0-9_-]*\.js' /tmp/dist_new/index.html | head -1)
NEWMAP=$(ls /tmp/dist_new/assets | grep '^ObjectMap-.*\.js$' | head -1)
echo "новая сборка: $NEWIDX | $NEWMAP"
echo "=== 2) backup current -> dashboard_bak_$TS"
sudo cp -a /opt/vega/dashboard "/opt/vega/dashboard_bak_$TS"
echo "=== 3) overlay: старые хэш-ассеты → в новую сборку (no-clobber), затем новая сборка поверх"
cp -rn /opt/vega/dashboard/assets/. /tmp/dist_new/assets/ 2>/dev/null
sudo cp -a /tmp/dist_new/. /opt/vega/dashboard/
echo "assets: $(ls /opt/vega/dashboard/assets | wc -l) | tiles: $(find /opt/vega/dashboard/tiles -name '*.jpg' | wc -l) | map: $(ls /opt/vega/dashboard/map | wc -l) файл(ов)"
echo "новый index.html на месте (1=да): $(grep -c "$NEWIDX" /opt/vega/dashboard/index.html)"
echo "=== 4) probes"
curl -s -o /dev/null -w "index            %{http_code}\n" http://127.0.0.1/dash/
curl -s -o /dev/null -w "new index.js     %{http_code}\n" "http://127.0.0.1/dash/assets/$NEWIDX"
curl -s -o /dev/null -w "ObjectMap chunk  %{http_code}\n" "http://127.0.0.1/dash/assets/$NEWMAP"
for OLD in $(ls /opt/vega/dashboard/assets | grep '^ObjectMap-.*\.js$' | grep -v "$NEWMAP" | head -2); do curl -s -o /dev/null -w "old chunk kept   %{http_code}  ($OLD)\n" "http://127.0.0.1/dash/assets/$OLD"; done
curl -s -o /dev/null -w "zones.geojson    %{http_code} %{size_download}B\n" http://127.0.0.1/dash/map/zones.geojson
curl -s -o /dev/null -w "drawing.png      %{http_code} %{size_download}B\n" http://127.0.0.1/dash/map/drawing.png
curl -s -o /dev/null -w "planner (poliv)  %{http_code} %{size_download}B\n" http://127.0.0.1/dash/poliv/index_single.html
T=$(find /tmp/dist_new/tiles -name '*.jpg' 2>/dev/null | head -1)
[ -n "$T" ] && curl -s -o /dev/null -w "new tile         %{http_code} %{size_download}B  ${T#/tmp/dist_new/}\n" "http://127.0.0.1/dash/${T#/tmp/dist_new/}"
T2=$(find /opt/vega/dashboard/tiles/17 -name '*.jpg' | head -1)
curl -s -o /dev/null -w "old tile         %{http_code} %{size_download}B\n" "http://127.0.0.1/dash/${T2#/opt/vega/dashboard/}"
rm -rf /tmp/dist_new
echo "ROLLBACK: sudo rm -rf /opt/vega/dashboard && sudo cp -a /opt/vega/dashboard_bak_$TS /opt/vega/dashboard"
