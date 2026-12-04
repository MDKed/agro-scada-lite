/*
 * Чистые хелперы окна «Настройки → Оборудование» (модемы / каналы / посты) — покрыты тестами.
 * Данные: GET /modems (связь, батарея, последний приём), /channels, /posts, /tags/current
 * (post_id тега приходит от активной привязки — так канал связывается с постом).
 */

import type { components } from '@/api/types.gen'

type ModemT = components['schemas']['Modem']
type TagValueT = components['schemas']['TagValue']

export type LinkStatus = NonNullable<ModemT['link_status']>

export const LINK_LABEL: Record<LinkStatus, string> = {
  online: 'онлайн',
  stale: 'давно в эфире',
  offline: 'офлайн',
}

/** «только что» / «5 мин назад» / «2 ч назад» / «3 дн назад»; now — явно, для тестов */
export function agoLabel(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return '—'
  const t = new Date(iso).getTime()
  if (!Number.isFinite(t)) return iso
  const s = Math.max(0, Math.round((now - t) / 1000))
  if (s < 60) return 'только что'
  const m = Math.round(s / 60)
  if (m < 60) return `${m} мин назад`
  const h = Math.round(m / 60)
  if (h < 24) return `${h} ч назад`
  return `${Math.round(h / 24)} дн назад`
}

/** Последний приём по базовым станциям: «БС-1: −89 дБм / 6 дБ» */
export function signalText(receptions: ModemT['receptions']): string {
  if (!receptions) return '—'
  const parts: string[] = []
  for (const [bs, r] of Object.entries(receptions)) {
    const q = r as { rssi?: number | null; snr?: number | null } | null | undefined
    if (!q || (q.rssi == null && q.snr == null)) continue
    const rss = q.rssi != null ? `${q.rssi} дБм` : ''
    const snr = q.snr != null ? `${String(q.snr).replace('.', ',')} дБ` : ''
    parts.push(`${bs.replace(/^bs/i, 'БС-')}: ${[rss, snr].filter(Boolean).join(' / ')}`)
  }
  return parts.length > 0 ? parts.join('; ') : '—'
}

/** Глубина канала: «−10 см»; для 0/undefined — пусто */
export function levelLabel(levelCm: number | null | undefined): string {
  if (levelCm == null || levelCm === 0) return ''
  return `${levelCm < 0 ? '−' : '+'}${Math.abs(levelCm)} см`
}

/** Посты, к которым привязаны каналы модема (tag_id начинается с dev_eui) */
export function postIdsOfModem(devEui: string | null | undefined, current: TagValueT[]): number[] {
  const ids = new Set<number>()
  if (!devEui) return []
  for (const v of current) {
    if (v.post_id != null && v.tag_id?.startsWith(`${devEui}/`)) ids.add(v.post_id)
  }
  return [...ids].sort((a, b) => a - b)
}

const LINK_ORDER: Record<LinkStatus, number> = { online: 0, stale: 1, offline: 2 }

/** Инвентарь: сначала живые (онлайн → давно → офлайн), внутри группы — по имени */
export function sortModems(modems: ModemT[]): ModemT[] {
  return [...modems].sort(
    (a, b) =>
      LINK_ORDER[a.link_status ?? 'offline'] - LINK_ORDER[b.link_status ?? 'offline'] ||
      (a.dev_name ?? a.dev_eui ?? '').localeCompare(b.dev_name ?? b.dev_eui ?? ''),
  )
}
