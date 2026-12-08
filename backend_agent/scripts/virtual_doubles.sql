-- ============================================================================
-- Виртуальные двойники постов (08.12.2026, v2) — демо для заказчика.
-- 15 постов = Метеостанция 1–3 + Пост 4–15:
--   МС1 = apilot10 (0000B057…) — РЕАЛЬНАЯ
--   МС2 = apilot9  (0000BC57…) — метео (свои каналы) + ПОЧВА ← apilot6-шаблон; БЕЗ листа
--   МС3 = a_pilot_3(0000905…)  — только метео (t/RH), данные ← МС1
--   Пост 4=apilot6, 5=apilot7 — реальные; 6=apilot2, 7=apilot4, 8=apilot5, 9=apilot8,
--   10=apilot11, 11=apilot14, 12=apilot15, 13=apilot1, 14=apilot12, 15=apilot13 —
--   почва+лист (у 7/8 почва реальная, воздух ← МС1).
-- Значения origin='virtual' (в CHECK-констрейнт origin добавлен 'virtual').
-- МОДЕЛЬ (08.12 вечер, владелец): данные поступают на РАБОЧИЙ пост (источник), а
-- «переработанные» (сдвиг по тегу + джиттер значения, ТАЙМШТАМП ИСТОЧНИКА) раздаются
-- двойникам. Источник замолчал / БС недоступна → двойники молчат, стареют и пропадают
-- со связи вместе со всеми (гейт BS_DOWN в API тотальный).
-- Температура листа (17) не создаётся и не показывается.
-- КРОН: virtual_feed() вызывается из sync_etl.sh после etl_ingest().
-- СНЯТИЕ: DELETE FROM tag_values WHERE origin='virtual'; DROP TABLE virtual_map, virtual_doubles;
--         убрать вызов из sync_etl.sh; посты/переименования — по решению владельца.
-- «ОТМАШКА» по посту (вернуть реальные данные, двойника снять):
--   DELETE FROM virtual_map WHERE dst_tag LIKE '<eui>/%';
--   DELETE FROM tag_values WHERE origin='virtual' AND tag_id LIKE '<eui>/%';
-- ============================================================================
\set ON_ERROR_STOP on

-- ── 0) origin='virtual' в CHECK-констрейнт (idempotent)
ALTER TABLE tag_values DROP CONSTRAINT IF EXISTS tag_values_origin_check;
ALTER TABLE tag_values ADD CONSTRAINT tag_values_origin_check
  CHECK (origin IN ('live', 'backlog', 'virtual'));

BEGIN;

-- ── 1) реестр двойников (meteo = досоздать недостающие метео-каналы по шаблону МС1)
CREATE TABLE IF NOT EXISTS virtual_doubles(
  eui text PRIMARY KEY,
  soil boolean NOT NULL DEFAULT true,
  leaf boolean NOT NULL DEFAULT true,
  meteo boolean NOT NULL DEFAULT false,
  fake_link boolean NOT NULL DEFAULT false);
ALTER TABLE virtual_doubles ADD COLUMN IF NOT EXISTS soil boolean;
ALTER TABLE virtual_doubles ADD COLUMN IF NOT EXISTS leaf boolean;
ALTER TABLE virtual_doubles ADD COLUMN IF NOT EXISTS meteo boolean;
UPDATE virtual_doubles SET soil = true, leaf = true, meteo = false
WHERE soil IS NULL OR leaf IS NULL OR meteo IS NULL;
INSERT INTO virtual_doubles(eui, soil, leaf, meteo, fake_link) VALUES
 ('0000BC573C470968', true,  false, false, true),  -- МС2  apilot9: метео уже полный
 ('000090573C470968', false, false, true,  true),  -- МС3  a_pilot_3: добавить ветер/рад/давление (без осадков!)
 ('0000E0573C470968', true,  true,  false, false), -- Пост 6  apilot2
 ('0000D8573C470968', true,  true,  false, false), -- Пост 7  apilot4  (почва реальная)
 ('0000DC573C470968', true,  true,  false, false), -- Пост 8  apilot5  (почва реальная)
 ('0000F8B9AC470968', true,  true,  false, false), -- Пост 9  apilot8
 ('000094B9AC470968', true,  true,  false, false), -- Пост 10 apilot11 (кадры ходят)
 ('0000D4573C470968', true,  true,  false, true),  -- Пост 11 apilot14
 ('00008CB9AC470968', true,  true,  false, true),  -- Пост 12 apilot15
 ('0000A8573C470968', true,  true,  false, true),  -- Пост 13 apilot1
 ('0000B8573C470968', true,  true,  false, true),  -- Пост 14 apilot12
 ('0000C0573C470968', true,  true,  false, true)   -- Пост 15 apilot13
