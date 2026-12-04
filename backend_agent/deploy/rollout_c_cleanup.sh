#!/bin/bash
# Чистка после смоука + проверка фикса poll.
echo "=== cleanup test rows"
docker exec -i vega-postgres psql -U vega -d vega -P pager=off <<'SQL'
delete from dashboards where name = 'Тест, дашборд';
delete from audit_log where entity = 'dashboard';
delete from audit_log where entity = 'post' and entity_id = '9' and "before"::text like '%тест%';
delete from audit_log where ts < now() - interval '2 hours';
select count(*) audit_left, min(ts) first from audit_log;
SQL
echo "=== poll verification: rows since the fix (14:53)"
docker exec -i vega-postgres psql -U vega -d vega -P pager=off <<'SQL'
select dev_eui, dev_name, count(*) n, min(created_at) first, max(created_at) last, max(fcnt) max_fcnt
  from measurements where created_at > '2026-12-04 14:53:00+03' group by 1,2 order by 1;
select count(*) undefined_total, count(*) filter (where ts_server > '2026-12-04 14:53:00+03') undefined_new from measurements where dev_eui='undefined';
select count(*) twins from measurements m join measurements m2 on m.fcnt=m2.fcnt and m.port=m2.port and m.dev_eui<m2.dev_eui and m.payload_hex=m2.payload_hex;
select count(*) new_tag_values from tag_values where ts_received > '2026-12-04 14:53:00+03';
SQL
echo "=== etl.log tail"
tail -n 8 /opt/vega/etl.log
