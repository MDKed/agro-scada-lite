import { afterEach, describe, expect, it, vi } from 'vitest'
import { queryClient } from '@/api/queryClient'
import { clearSession, getSessionToken, setSessionToken } from '@/state/session'
import { useUiStore } from '@/state/ui'
import {
  applyUpdates,
  pickInterval,
  startUpdatesPolling,
  trackCommands,
  UPDATES_INTERVAL_MS,
  FAST_INTERVAL_MS,
} from './updates'

// Приёмка T06: раскладка /updates в кэш и выбор интервала (02 §3)

afterEach(() => {
  queryClient.clear()
  vi.unstubAllGlobals()
  useUiStore.getState().setOfflineSince(null)
  clearSession()
})

describe('поллер: баннер «Нет связи» (09.12, прод)', () => {
  // один опрос с подменённым ответом; возврат — состояние баннера после обработки
  async function firstPoll(answer: () => Promise<Response>): Promise<string | null> {
    setSessionToken('t1')
    vi.stubGlobal('fetch', vi.fn(answer))
    const stop = startUpdatesPolling()
    await new Promise((r) => setTimeout(r, 20))
    stop()
    return useUiStore.getState().offlineSince
  }

  it('401 — сессия истекла, а не «нет связи»: баннер не зажигается', async () => {
    const since = await firstPoll(async () => new Response('{}', { status: 401 }))
    expect(since).toBeNull()
    expect(getSessionToken()).toBeNull()
  })

  it('ошибка сервера и обрыв сети — баннер зажигается', async () => {
    expect(await firstPoll(async () => new Response('{}', { status: 500 }))).not.toBeNull()
    expect(await firstPoll(() => Promise.reject(new TypeError('Failed to fetch')))).not.toBeNull()
  })

  it('успешный опрос гасит баннер', async () => {
    useUiStore.getState().setOfflineSince('2026-12-09T10:41:00.000+03:00')
    await firstPoll(async () => new Response('{"server_ts":"t1"}', { status: 200 }))
    expect(useUiStore.getState().offlineSince).toBeNull()
  })
})

describe('applyUpdates', () => {
  it('раскладывает теги, команды, тревоги, исполнителей и модемы в кэш', () => {
    applyUpdates({
      server_ts: '2026-11-21T12:00:00+03:00',
      tags: [{ tag_id: 'A/1/0/1', value: 5 } as never],
      commands: [{ uuid: 'u1', status: 'queued' } as never],
      alarms: [{ id: 1, state: 'active_unacked' } as never],
      actuators: [{ id: 1, fact_state: 'on' } as never],
      modems: [{ dev_eui: 'M1', link_status: 'online' } as never],
      client_flags: { sim_mode: true },
    })

    expect(queryClient.getQueryData(['tag', 'A/1/0/1'])).toMatchObject({ tag_id: 'A/1/0/1' })
    expect(queryClient.getQueryData(['commands'])).toMatchObject([{ uuid: 'u1' }])
    expect(queryClient.getQueryData(['alarms'])).toMatchObject([{ id: 1 }])
    expect(queryClient.getQueryData(['actuators'])).toMatchObject([{ id: 1 }])
    expect(queryClient.getQueryData(['modems'])).toMatchObject([{ dev_eui: 'M1' }])
  })

  it('повторные ответы сливаются по идентификатору, а не дублируются', () => {
    applyUpdates({ server_ts: 't1', alarms: [{ id: 1, state: 'active_unacked' } as never] })
    applyUpdates({
      server_ts: 't2',
      alarms: [{ id: 1, state: 'active_acked' } as never, { id: 2 } as never],
    })

    const alarms = queryClient.getQueryData<Array<{ id: number; state?: string }>>(['alarms'])!
    expect(alarms).toHaveLength(2)
    expect(alarms.find((a) => a.id === 1)?.state).toBe('active_acked')
  })
})

describe('интервал опроса', () => {
  it('без активных команд — 30 с, с активной — 5 с', () => {
    expect(pickInterval([])).toBe(UPDATES_INTERVAL_MS)
    expect(pickInterval(['completed'])).toBe(UPDATES_INTERVAL_MS)
    expect(pickInterval(['acked', 'queued'])).toBe(FAST_INTERVAL_MS)
  })

  it('trackCommands гасит команду при терминальном статусе', () => {
    const tracked = new Map<string, string>()
    trackCommands(tracked, [{ uuid: 'u1', status: 'queued' } as never])
    expect(tracked.get('u1')).toBe('queued')
    trackCommands(tracked, [{ uuid: 'u1', status: 'acked' } as never])
    expect(tracked.has('u1')).toBe(false)
  })
})