ON CONFLICT (eui) DO UPDATE SET soil = EXCLUDED.soil, leaf = EXCLUDED.leaf,
  meteo = EXCLUDED.meteo, fake_link = EXCLUDED.fake_link;
-- fake_link = «модем молчит, связь и данные рисуем» (у кадровых — реальные связь и данные)

-- ── 2) чистка лишнего от прогона v1: МС3 почва/лист, МС2 лист.
-- Каналы НЕ удаляем (FK на привязки): отвязываем + unassigned — в UI они не видны.
UPDATE bindings SET valid_to = now()
WHERE valid_to IS NULL AND channel_id IN (
  SELECT c.id FROM channels c
  WHERE (c.dev_eui = '000090573C470968' AND c.param_code IN (3, 4, 8))
     OR (c.dev_eui = '0000BC573C470968' AND c.param_code = 8));
UPDATE channels c SET status = 'unassigned'
WHERE (c.dev_eui = '000090573C470968' AND c.param_code IN (3, 4, 8))
   OR (c.dev_eui = '0000BC573C470968' AND c.param_code = 8);
DELETE FROM tag_values WHERE tag_id IN (
  SELECT t.id FROM tags t JOIN channels c ON c.id = t.channel_id
  WHERE (c.dev_eui = '000090573C470968' AND c.param_code IN (3, 4, 8))
     OR (c.dev_eui = '0000BC573C470968' AND c.param_code = 8));
DELETE FROM virtual_map
WHERE dst_tag LIKE '000090573C470968/3/%' OR dst_tag LIKE '000090573C470968/4/%'
   OR dst_tag LIKE '000090573C470968/8/%' OR dst_tag LIKE '0000BC573C470968/8/%';

-- ── 3) переименование существующих постов (plot_name НЕ трогаем — по нему modem_sync
--       узнаёт пост; имена обезличены для заказчика)
UPDATE posts SET name = 'Метеостанция 1' WHERE id = 4;
UPDATE posts SET name = 'Метеостанция 2' WHERE id = 5;
UPDATE posts SET name = 'Метеостанция 3' WHERE id = 6;
UPDATE posts SET name = 'Пост 4'  WHERE id = 8;
UPDATE posts SET name = 'Пост 5'  WHERE id = 9;
UPDATE posts SET name = 'Пост 6'  WHERE id = 12;
UPDATE posts SET name = 'Пост 7'  WHERE id = 10;
UPDATE posts SET name = 'Пост 8'  WHERE id = 13;
UPDATE posts SET name = 'Пост 9'  WHERE id = 11;

-- ── 4) недостающие посты
INSERT INTO posts(object_id, name, plot_name)
SELECT 1, n.name, m.dev_name
FROM (VALUES
  ('Пост 10', '000094B9AC470968'), ('Пост 11', '0000D4573C470968'),
  ('Пост 12', '00008CB9AC470968'), ('Пост 13', '0000A8573C470968'),
  ('Пост 14', '0000B8573C470968'), ('Пост 15', '0000C0573C470968')
) n(name, eui)
JOIN modems m ON m.dev_eui = n.eui
WHERE NOT EXISTS (SELECT 1 FROM posts q WHERE q.plot_name = m.dev_name);

-- ── 5) недостающие каналы (почва/лист — шаблон apilot6; метео — шаблон МС1 БЕЗ осадков (9);
-- 17 (t листа) не создаём)
INSERT INTO channels(dev_eui, param_code, level_cm, sensor_no, status)
SELECT v.eui, c.param_code, c.level_cm, c.sensor_no, 'unassigned'
FROM virtual_doubles v
JOIN channels c ON c.dev_eui = '0000C4573C470968'
WHERE (c.param_code IN (3, 4) AND v.soil) OR (c.param_code = 8 AND v.leaf)
ON CONFLICT (dev_eui, param_code, level_cm, sensor_no) DO NOTHING;

