#!/bin/bash
# Выкладка фронта 04.12 (повторная): НАЛОЖЕНИЕ поверх /opt/vega/dashboard, без удаления
# (живые SW-оболочки догружают старые хэш-ассеты — см. rollout_d_front.sh).
# С этого ПК:  tar --exclude='./poliv' -czf /tmp/dist_20261204.tgz -C dist .
#              scp /tmp/dist_20261204.tgz azb@192.168.105.151:/tmp/dist_20261204.tgz
#              ssh azb@192.168.105.151 'bash -s' < rollout_e_front.sh
set -u
TS=$(date +%Y%m%d-%H%M)
echo "=== 1) unpack"
rm -rf /tmp/dist_new && mkdir -p /tmp/dist_new && tar -xzf /tmp/dist_20261204.tgz -C /tmp/dist_new
ls /tmp/dist_new | tr '\n' ' '; echo
NEWIDX=$(grep -o 'index-[A-Za-z0-9_-]*\.js' /tmp/dist_new/index.html | head -1)
NEWMAP=$(ls /tmp/dist_new/assets | grep '^ObjectMap-.*\.js$' | head -1)
echo "новая сборка: $NEWIDX | $NEWMAP"
echo "=== 2) backup current -> dashboard_bak_$TS"
sudo cp -a /opt/vega/dashboard "/opt/vega/dashboard_bak_$TS"
echo "=== 3) overlay: старые хэш-ассеты → в новую сборку (no-clobber), затем новая сборка поверх"
cp -rn /opt/vega/dashboard/assets/. /tmp/dist_new/assets/
sudo cp -a /tmp/dist_new/. /opt/vega/dashboard/
echo "assets: $(ls /opt/vega/dashboard/assets | wc -l) | tiles: $(find /opt/vega/dashboard/tiles -type f | wc -l) | map: $(ls /opt/vega/dashboard/map | tr '\n' ' ')"
echo "новый index.html на месте (1=да): $(grep -c "$NEWIDX" /opt/vega/dashboard/index.html)"
echo "=== 4) probes"
curl -s -o /dev/null -w "index            %{http_code}\n" http://127.0.0.1/dash/
curl -s -o /dev/null -w "new index.js     %{http_code}\n" "http://127.0.0.1/dash/assets/$NEWIDX"
curl -s -o /dev/null -w "ObjectMap chunk  %{http_code}\n" "http://127.0.0.1/dash/assets/$NEWMAP"
OLDMAP=$(ls /opt/vega/dashboard/assets | grep '^ObjectMap-.*\.js$' | grep -v "$NEWMAP" | head -1)
[ -n "$OLDMAP" ] && curl -s -o /dev/null -w "old chunk kept   %{http_code}  ($OLDMAP)\n" "http://127.0.0.1/dash/assets/$OLDMAP"
curl -s -o /dev/null -w "zones.geojson    %{http_code} %{size_download}B\n" http://127.0.0.1/dash/map/zones.geojson
curl -s -o /dev/null -w "drawing.png      %{http_code} %{size_download}B\n" http://127.0.0.1/dash/map/drawing.png
T=$(find /tmp/dist_new/tiles -name '*.jpg' | head -1); curl -s -o /dev/null -w "tile             %{http_code} %{size_download}B\n" "http://127.0.0.1/dash/${T#/tmp/dist_new/}"
curl -s -o /dev/null -w "planner (poliv)  %{http_code} %{size_download}B\n" http://127.0.0.1/dash/poliv/index_single.html
rm -rf /tmp/dist_new
echo "ROLLBACK: sudo rm -rf /opt/vega/dashboard && sudo cp -a /opt/vega/dashboard_bak_$TS /opt/vega/dashboard"
