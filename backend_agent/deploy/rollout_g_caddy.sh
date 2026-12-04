#!/bin/bash
# Caddy 04.12 (шаг G): статика /dash/* — кэш только существующим тайлам, тайлы/подложки/чанки без SPA-fallback.
# validate → reload → пробы; при провале — автоматический откат на бэкап.
# scp backend_agent/deploy/Caddyfile azb@192.168.105.151:/tmp/Caddyfile.new ; ssh … 'bash -s' < this
set -u
TS=$(date +%Y%m%d-%H%M)
CF=/etc/caddy/Caddyfile
BAK=/opt/vega/proxy/Caddyfile.bak-$TS
sudo cp -a /opt/vega/proxy/Caddyfile "$BAK"
sudo cp /tmp/Caddyfile.new /opt/vega/proxy/Caddyfile
restore() {
  echo "!!! CADDY ROLLBACK: $1"
  sudo cp -a "$BAK" /opt/vega/proxy/Caddyfile
  docker exec vega-proxy caddy reload --config "$CF" --adapter caddyfile >/dev/null 2>&1
  echo "restored previous config; probe now: $(curl -s -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1/webhook/posts)"
  exit 1
}
if ! docker exec vega-proxy caddy validate --config "$CF" --adapter caddyfile 2>&1 | tail -2; then restore "validate failed"; fi
docker exec vega-proxy caddy reload --config "$CF" --adapter caddyfile 2>&1 | tail -1 | cut -c1-160
sleep 1
probe() { curl -s -m 8 -o /dev/null -w "%{http_code}" "$1"; }
c=$(probe http://127.0.0.1/webhook/posts); echo "API  /webhook/posts (no auth)      -> $c"; { [ "$c" = "401" ] || [ "$c" = "200" ]; } || restore "API probe failed ($c)"
c=$(probe http://127.0.0.1/dash/);        echo "SPA  /dash/                        -> $c"; [ "$c" = "200" ] || restore "dash probe failed ($c)"
c=$(probe http://127.0.0.1/dash/o/1);     echo "SPA  /dash/o/1 (fallback index)    -> $c"; [ "$c" = "200" ] || restore "SPA fallback failed ($c)"
c=$(probe http://127.0.0.1/dash/settings/equipment); echo "SPA  /dash/settings/equipment      -> $c"; [ "$c" = "200" ] || restore "SPA fallback failed ($c)"
c=$(probe http://127.0.0.1/dash/map/zones.geojson);   echo "статика map/zones.geojson          -> $c"; [ "$c" = "200" ] || restore "static probe failed ($c)"
c=$(probe http://127.0.0.1/dash/poliv/index_single.html); echo "планировщик poliv/index_single.html -> $c"; [ "$c" = "200" ] || restore "planner probe failed ($c)"
echo "=== заголовки и 404"
T=/opt/vega/dashboard/tiles/esri/13/4860/2960.jpg
curl -sI http://127.0.0.1/dash/tiles/esri/13/4860/2960.jpg | grep -i -e '^HTTP' -e cache-control -e content-type -e etag | tr -d '\r' | tr '\n' ' '; echo " <- существующий тайл"
curl -sI http://127.0.0.1/dash/tiles/esri/13/4864/2960.jpg | grep -i -e '^HTTP' -e cache-control -e content-type | tr -d '\r' | tr '\n' ' '; echo " <- отсутствующий тайл (404, без кэша)"
curl -s -o /dev/null -w "отсутствующий чанк    -> %{http_code} %{content_type}\n" http://127.0.0.1/dash/assets/ObjectMap-DOESNOTEXIST.js
curl -s -o /dev/null -w "отсутствующая подложка -> %{http_code} %{content_type}\n" http://127.0.0.1/dash/map/DOESNOTEXIST.png
curl -sI http://127.0.0.1/dash/map/drawing.png | grep -i -e '^HTTP' -e cache-control | tr -d '\r' | tr '\n' ' '; echo " <- drawing.png"
curl -sI http://127.0.0.1/dash/ | grep -i -e '^HTTP' -e cache-control -e etag | tr -d '\r' | tr '\n' ' '; echo " <- index.html"
curl -s -m 8 -o /dev/null -w "unknown webhook -> %{http_code}\n" http://127.0.0.1/webhook/zz-unregistered
curl -s -m 8 -o /dev/null -w "root / (не API) -> %{http_code}\n" http://127.0.0.1/
echo "caddy OK (backup: $BAK)"