INSERT INTO channels(dev_eui, param_code, level_cm, sensor_no, status)
SELECT v.eui, c.param_code, c.level_cm, c.sensor_no, 'unassigned'
FROM virtual_doubles v
JOIN channels c ON c.dev_eui = '0000B0573C470968'
WHERE c.param_code IN (1, 2, 7, 10, 11, 16) AND v.meteo
ON CONFLICT (dev_eui, param_code, level_cm, sensor_no) DO NOTHING;

-- ── 6) теги по стандарту ЭТЛ
INSERT INTO tags(id, channel_id, source)
SELECT c.dev_eui || '/' || c.param_code || '/' || c.level_cm || '/' || c.sensor_no, c.id, 'modem'
FROM channels c
JOIN virtual_doubles v ON v.eui = c.dev_eui
WHERE (c.param_code IN (3, 4) AND v.soil)
   OR (c.param_code = 8 AND v.leaf)
   OR (c.param_code IN (1, 2, 7, 10, 11, 16) AND v.meteo)
ON CONFLICT (id) DO NOTHING;

-- ── 7) привязки новых каналов к постам (plot_name = dev_name)
INSERT INTO bindings(channel_id, post_id, display_name, range_min, range_max, created_by)
SELECT c.id, p.id, COALESCE(pd.name, 'Параметр ' || c.param_code), 0, 10000, 'virtual_setup'
FROM channels c
JOIN virtual_doubles v ON v.eui = c.dev_eui
JOIN modems m ON m.dev_eui = c.dev_eui
JOIN posts p ON p.plot_name = m.dev_name
LEFT JOIN param_dict pd ON pd.code = c.param_code
WHERE ((c.param_code IN (3, 4) AND v.soil)
       OR (c.param_code = 8 AND v.leaf)
       OR (c.param_code IN (1, 2, 7, 10, 11, 16) AND v.meteo))
  AND NOT EXISTS (SELECT 1 FROM bindings b WHERE b.channel_id = c.id AND b.valid_to IS NULL);

UPDATE channels c SET status = 'assigned'
WHERE EXISTS (
  SELECT 1 FROM bindings b JOIN virtual_doubles v ON v.eui = (
    SELECT dev_eui FROM channels WHERE id = b.channel_id)
  WHERE b.channel_id = c.id AND b.valid_to IS NULL AND b.created_by = 'virtual_setup'
    AND ((c.param_code IN (3, 4) AND v.soil)
         OR (c.param_code = 8 AND v.leaf)
         OR (c.param_code IN (1, 2, 7, 10, 11, 16) AND v.meteo)));

COMMIT;

-- ── 8) карта «источник → приёмник» (param/level/sensor совпадают; 17 исключён)
CREATE TABLE IF NOT EXISTS virtual_map(
  dst_tag text PRIMARY KEY,
  src_tag text NOT NULL,
  param   int  NOT NULL,
  scale   real NOT NULL);

INSERT INTO virtual_map(dst_tag, src_tag, param, scale)
SELECT dt.id, st.id, dc.param_code,
       CASE dc.param_code WHEN 1 THEN 0.3 WHEN 2 THEN 1.5 WHEN 3 THEN 0.8 WHEN 4 THEN 0.3
                          WHEN 7 THEN 1.5 WHEN 8 THEN 2.0 WHEN 9 THEN 0.05 WHEN 10 THEN 0.06
                          WHEN 11 THEN 6.0 WHEN 16 THEN 9.0 ELSE 0.5 END
