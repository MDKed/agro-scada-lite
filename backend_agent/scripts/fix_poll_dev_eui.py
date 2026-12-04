#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Фикс poll-воркфлоу vega_poll_measurements: dev_eui из элемента реестра, а не из кадра /data_dedup.

Причина 'undefined' в measurements: узел «Сборка SQL» читал d.devEui у кадров /data_dedup,
а мост devEui в кадрах не отдаёт (EUI известен только из URL запроса по устройству).
Следствие был каскад костылей: modem_ids, UPDATE 'undefined' → EUI, «близнецы» кадров из-за
перекрытия 60 с (poll вставлял кадр повторно под 'undefined' после разчисления).

Запуск НА СЕРВЕРЕ:  sudo python3 - < fix_poll_dev_eui.py [--dry]
Идемпотентен: если фикс уже стоит — ничего не делает. staticData (водяная отметка) сохраняется.
"""
import json, sys, urllib.request

DRY = "--dry" in sys.argv[1:]
N8N = "http://127.0.0.1:5678/api/v1"
KEY = open("/opt/vega/.secrets/n8n_api_key").read().strip()
WF, NODE = "vega_poll_measurements", "Сборка SQL"

NEW_CODE = r"""// Многострочный INSERT с защитой от дублей на уровне БД (UNIQUE dev_eui+fcnt+port).
// dev_eui берётся из элемента реестра («По устройствам»), на который сделан запрос
// «Истории устройства»: мост отдаёт кадры /data_dedup БЕЗ devEui (поле d.devEui всегда
// пустое — раньше в БД попадал 'undefined'). HTTP-узел отдаёт ровно один элемент на
// устройство в порядке реестра; pairedItem используем, только если он однозначен.
function esc(s) { return String(s).replace(/'/g, "''"); }
const startedAt = $('Водяная отметка').first().json.started_at;
const devs = {};
for (const it of $('Реестр устройств').first().json.devices || []) devs[it.devEui] = it.devName || '';
const reg = $('По устройствам').all();
const items = $input.all();
const rows = [];
let maxTs = 0, noEui = 0, pairMismatch = 0;
const pairOf = (item) => {
  const pi = item && item.pairedItem;
  const c = Array.isArray(pi) ? pi[0] : pi;
  return c && typeof c.item === 'number' ? c.item : -1;
};
const pairIdx = items.map(pairOf);
const pairOk = pairIdx.length > 0
  && pairIdx.every((v) => v >= 0 && v < reg.length)
  && new Set(pairIdx).size === pairIdx.length;
for (let i = 0; i < items.length; i++) {
  const item = items[i];
  const idx = pairOk ? pairIdx[i] : i;
  const devEui = (reg[idx] && reg[idx].json.devEui) || '';
  if (pairOk && pairIdx[i] !== i) pairMismatch++;
  for (const d of item.json.data_list || []) {
    if ((d.direction || 'UPLINK') !== 'UPLINK') continue; // в хранилище только аплинки
    const ts = d.ts;
    if (!ts) continue;
    if (!devEui) { noEui++; continue; } // без EUI строку не пишем — 'undefined' больше не появится
    if (ts > maxTs) maxTs = ts;
    const cycTs = d.decoded && d.decoded.cycle_ts ? d.decoded.cycle_ts : null;
    rows.push(`('${esc(devEui)}', '${esc(devs[devEui] || '')}', ${Number(d.fcnt ?? -1)}, ${Number(d.port ?? 0)}, to_timestamp(${ts}/1000.0), ${cycTs}, '${esc((d.data || '').toLowerCase())}', '${esc(JSON.stringify(d.decoded ?? null))}'::jsonb, '${esc(d.first_bs || '')}', '${esc(JSON.stringify(d.receptions ?? {}))}'::jsonb)`);
  }
}
const info = { started_at: startedAt, eui_source: pairOk ? 'pairedItem' : 'position', pair_mismatch: pairMismatch, rows_without_eui: noEui };
if (rows.length === 0) return [{ json: Object.assign({ query: '', rows: 0, inserted_hint: 'нет новых данных' }, info) }];
const q = 'INSERT INTO measurements (dev_eui, dev_name, fcnt, port, ts_server, ts_device, payload_hex, decoded, first_bs, receptions) VALUES '
  + rows.join(',') + ' ON CONFLICT (dev_eui, fcnt, port) DO NOTHING;';
return [{ json: Object.assign({ query: q, rows: rows.length, max_ts: maxTs }, info) }];"""


def api(method, path, payload=None):
    req = urllib.request.Request(N8N + path, method=method,
        data=json.dumps(payload, ensure_ascii=False).encode() if payload is not None else None,
        headers={"X-N8N-API-KEY": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


wfs = [w for w in api("GET", "/workflows?limit=250")["data"] if w["name"] == WF]
assert len(wfs) == 1, "workflow %s not found" % WF
wf = api("GET", "/workflows/" + wfs[0]["id"])
node = next((n for n in wf["nodes"] if n["name"] == NODE), None)
assert node is not None, "node %s not found" % NODE
old = node["parameters"].get("jsCode", "")
if "devEui из элемента реестра" in old or "eui_source" in old:
    print("already patched, nothing to do")
    sys.exit(0)
assert "d.devEui" in old, "unexpected node code — refusing to patch"
node["parameters"]["jsCode"] = NEW_CODE
print("workflow %s id=%s active=%s staticData=%s" % (WF, wf["id"], wf.get("active"), json.dumps(wf.get("staticData"))[:120]))
if DRY:
    print("DRY: not saving")
    sys.exit(0)
body = {"name": wf["name"], "nodes": wf["nodes"], "connections": wf["connections"],
        "settings": wf.get("settings") or {}, "pinData": wf.get("pinData") or {}}
if wf.get("staticData") is not None:
    body["staticData"] = wf["staticData"]
api("PUT", "/workflows/" + wf["id"], body)
after = api("GET", "/workflows/" + wf["id"])
print("saved. active after PUT:", after.get("active"))
if wf.get("active") and not after.get("active"):
    api("POST", "/workflows/%s/activate" % wf["id"])
    print("re-activated:", api("GET", "/workflows/" + wf["id"]).get("active"))
chk = next(n for n in after["nodes"] if n["name"] == NODE)["parameters"]["jsCode"]
print("verify: eui_source present:", "eui_source" in chk, "| staticData kept:", json.dumps(after.get("staticData"))[:120])
