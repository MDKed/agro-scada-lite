#!/bin/bash
# Выкатка 04.12 (шаг A): новый modem_sync.py + чистка пустого autopost + прогон синка.
# Запуск с этого ПК:  scp modem_sync.py azb@192.168.105.151:/tmp/modem_sync.py && ssh azb@192.168.105.151 'bash -s' < rollout_a_sync.sh
set -u
echo "=== poll workflow state (фикс применяется отдельным скриптом)"
echo "=== backup + install modem_sync.py"
sudo cp -a /opt/vega/modem_sync.py /opt/vega/modem_sync.py.bak-20261204
sudo cp /tmp/modem_sync.py /opt/vega/modem_sync.py
sudo chmod 755 /opt/vega/modem_sync.py
grep -c "BEGIN;" /opt/vega/modem_sync.py | sed 's/^/BEGIN-строк в новом синке (ожидание 0): /'
echo "=== пустой autopost apilot11 (0 каналов) -> удалить"
docker exec -i vega-postgres psql -U vega -d vega -P pager=off <<'SQL'
select id, name, plot_name, (select count(*) from bindings b where b.post_id = p.id) nbind from posts p where p.plot_name = 'apilot11';
delete from posts p where p.plot_name = 'apilot11' and not exists (select 1 from bindings b where b.post_id = p.id);
SQL
echo "=== run sync+etl"
/opt/vega/sync_etl.sh; echo "exit=$?"
echo "=== log tail"
tail -n 14 /opt/vega/etl.log
PSQL="docker exec vega-postgres psql -U vega -d vega -P pager=off"
echo "=== undefined rows left"
$PSQL -c "select count(*) undefined_rows from measurements where dev_eui='undefined'"
echo "=== twins"
$PSQL -c "select count(*) twins from measurements m join measurements m2 on m.dev_eui=m2.fcnt and false" >/dev/null
$PSQL -c "select count(*) twins from measurements m join measurements m2 on m.fcnt=m2.fcnt and m.port=m2.port and m.dev_eui<m2.dev_eui and m.payload_hex=m2.payload_hex"
echo "=== channels by modem/status"
$PSQL -c "select m.dev_name, c.status, count(*) from channels c left join modems m on m.dev_eui=c.dev_eui group by 1,2 order by 1,2"
echo "=== posts/bindings"
$PSQL -c "select p.id, p.name, p.plot_name, (select count(*) from bindings b where b.post_id=p.id and b.valid_to is null) nbind, p.lat, p.lon from posts p order by p.id"
$PSQL -c "select count(*) filter (where valid_to is null) active, count(*) total from bindings"
