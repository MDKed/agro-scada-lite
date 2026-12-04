#!/bin/bash
# Выкатка 04.12 (шаг B): воркфлоу API (генератор) + Caddy (маршруты /{id}, 501, tiles).
# С этого ПК:  scp gen_api_workflows.py azb@192.168.105.151:/tmp/ && scp Caddyfile azb@192.168.105.151:/tmp/Caddyfile.new
#              ssh azb@192.168.105.151 'bash -s' < rollout_b_api.sh
# Caddy: validate → reload → проба API; при провале пробы — автоматический откат на бэкап.
set -u
echo "=== 1) workflows (generator)"
sudo python3 /tmp/gen_api_workflows.py
echo "=== 2) caddy: backup + install + validate"
sudo cp -a /opt/vega/proxy/Caddyfile /opt/vega/proxy/Caddyfile.bak-20261204
sudo cp /tmp/Caddyfile.new /opt/vega/proxy/Caddyfile
CF=/etc/caddy/Caddyfile
restore() {
  echo "!!! CADDY ROLLBACK: $1"
  sudo cp -a /opt/vega/proxy/Caddyfile.bak-20261204 /opt/vega/proxy/Caddyfile
  docker exec vega-proxy caddy reload --config "$CF" --adapter caddyfile >/dev/null 2>&1
  echo "restored previous config; probe now: $(curl -s -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1/webhook/posts)"
}
if ! docker exec vega-proxy caddy validate --config "$CF" --adapter caddyfile 2>&1 | tail -2; then
  restore "validate failed"
  exit 1
fi
docker exec vega-proxy caddy reload --config "$CF" --adapter caddyfile 2>&1 | tail -1 | cut -c1-140
sleep 1
code=$(curl -s -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1/webhook/posts)
echo "probe /webhook/posts (no auth) -> $code"
if [ "$code" != "401" ] && [ "$code" != "200" ]; then restore "API probe failed ($code)"; exit 1; fi
code=$(curl -s -m 8 -o /dev/null -w '%{http_code}' http://127.0.0.1/dash/)
echo "probe /dash/ -> $code"
[ "$code" = "200" ] || { restore "dash probe failed ($code)"; exit 1; }
echo "caddy OK"
echo "=== 3) routing probes"
curl -s -m 8 -w " [%{http_code}]\n" -X POST http://127.0.0.1/webhook/rules -H 'Content-Type: application/json' -d '{}' | cut -c1-210
curl -s -m 8 -w " [%{http_code}]\n" -X PUT http://127.0.0.1/webhook/posts/9 -H 'Content-Type: application/json' -d '{}' | cut -c1-140
curl -s -m 8 -w " [%{http_code}]\n" -X PUT http://127.0.0.1/webhook/objects/1 -H 'Content-Type: application/json' -d '{}' | cut -c1-140
curl -s -m 8 -w " [%{http_code}]\n" http://127.0.0.1/webhook/zz-unregistered | cut -c1-90
