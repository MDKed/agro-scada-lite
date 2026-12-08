/*
 * Чистые хелперы функциональной карты (вкладка «Карта» страницы объекта) — покрыты
 * юнит-тестами. Слои подложки (зоны посадок, чертежи полива и их калибровка) взяты из
 * офлайн-редактора полива «Золотая Балка»: public/map/* собирает tools/map_assets.py.
 * Посты и их значения — из БД дашборда (GET /posts, /tags/current), позиция поста
 * сохраняется через PUT /posts/{id} (lat/lon, WGS84).
 */

import type { components } from '@/api/types.gen'

type PostT = components['schemas']['Post']
type TagValueT = components['schemas']['TagValue']

export type WorstStatus = NonNullable<PostT['worst_status']>

export const STATUS_COLOR: Record<WorstStatus, string> = {
  ok: '#3E9A4A',
  warn: '#7A6000',
  alarm: '#C62828',
  offline: '#9A948A',
}

export const STATUS_LABEL: Record<WorstStatus, string> = {
  ok: 'в норме',
  warn: 'внимание',
  alarm: 'тревога',
  offline: 'нет связи',
}

/** Калибровка чертежа (public/map/drawings.json, формат DRAWINGS офлайн-редактора):
 *  центр в WGS84, масштаб м/пиксель, поворот листа. */
export interface DrawingCalib {
  img: string
  sizePx: [number, number]
  descr: string
  centerLat: number
  centerLon: number
  mPerPx: number
  rotCss?: number
}

/** Рамка чертежа в WGS84 — та же формула, что drawingBounds() офлайн-редактора */
export function drawingBounds(d: DrawingCalib): [[number, number], [number, number]] {
  const wM = d.sizePx[0] * d.mPerPx
  const hM = d.sizePx[1] * d.mPerPx
  const dLat = hM / 2 / 111320
  const dLon = wM / 2 / (Math.cos((d.centerLat * Math.PI) / 180) * 111320)
  return [
    [d.centerLat - dLat, d.centerLon - dLon],
    [d.centerLat + dLat, d.centerLon + dLon],
  ]
}

/** Пост размещён на карте, когда у него есть конечные lat и lon */
export function isPlaced(p: PostT): boolean {
  return p.lat != null && p.lon != null && Number.isFinite(p.lat) && Number.isFinite(p.lon)
}

export function postPoint(p: PostT): [number, number] | null {
  return isPlaced(p) ? [p.lat as number, p.lon as number] : null
}

export function splitPlaced(posts: PostT[]): { placed: PostT[]; unplaced: PostT[] } {
  const placed: PostT[] = []
  const unplaced: PostT[] = []
  for (const p of posts) (isPlaced(p) ? placed : unplaced).push(p)
  return { placed, unplaced }
}

/** Служебные каналы, не показываемые в UI (08.12, решение владельца): температура листа (17,
 *  в полях нули — версия датчика без t) и температура от чипа BMP280 («воздух», sensor 7).
 *  Осадки (9) показываются — значения реальные из дождевика (08.12 вечер: скрытие откат). */
export function isServiceTag(tagId: string | undefined | null): boolean {
  const seg = (tagId ?? '').split('/')
  if (seg[1] === '17') return true
  return seg[1] === '1' && seg[3] === '7'
}

/** Текущие значения поста: /tags/current отдаёт post_id по активной привязке */
export function valuesOfPost(postId: number, current: TagValueT[]): TagValueT[] {
  return current.filter((v) => v.post_id === postId && !isServiceTag(v.tag_id))
}

/** tag_id = '<dev_eui>/<param>/<level>/<sensor>' → модемы, чьи каналы привязаны к посту */
export function devEuiOfTag(tagId: string | undefined): string | null {
  const eui = tagId?.split('/')[0]
  return eui ? eui : null
}

export function modemsOfPost(postId: number, current: TagValueT[]): string[] {
  const set = new Set<string>()
  for (const v of valuesOfPost(postId, current)) {
    const eui = devEuiOfTag(v.tag_id)
    if (eui) set.add(eui)
  }
  return [...set]
}

/** Вид по умолчанию — как в офлайн-редакторе (охват Золотой Балки) */
export const DEFAULT_VIEW: { center: [number, number]; zoom: number } = {
  center: [44.528, 33.61],
  zoom: 13,
}

/** Цвет зоны посадок — как zoneStyle() офлайн-редактора (vine / plow / liq) */
export function zoneStyle(cat?: string): { color: string; fillColor: string; dashArray?: string } {
  if (cat === 'liq') return { color: '#c62828', fillColor: '#b0b0b0', dashArray: '5 4' }
  if (cat === 'plow') return { color: '#8d8d8d', fillColor: '#b0b0b0' }
  return { color: '#2e7d32', fillColor: '#57a05c' }
}

/** Центроид внешнего контура (для подписи кода зоны) — как centroid() редактора */
export function ringCentroid(ring: number[][]): [number, number] {
  let x = 0
  let y = 0
  let n = 0
  for (const pt of ring) {
    const lon = pt[0]
    const lat = pt[1]
    if (lon == null || lat == null) continue
    x += lon
    y += lat
    n += 1
  }
  if (n === 0) return [0, 0]
  return [y / n, x / n]
}

/** Тайл офлайн-кэша: base приложения (/dash/) + tiles/<source>/z/x/y.jpg */
export function offlineTileUrl(base: string, source = 'esri'): string {
  return `${base}tiles/${source}/{z}/{x}/{y}.jpg`
}

/** Координаты округляем до 6 знаков (~0.1 м) — как делает редактор (7 знаков там избыточны) */
export function roundLatLng(v: number): number {
  return Number(v.toFixed(6))
}