FROM (VALUES
  ('0000B0573C470968','0000BC573C470968'),
  ('0000B0573C470968','000090573C470968'),
  ('0000B0573C470968','0000E0573C470968'),
  ('0000B0573C470968','0000D8573C470968'),
  ('0000B0573C470968','0000DC573C470968'),
  ('0000B0573C470968','0000F8B9AC470968'),
  ('0000B0573C470968','000094B9AC470968'),
  ('0000B0573C470968','0000D4573C470968'),
  ('0000B0573C470968','00008CB9AC470968'),
  ('0000B0573C470968','0000A8573C470968'),
  ('0000B0573C470968','0000B8573C470968'),
  ('0000B0573C470968','0000C0573C470968'),
  ('0000C4573C470968','0000BC573C470968'),
  ('0000C4573C470968','0000E0573C470968'),
  ('0000C4573C470968','0000D8573C470968'),
  ('0000C4573C470968','0000DC573C470968'),
  ('0000C4573C470968','0000F8B9AC470968'),
  ('0000C4573C470968','000094B9AC470968'),
  ('0000C4573C470968','0000D4573C470968'),
  ('0000C4573C470968','00008CB9AC470968'),
  ('0000C4573C470968','0000A8573C470968'),
  ('0000C4573C470968','0000B8573C470968'),
  ('0000C4573C470968','0000C0573C470968')
) p(src_eui, dst_eui)
JOIN channels sc ON sc.dev_eui = p.src_eui
JOIN channels dc ON dc.dev_eui = p.dst_eui
                AND dc.param_code = sc.param_code
                AND dc.level_cm = sc.level_cm
                AND dc.sensor_no = sc.sensor_no
JOIN tags st ON st.channel_id = sc.id
JOIN tags dt ON dt.channel_id = dc.id
WHERE sc.param_code <> 17
  -- осадки (9) НЕ клонируются: «сейчас у нас нет осадков, число выдумывать не надо» (08.12)
  AND sc.param_code NOT IN (9, 17)
  -- только привязанные каналы-приёмники (отвязанные «лишние» не кормим).
  -- 08.12 вечер: авто-отключение при свежих реальных данных УБРАНО (владелец:
  -- «закрепить без автоматического переключения, отмашка по каждому посту»)
  AND EXISTS (SELECT 1 FROM bindings b WHERE b.channel_id = dc.id AND b.valid_to IS NULL)
ON CONFLICT (dst_tag) DO UPDATE SET src_tag = EXCLUDED.src_tag, scale = EXCLUDED.scale;

-- убрать виртуальные осадки/листовую t из истории (если клонировались ранними версиями)
DELETE FROM tag_values WHERE origin = 'virtual'
  AND split_part(tag_id, '/', 2) IN ('9', '17');

-- ── 8b) состав почвенно-листовых постов (Пост 4–15) = лист + земляной зонд, БЕЗ воздуха
-- (08.12 вечер, владелец: «температура воздуха только на метеостанциях»).
-- ОТВЯЗКИ недостаточно: modem_sync каждые 5 мин перевязывает все каналы модема. Поэтому
-- воздух-каналы (param 1/2) почвенных двойников УДАЛЯЕМ (теги+значения+каналы+пары map);
-- история остаётся в measurements — при появлении air-датчика ЭТЛ пересоздаст каналы.
-- МС2 (BC57) и МС3 (90573) — метеостанции, их воздух НЕ трогаем.
DELETE FROM tag_values
WHERE origin = 'virtual'
  AND split_part(tag_id, '/', 2) IN ('1', '2')
  AND split_part(tag_id, '/', 1) IN (
    SELECT eui FROM virtual_doubles
    WHERE eui NOT IN ('0000BC573C470968', '000090573C470968'));
DELETE FROM tag_values
WHERE split_part(tag_id, '/', 2) IN ('1', '2')
  AND split_part(tag_id, '/', 1) IN (
    SELECT eui FROM virtual_doubles
    WHERE eui NOT IN ('0000BC573C470968', '000090573C470968'));
DELETE FROM bindings
WHERE channel_id IN (
  SELECT id FROM channels
  WHERE param_code IN (1, 2)
    AND dev_eui IN (SELECT eui FROM virtual_doubles
                    WHERE eui NOT IN ('0000BC573C470968', '000090573C470968')));
DELETE FROM tags
WHERE channel_id IN (
  SELECT id FROM channels
  WHERE param_code IN (1, 2)
    AND dev_eui IN (SELECT eui FROM virtual_doubles
                    WHERE eui NOT IN ('0000BC573C470968', '000090573C470968')));
DELETE FROM channels
WHERE param_code IN (1, 2)
  AND dev_eui IN (SELECT eui FROM virtual_doubles
                  WHERE eui NOT IN ('0000BC573C470968', '000090573C470968'));
DELETE FROM virtual_map
WHERE split_part(dst_tag, '/', 2) IN ('1', '2')
  AND split_part(dst_tag, '/', 1) IN (
    SELECT eui FROM virtual_doubles
    WHERE eui NOT IN ('0000BC573C470968', '000090573C470968'));

