import { describe, expect, it } from 'vitest'
import type { components } from '@/api/types.gen'
import {
  devEuiOfTag,
  drawingBounds,
  isPlaced,
  modemsOfPost,
  offlineTileUrl,
  postPoint,
  ringCentroid,
  roundLatLng,
  splitPlaced,
  valuesOfPost,
  zoneStyle,
} from './map-helpers'

type PostT = components['schemas']['Post']
type TagValueT = components['schemas']['TagValue']

function post(over: Partial<PostT>): PostT {
  return {
    id: 1,
    object_id: 1,
    name: 'Пост 1',
    plot_name: 'Участок А',
    lat: 44.53,
    lon: 33.7,
    scene_x: null,
    scene_y: null,
    worst_status: 'ok',
    ...over,
  } as PostT
}

function tv(postId: number | null, tagId: string): TagValueT {
  return {
    tag_id: tagId,
    post_id: postId,
    name: 'x',
    unit: '',
    value: 1,
    ts_measured: null,
    ts_received: '',
  } as TagValueT
}

describe('drawingBounds — рамка чертежа как в офлайн-редакторе', () => {
  it('симметрична относительно центра и растёт с масштабом', () => {
    const d = {
      img: 'map/drawing.png',
      sizePx: [1000, 2000] as [number, number],
      descr: 'тест',
      centerLat: 44.5,
      centerLon: 33.6,
      mPerPx: 0.5,
    }
    const b = drawingBounds(d)
    expect(b[0][0]).toBeLessThan(44.5)
    expect(b[1][0]).toBeGreaterThan(44.5)
    // высота 2000 px × 0.5 м = 1000 м → ±500 м по широте
    expect((b[1][0] - b[0][0]) * 111320).toBeCloseTo(1000, 0)
    // ширина 1000 px × 0.5 м = 500 м → ±250 м по долготе (с cos(широты))
    expect((b[1][1] - b[0][1]) * 111320 * Math.cos((44.5 * Math.PI) / 180)).toBeCloseTo(500, 0)
    expect(drawingBounds({ ...d, mPerPx: 1 })[1][0]).toBeGreaterThan(b[1][0])
  })
})

describe('размещение постов', () => {
  it('isPlaced/postPoint: только конечные lat и lon', () => {
    expect(isPlaced(post({}))).toBe(true)
    expect(isPlaced(post({ lat: null }))).toBe(false)
    expect(isPlaced(post({ lon: undefined }))).toBe(false)
    expect(postPoint(post({ lat: 44.1234564, lon: 33.1 }))).toEqual([44.1234564, 33.1])
    expect(postPoint(post({ lat: null, lon: 33.1 }))).toBeNull()
  })

  it('splitPlaced делит на размещённых и неразмещённых, сохраняя порядок', () => {
    const { placed, unplaced } = splitPlaced([
      post({ id: 1 }),
      post({ id: 2, lat: null, lon: null }),
      post({ id: 3 }),
    ])
    expect(placed.map((p) => p.id)).toEqual([1, 3])
    expect(unplaced.map((p) => p.id)).toEqual([2])
  })

  it('roundLatLng — 6 знаков', () => {
    expect(roundLatLng(44.53438971234)).toBe(44.53439)
    expect(roundLatLng(33.62515937)).toBe(33.625159)
  })
})

describe('связи пост ↔ модемы по тегам', () => {
  it('devEuiOfTag берёт первую часть tag_id', () => {
    expect(devEuiOfTag('0000B0573C470968/3/-10/1')).toBe('0000B0573C470968')
    expect(devEuiOfTag(undefined)).toBeNull()
    expect(devEuiOfTag('')).toBeNull()
  })

  it('valuesOfPost / modemsOfPost — по post_id из /tags/current', () => {
    const current = [
      tv(5, 'EUI-A/1/0/1'),
      tv(5, 'EUI-A/2/0/1'),
      tv(5, 'EUI-B/3/-10/2'),
      tv(4, 'EUI-C/1/0/1'),
    ]
    expect(valuesOfPost(5, current)).toHaveLength(3)
    expect(valuesOfPost(4, current)[0]?.tag_id).toBe('EUI-C/1/0/1')
    expect(modemsOfPost(5, current)).toEqual(['EUI-A', 'EUI-B'])
    expect(modemsOfPost(99, current)).toEqual([])
  })
})

describe('слои подложки', () => {
  it('zoneStyle — виноградник / пашня / ликвидированные', () => {
    expect(zoneStyle('vine').fillColor).toBe('#57a05c')
    expect(zoneStyle('plow').color).toBe('#8d8d8d')
    expect(zoneStyle('liq')).toMatchObject({ color: '#c62828', dashArray: '5 4' })
    expect(zoneStyle(undefined).color).toBe('#2e7d32')
  })

  it('ringCentroid — среднее точек контура (замыкающая точка включена дважды — как в редакторе без последней)', () => {
    const c = ringCentroid([
      [33.0, 44.0],
      [33.2, 44.0],
      [33.2, 44.2],
      [33.0, 44.2],
    ])
    expect(c[0]).toBeCloseTo(44.1)
    expect(c[1]).toBeCloseTo(33.1)
    expect(ringCentroid([])).toEqual([0, 0])
  })

  it('offlineTileUrl — base приложения + tiles/<source>/z/x/y.jpg', () => {
    expect(offlineTileUrl('/dash/')).toBe('/dash/tiles/esri/{z}/{x}/{y}.jpg')
    expect(offlineTileUrl('/dash/', 'osm')).toBe('/dash/tiles/osm/{z}/{x}/{y}.jpg')
  })
})
