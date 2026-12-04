import { describe, expect, it } from 'vitest'
import type { components } from '@/api/types.gen'
import { agoLabel, levelLabel, postIdsOfModem, signalText, sortModems } from './equipment-helpers'

type ModemT = components['schemas']['Modem']
type TagValueT = components['schemas']['TagValue']

function modem(over: Partial<ModemT>): ModemT {
  return {
    dev_eui: 'EUI',
    dev_name: 'модем',
    object_id: 1,
    link_status: 'online',
    ...over,
  } as ModemT
}

describe('agoLabel — давность последнего кадра', () => {
  const now = new Date('2026-12-04T15:00:00+03:00').getTime()
  const at = (minAgo: number) => new Date(now - minAgo * 60_000).toISOString()

  it('минуты / часы / дни', () => {
    expect(agoLabel(at(0.2), now)).toBe('только что')
    expect(agoLabel(at(5), now)).toBe('5 мин назад')
    expect(agoLabel(at(120), now)).toBe('2 ч назад')
    expect(agoLabel(at(60 * 24 * 3), now)).toBe('3 дн назад')
  })

  it('без даты — тире; будущее не даёт отрицательных значений', () => {
    expect(agoLabel(null, now)).toBe('—')
    expect(agoLabel(undefined, now)).toBe('—')
    expect(agoLabel(new Date(now + 60_000).toISOString(), now)).toBe('только что')
  })
})

describe('signalText — последний приём по БС', () => {
  it('RSSI/SNR по каждой станции', () => {
    expect(signalText({ bs1: { rssi: -89, snr: 6.5 } })).toBe('БС-1: -89 дБм / 6,5 дБ')
    expect(signalText({ bs1: { rssi: -105 } })).toBe('БС-1: -105 дБм')
    expect(signalText({})).toBe('—')
    expect(signalText(undefined)).toBe('—')
  })
})

describe('levelLabel — глубина канала', () => {
  it('отрицательная глубина — знак минус, ноль/нет — пусто', () => {
    expect(levelLabel(-10)).toBe('−10 см')
    expect(levelLabel(15)).toBe('+15 см')
    expect(levelLabel(0)).toBe('')
    expect(levelLabel(undefined)).toBe('')
  })
})

describe('postIdsOfModem — посты через активные привязки тегов', () => {
  const current = [
    { tag_id: 'EUI-A/3/-10/1', post_id: 5 },
    { tag_id: 'EUI-A/2/0/1', post_id: 5 },
    { tag_id: 'EUI-A/1/0/1', post_id: 4 },
    { tag_id: 'EUI-A/7/0/7', post_id: null },
    { tag_id: 'EUI-B/1/0/1', post_id: 6 },
  ] as TagValueT[]

  it('уникальные post_id только своего модема, по возрастанию', () => {
    expect(postIdsOfModem('EUI-A', current)).toEqual([4, 5])
    expect(postIdsOfModem('EUI-B', current)).toEqual([6])
    expect(postIdsOfModem('EUI-C', current)).toEqual([])
    expect(postIdsOfModem(undefined, current)).toEqual([])
  })
})

describe('sortModems — живые сверху', () => {
  it('онлайн → давно → офлайн, внутри группы по имени', () => {
    const sorted = sortModems([
      modem({ dev_name: 'zzz', link_status: 'offline' }),
      modem({ dev_name: 'bbb', link_status: 'online' }),
      modem({ dev_name: 'aaa', link_status: 'offline' }),
      modem({ dev_name: 'ccc', link_status: 'stale' }),
      modem({ dev_name: 'aaa', link_status: 'online' }),
    ])
    expect(sorted.map((m) => `${m.link_status}:${m.dev_name}`)).toEqual([
      'online:aaa',
      'online:bbb',
      'stale:ccc',
      'offline:aaa',
      'offline:zzz',
    ])
  })
})