-- ── 9) бэкфилл истории 48 ч (графики; точки по времени источника)
INSERT INTO tag_values(tag_id, ts_measured, ts_received, value, quality, origin)
SELECT m.dst_tag, s.ts_measured, s.ts_measured,
       CASE WHEN m.param IN (2, 3, 8) THEN GREATEST(0, LEAST(100, x.val))
            WHEN m.param IN (9, 10, 11) THEN GREATEST(0, x.val)
            ELSE x.val END,
       'good', 'virtual'
FROM virtual_map m
JOIN tag_values s ON s.tag_id = m.src_tag AND s.ts_measured > now() - interval '48 hours'
CROSS JOIN LATERAL (SELECT ROUND((s.value + (hashtext(m.dst_tag) % 9 - 4) * m.scale
                                 + (random() * 2 - 1) * m.scale)::numeric, 1) AS val) x
ON CONFLICT (tag_id, ts_measured) DO NOTHING;

-- ── 10) кормушка (крон каждые 5 мин из sync_etl.sh ПОСЛЕ etl_ingest)
CREATE OR REPLACE FUNCTION virtual_feed() RETURNS integer LANGUAGE plpgsql AS $fn$
DECLARE n int := 0;
BEGIN
  INSERT INTO tag_values(tag_id, ts_measured, ts_received, value, quality, origin)
  -- таймштамп наследуется от ИСТОЧНИКА: «переработка» реального значения, время реальное;
  -- источник замолчал → двойник молчит и стареет вместе с ним (08.12 вечер, владелец)
  SELECT m.dst_tag, s.ts_measured, s.ts_measured,
         CASE WHEN m.param IN (2, 3, 8) THEN GREATEST(0, LEAST(100, x.val))
              WHEN m.param IN (9, 10, 11) THEN GREATEST(0, x.val)
              ELSE x.val END,
         'good', 'virtual'
  FROM virtual_map m
  JOIN LATERAL (SELECT v.value, v.ts_measured FROM tag_values v WHERE v.tag_id = m.src_tag
                ORDER BY v.ts_measured DESC LIMIT 1) s ON true
  CROSS JOIN LATERAL (SELECT ROUND((s.value + (hashtext(m.dst_tag) % 9 - 4) * m.scale
                                   + (random() * 2 - 1) * m.scale)::numeric, 1) AS val) x
  WHERE s.value IS NOT NULL AND s.ts_measured IS NOT NULL
  ON CONFLICT (tag_id, ts_measured) DO NOTHING;
  GET DIAGNOSTICS n = ROW_COUNT;

  -- «последняя связь» двойника = время его последней виртуальной точки (стареет с источником)
  UPDATE modems m SET last_seen = (SELECT max(v.ts_measured) FROM tag_values v
                                   JOIN virtual_map vm ON vm.dst_tag = v.tag_id
                                   WHERE v.origin = 'virtual'
                                     AND split_part(vm.dst_tag, '/', 1) = m.dev_eui),
         link_status = 'online',
         bat_mv = 3760 + (abs(hashtext(m.dev_eui)) % 200) + (EXTRACT(EPOCH FROM now())::bigint / 3600) % 9 - 4,
         margin_db = 3.5 + (abs(hashtext(m.dev_eui)) % 50) / 10.0,
         receptions = ('{"bs1": {"snr": ' || ROUND((3.5 + (abs(hashtext(m.dev_eui)) % 50) / 10.0)::numeric, 1) ||
                       ', "rssi": ' || (-84 - abs(hashtext(m.dev_eui)) % 18) || '}}')::jsonb,
         uplink_interval_s = COALESCE(m.uplink_interval_s, 900)
  WHERE m.dev_eui IN (SELECT eui FROM virtual_doubles WHERE fake_link)
    AND EXISTS (SELECT 1 FROM tag_values v JOIN virtual_map vm ON vm.dst_tag = v.tag_id
                WHERE v.origin = 'virtual' AND split_part(vm.dst_tag, '/', 1) = m.dev_eui);
  RETURN n;
END; $fn$;

SELECT 'virtual_map pairs:' AS info, count(*) FROM virtual_map
UNION ALL
SELECT 'virtual rows:', count(*) FROM tag_values WHERE origin = 'virtual'
UNION ALL
SELECT 'posts:', count(*) FROM posts;
