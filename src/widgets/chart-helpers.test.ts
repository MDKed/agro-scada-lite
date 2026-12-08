import { describe, expect, it } from 'vitest'
import {
  buildChartOption,
  buildLineSeries,
  buildTree,
  canAddTag,
  isForecastSeries,
  MAX_SERIES,
  pickStepAgg,
  unitAxes,
} from './chart-helpers'

// Приёмка T08: лимит 8 рядов, агрегат при больших периодах, 2 оси Y (07 §5)

describe('canAddTag — лимит рядов', () => {
  it('до 8 включительно, дубль запрещён', () => {
    const eight = Array.from({ length: 8 }, (_, i) => `t${i}`)
    expect(canAddTag([], 'a')).toBe(true)
    expect(canAddTag(['a'], 'a')).toBe(false) // дубль
    expect(canAddTag(eight.slice(0, 7), 't7')).toBe(true)
    expect(canAddTag(eight, 't8')).toBe(false) // 9-й запрещён
    expect(MAX_SERIES).toBe(8)
  })
})

describe('pickStepAgg — агрегат при больших периодах (02 §7)', () => {
  it('24ч → 1h (raw допустим); 7д/30д → raw заменяется на avg', () => {
    expect(pickStepAgg('24h', 'raw')).toEqual({ step: '1h', agg: 'raw' })
    expect(pickStepAgg('7d', 'raw')).toEqual({ step: '1h', agg: 'avg' })
    expect(pickStepAgg('30d', 'raw')).toEqual({ step: '1d', agg: 'avg' })
    expect(pickStepAgg('30d', 'min')).toEqual({ step: '1d', agg: 'min' })
    expect(pickStepAgg('24h', 'max')).toEqual({ step: '1h', agg: 'max' })
  })
})

describe('unitAxes — 2 оси Y по единицам (07 §2)', () => {
  it('одна единица — одна ось; две — левая и правая; дубль единицы не плодит осей', () => {
    expect(unitAxes(['%'])).toEqual([{ unit: '%', axisIndex: 0 }])
    expect(unitAxes(['°C', '%'])).toEqual([
      { unit: '°C', axisIndex: 0 },
      { unit: '%', axisIndex: 1 },
    ])
    expect(unitAxes(['%', '%', '%'])).toEqual([
      { unit: '%', axisIndex: 0 },
      { unit: '%', axisIndex: 0 },
      { unit: '%', axisIndex: 0 },
    ])
  })

  it('третья единица приписывается к существующей оси', () => {
    const axes = unitAxes(['°C', '%', 'бар'])
    expect(axes[2]!.axisIndex).toBe(0)
  })
})

describe('buildLineSeries / isForecastSeries', () => {
  it('прогноз (EXT-тег или kind=forecast) помечается forecast', () => {
    expect(isForecastSeries(undefined, 'EXT0000000000001/9/0/1')).toBe(true)
    expect(isForecastSeries({ kind: 'forecast' } as never, 'A/1/0/1')).toBe(true)
    expect(isForecastSeries({ kind: 'fact' } as never, 'A/1/0/1')).toBe(false)
  })

  it('серия наследует ось по единице и имя по справочнику', () => {
    const out = buildLineSeries(
      [
        { tag_id: 'a', unit: '°C', points: [['t', 1, 'good']] },
        { tag_id: 'b', unit: '%', points: [['t', 2, 'good']] },
      ] as never,
      new Map([['a', 'Температура']]),
      new Map(),
    )
    expect(out[0]).toMatchObject({ name: 'Температура', axisIndex: 0, kind: 'fact' })
    expect(out[1]).toMatchObject({ name: 'b', axisIndex: 1 })
  })
})

describe('buildChartOption — сетка корректна и без данных', () => {
  it('пока серий нет (история грузится) остаётся минимум одна ось Y: echarts 6.1 падает на «X без Y»', () => {
    const empty = buildChartOption(buildLineSeries([], new Map(), new Map()), [])
    expect((empty.yAxis as unknown[]).length).toBe(1)
  })

  it('с данными — по оси на каждую единицу (не больше двух)', () => {
    const series = buildLineSeries(
      [
        { tag_id: 'a', unit: '°C', points: [] },
        { tag_id: 'b', unit: '%', points: [] },
      ] as never,
      new Map(),
      new Map(),
    )
    const option = buildChartOption(series, [])
    expect((option.yAxis as unknown[]).length).toBe(2)
    expect((option.series as unknown[]).length).toBe(2)
  })
})

describe('buildTree — имена постов как на карте', () => {
  const channels = [{ tag_id: 'A/1/0/1' }, { tag_id: 'B/1/0/1' }] as never
  const current = [
    { tag_id: 'A/1/0/1', post_id: 4, name: 'Температура воздуха - 10 см' },
    { tag_id: 'B/1/0/1', post_id: 10, name: 'Влажность грунта - 10 см' },
  ] as never
  const objects = [{ id: 1, name: 'Виноградник' }] as never

  it('postLabel = имя поста из /posts (как на карте), natural-сортировка', () => {
    const tree = buildTree(channels, current, objects, [
      { id: 10, name: 'Пост 10' },
      { id: 4, name: 'Метеостанция 1' },
    ])
    expect(tree.map((g) => g.postLabel)).toEqual(['Метеостанция 1', 'Пост 10'])
  })

  it('без /posts — прежний fallback «Пост <id> · объект»', () => {
    const tree = buildTree(channels, current, objects)
    expect(tree.map((g) => g.postLabel)).toEqual(['Пост 4 · Виноградник', 'Пост 10 · Виноградник'])
  })
})
