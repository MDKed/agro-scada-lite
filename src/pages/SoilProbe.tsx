import { useMemo } from 'react'
import probeImg from '@/assets/soil-probe.png'
import { formatNumber } from '@/widgets/quality'
import { ru } from '@/i18n/ru'
import type { SoilDepthTag } from './Soil3D'
import s from './post.module.css'

/*
 * SoilProbe — вид «Текущие значения» поста с грунтовыми каналами:
 * фото зонда в центре, влажность слева, температура справа;
 * каждый показатель стоит на своей зоне измерения (глубина → доля высоты зонда).
 */

export interface ProbeReading {
  tagId: string
  depthCm: number
  unit: string
  value: number | null
}

export interface SoilProbeProps {
  moisture: SoilDepthTag[]
  temperature: SoilDepthTag[]
  /** Текущие значения поста (TagValue[]) — значение берётся по tag_id */
  values: Array<{ tag_id?: string; value?: number | null }>
}

/** Первое и последнее кольцо датчика на фото (доля высоты изображения) */
const RING_TOP = 0.2
const RING_BOTTOM = 0.78

/** Глубина → вертикальная позиция у зонда: глубины датчиков распределяются между кольцами */
export function depthToTopPct(depthCm: number, minDepth: number, maxDepth: number): number {
  if (maxDepth <= minDepth) return ((RING_TOP + RING_BOTTOM) / 2) * 100
  const k = (depthCm - minDepth) / (maxDepth - minDepth)
  return (RING_TOP + k * (RING_BOTTOM - RING_TOP)) * 100
}

export function SoilProbe({ moisture, temperature, values }: SoilProbeProps) {
  const valueByTag = useMemo(() => {
    const map = new Map<string, number | null>()
    for (const v of values) if (v.tag_id) map.set(v.tag_id, v.value ?? null)
    return map
  }, [values])

  const minDepth = Math.min(...[...moisture, ...temperature].map((t) => t.depthCm))
  const maxDepth = Math.max(...[...moisture, ...temperature].map((t) => t.depthCm))

  const toReading = (t: SoilDepthTag): ProbeReading => ({
    tagId: t.tagId,
    depthCm: t.depthCm,
    unit: t.unit,
    value: valueByTag.get(t.tagId) ?? null,
  })

  const moist = [...moisture].sort((a, b) => a.depthCm - b.depthCm).map(toReading)
  const temp = [...temperature].sort((a, b) => a.depthCm - b.depthCm).map(toReading)

  // Уровни измерения (объединение глубин) — линии-разделители по всей ширине вида
  const levels = useMemo(
    () => [...new Set([...moisture, ...temperature].map((t) => t.depthCm))].sort((a, b) => a - b),
    [moisture, temperature],
  )

  return (
    <div className={s.probeWrap} data-testid="soil-probe">
      {levels.map((d) => (
        <div
          key={`line${d}`}
          className={s.probeLevelLine}
          style={{ top: `${depthToTopPct(d, minDepth, maxDepth)}%` }}
        >
          <span className={s.probeLevelLabel}>Уровень {d} см</span>
        </div>
      ))}
      <div className={s.probeCol} aria-label={ru.soil3d.modeMoisture}>
        <span className={s.probeColTitle}>{ru.soil3d.modeMoisture}</span>
        {moist.map((r) => (
          <ProbeChip
            key={r.tagId}
            reading={r}
            minDepth={minDepth}
            maxDepth={maxDepth}
            side="left"
          />
        ))}
        {moist.length === 0 && <span className={s.probeNone}>—</span>}
      </div>

      <img className={s.probeImg} src={probeImg} alt={ru.postPage.probeAlt} loading="lazy" />

      <div className={s.probeCol} aria-label={ru.soil3d.modeTemp}>
        <span className={s.probeColTitle}>{ru.soil3d.modeTemp}</span>
        {temp.map((r) => (
          <ProbeChip
            key={r.tagId}
            reading={r}
            minDepth={minDepth}
            maxDepth={maxDepth}
            side="right"
          />
        ))}
        {temp.length === 0 && <span className={s.probeNone}>—</span>}
      </div>
    </div>
  )
}

function ProbeChip({
  reading,
  minDepth,
  maxDepth,
  side,
}: {
  reading: ProbeReading
  minDepth: number
  maxDepth: number
  side: 'left' | 'right'
}) {
  const top = depthToTopPct(reading.depthCm, minDepth, maxDepth)
  return (
    <div
      className={`${s.probeChip} ${side === 'left' ? s.probeChipLeft : s.probeChipRight}`}
      style={{ top: `${top}%` }}
      data-testid={`probe-chip-${reading.tagId}`}
    >
      <span className={s.probeChipValue}>
        {reading.value == null ? '—' : `${formatNumber(reading.value)} ${reading.unit}`}
      </span>
      <span className={s.probeChipDepth}>{reading.depthCm} см</span>
    </div>
  )
}
