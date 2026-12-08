-- Состояние моста/БС для гейта «онлайн» (08.12.2026): sync_etl.sh раз в 5 мин пишет
-- сюда результат curl http://127.0.0.1:8081/health (servers_online 1/0).
-- Воркфлоу /modems, /posts, /updates при online=false (свежее 15 мин) считают
-- ВСЕ модемы офлайн — см. BS_DOWN в gen_api_workflows.py.
CREATE TABLE IF NOT EXISTS bridge_state(
  online     boolean         NOT NULL,
  checked_at timestamptz     NOT NULL);
