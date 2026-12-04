import { useState } from 'react'
import { Link } from 'react-router'
import type { components } from '@/api/types.gen'
import { useModems } from '@/api/endpoints/modems'
import { usePosts } from '@/api/endpoints/objects'
import { useAllChannels } from '@/api/endpoints/settings'
import { useTagValues } from '@/api/endpoints/tags'
import { formatDateTimeRu } from '@/lib/time'
import { batteryPercent, batteryText } from './post-helpers'
import { channelBindingInfo } from './settings-helpers'
import {
  LINK_LABEL,
  agoLabel,
  levelLabel,
  postIdsOfModem,
  signalText,
  sortModems,
  type LinkStatus,
} from './equipment-helpers'
import s from './settings.module.css'

/*
 * «Настройки → Оборудование»: инвентарь всего, что зарегистрировано на сервере.
 * Модемы и их каналы попадают сюда автоматически (реестр Веги → modems синком раз в 5 мин,
 * каналы создаются ЭТЛ из кадров) — новое устройство сразу видно, его каналы можно
 * сразу разнести по постам в «Привязка (onboarding)».
 */

type ModemT = components['schemas']['Modem']
type ChannelT = components['schemas']['Channel']
type PostT = components['schemas']['Post']
type TagValueT = components['schemas']['TagValue']

function LinkBadge({ status }: { status: LinkStatus | undefined }) {
  const cls =
    status === 'online' ? s.statusActive : status === 'stale' ? s.statusDraft : s.statusArchived
  return <span className={cls}>{LINK_LABEL[status ?? 'offline']}</span>
}

/** Общие данные инвентаря: каналы, теги (пост по активной привязке), посты */
function useEquipmentData() {
  const { data: modems } = useModems()
  const { data: channels } = useAllChannels()
  const { data: posts } = usePosts()
  const tagIds = (channels ?? []).map((c) => c.tag_id).filter((t): t is string => Boolean(t))
  const { data: current } = useTagValues(tagIds, 60_000)
  return {
    modems: sortModems((modems ?? []) as ModemT[]),
    channels: (channels ?? []) as ChannelT[],
    posts: (posts ?? []) as PostT[],
    current: (current ?? []) as TagValueT[],
  }
}

function PostLinks({ postIds, posts }: { postIds: number[]; posts: PostT[] }) {
  if (postIds.length === 0) return <span className={s.hint}>—</span>
  return (
    <div className={s.propTags}>
      {postIds.map((pid) => {
        const post = posts.find((p) => p.id === pid)
        return (
          <Link key={pid} className={s.btn} to={`/o/${post?.object_id ?? 1}/p/${pid}`}>
            {post?.name ?? `Пост ${pid}`} →
          </Link>
        )
      })}
    </div>
  )
}

/** Оборудование → Модемы */
export function EquipmentModemsTab() {
  const { modems, channels, posts, current } = useEquipmentData()
  const assignedTotal = channels.filter((c) => c.status === 'assigned').length
  const unassignedTotal = channels.length - assignedTotal
  const online = modems.filter((m) => m.link_status === 'online').length

  return (
    <div className={s.card}>
      <div className={s.toolbar}>
        <div>
          <h2 className={s.stepTitle}>Модемы</h2>
          <p className={s.hint}>
            Все устройства, зарегистрированные на сервере Веги. Список обновляется автоматически
            (реестр → каталог раз в 5 минут); «давно в эфире» — нет кадров больше 3 периодов опроса,
            «офлайн» — больше суток.
          </p>
        </div>
        <div className={s.hint}>
          устройств: {modems.length} · онлайн: {online} · каналов: {channels.length} (
          {unassignedTotal} без привязки)
        </div>
      </div>

      <table className={s.table}>
        <thead>
          <tr>
            <th>Модем</th>
            <th>EUI</th>
            <th>Связь</th>
            <th>Батарея</th>
            <th>Сигнал</th>
            <th>Последний кадр</th>
            <th>Каналы (привязаны / нет)</th>
            <th>Посты</th>
          </tr>
        </thead>
        <tbody>
          {modems.length === 0 && (
            <tr>
              <td colSpan={8} className={s.empty}>
                Модемов нет — реестр сервера пуст.
              </td>
            </tr>
          )}
          {modems.map((m) => {
            const own = channels.filter((c) => c.dev_eui === m.dev_eui)
            const assigned = own.filter((c) => c.status === 'assigned').length
            const unassigned = own.length - assigned
            const pct = batteryPercent(m.bat_mv)
            return (
              <tr key={m.dev_eui} data-testid="equipment-modem">
                <td>
                  <strong>{m.dev_name ?? '—'}</strong>
                  {m.id_dev != null && <div className={s.policyHint}>id в кадре: {m.id_dev}</div>}
                </td>
                <td className={s.hint}>{m.dev_eui}</td>
                <td>
                  <LinkBadge status={m.link_status} />
                </td>
                <td>
                  {batteryText(m.bat_mv)}
                  {pct != null && <div className={s.policyHint}>{pct} %</div>}
                </td>
                <td className={s.hint}>{signalText(m.receptions)}</td>
                <td className={s.hint}>
                  {agoLabel(m.last_seen)}
                  {m.last_seen && (
                    <div className={s.policyHint}>{formatDateTimeRu(m.last_seen)}</div>
                  )}
                </td>
                <td>
                  {own.length === 0 ? (
                    <span className={s.hint}>нет</span>
                  ) : (
                    <>
                      {assigned} / {unassigned}
                      {unassigned > 0 && (
                        <div className={s.propTags}>
                          <Link className={s.btn} to="/settings/binding">
                            привязать →
                          </Link>
                        </div>
                      )}
                    </>
                  )}
                </td>
                <td>
                  <PostLinks postIds={postIdsOfModem(m.dev_eui, current)} posts={posts} />
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}

/** Оборудование → Каналы и датчики */
export function EquipmentChannelsTab() {
  const { modems, channels, posts, current } = useEquipmentData()
  const [query, setQuery] = useState('')
  const postOfTag = new Map<string, number | null | undefined>(
    current.map((v) => [v.tag_id ?? '', v.post_id]),
  )
  const q = query.trim().toLowerCase()
  const matches = (c: ChannelT) =>
    q === '' ||
    (c.param_name ?? '').toLowerCase().includes(q) ||
    (modems.find((m) => m.dev_eui === c.dev_eui)?.dev_name ?? c.dev_eui ?? '')
      .toLowerCase()
      .includes(q)

  const unassigned = channels.filter((c) => c.status === 'unassigned').length

  return (
    <div className={s.card}>
      <div className={s.toolbar}>
        <div>
          <h2 className={s.stepTitle}>Каналы и датчики</h2>
          <p className={s.hint}>
            Каналы появляются автоматически из кадров модемов. Непривязанный канал не показывается
            на постах — назначьте его в «Привязка (onboarding)».
          </p>
        </div>
        <div className={s.fieldRow}>
          <input
            className={s.searchInput}
            placeholder="Поиск: параметр, модем"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Поиск каналов"
          />
          {unassigned > 0 && (
            <Link className={s.btnPrimary} to="/settings/binding">
              Привязать ({unassigned})
            </Link>
          )}
        </div>
      </div>

      <table className={s.table}>
        <thead>
          <tr>
            <th>Канал</th>
            <th>Датчик</th>
            <th>Значение</th>
            <th>Пост</th>
            <th aria-label="Действия" />
          </tr>
        </thead>
        <tbody>
          {channels.length === 0 && (
            <tr>
              <td colSpan={5} className={s.empty}>
                Каналов пока нет — от модемов не пришло ни одной записи датчиков.
              </td>
            </tr>
          )}
          {modems.map((m) => {
            const own = channels.filter((c) => c.dev_eui === m.dev_eui && matches(c))
            if (own.length === 0) return null
            return [
              <tr key={`${m.dev_eui}-head`} className={s.treeRowGroup}>
                <td colSpan={3}>
                  <strong>{m.dev_name ?? m.dev_eui}</strong>
                  <span className={s.policyHint}> · {m.dev_eui}</span>
                </td>
                <td colSpan={2}>
                  <LinkBadge status={m.link_status} />
                </td>
              </tr>,
              ...own.map((c) => {
                const info = channelBindingInfo(c)
                const postId = postOfTag.get(c.tag_id ?? '')
                const post = postId != null ? posts.find((p) => p.id === postId) : undefined
                const bound = c.status === 'assigned' || postId != null
                return (
                  <tr key={c.id} data-testid="equipment-channel">
                    <td>
                      <strong>{c.param_name ?? info.label}</strong>
                      {levelLabel(c.level_cm) && (
                        <span className={s.policyHint}> · {levelLabel(c.level_cm)}</span>
                      )}
                      <div className={s.policyHint}>
                        код {c.param_code}
                        {c.tag_id ? ` · ${c.tag_id}` : ''}
                      </div>
                    </td>
                    <td>{c.sensor_no != null ? `№ ${c.sensor_no}` : '—'}</td>
                    <td className={s.liveValue}>
                      {c.last_value != null ? `${c.last_value} ${c.unit ?? ''}` : '—'}
                      {c.last_ts != null && (
                        <div className={s.policyHint}>{agoLabel(c.last_ts)}</div>
                      )}
                    </td>
                    <td>
                      {bound ? (
                        <Link className={s.btn} to={`/o/${post?.object_id ?? 1}/p/${postId ?? ''}`}>
                          {post?.name ?? `Пост ${postId ?? ''}`} →
                        </Link>
                      ) : (
                        <Link className={s.btnPrimary} to="/settings/binding">
                          привязать
                        </Link>
                      )}
                    </td>
                    <td className={s.actionCell}>
                      <span className={s.policyHint}>
                        {c.status === 'assigned'
                          ? 'привязан'
                          : c.status === 'unknown_code'
                            ? 'нет в справочнике'
                            : 'без привязки'}
                      </span>
                    </td>
                  </tr>
                )
              }),
            ]
          })}
        </tbody>
      </table>
    </div>
  )
}
