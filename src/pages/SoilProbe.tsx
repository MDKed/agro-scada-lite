import { useMemo } from 'react'
import probeImg from '@/assets/soil-probe-alpha.png'
import { formatNumber } from '@/widgets/quality'
import { ru } from '@/i18n/ru'
import type { SoilDepthTag } from './Soil3D'
import s from './post.module.css'

/*
 * SoilProbe — вид «Текущие значения» поста с грунтовыми каналами:
 * фото зонда в центре, влажность слева, температура справа;
 * линии уровней идут с равным интервалом, фрейм показателя —
 * строго посередине своей зоны между соседними линиями.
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

/** Позиция линии уровня по номеру: уровни распределяются равномерно между кольцами зонда */
export function levelTopPct(index: number, count: number): number {
  if (count <= 1) return ((RING_TOP + RING_BOTTOM) / 2) * 100
  return (RING_TOP + (index / (count - 1)) * (RING_BOTTOM - RING_TOP)) * 100
}

/** Середина зоны между линией уровня index и следующей (для последней — ниже линии на полинтервал) */
export function zoneCenterPct(index: number, count: number): number {
  if (count <= 1) return ((RING_TOP + RING_BOTTOM) / 2) * 100
  const gap = (RING_BOTTOM - RING_TOP) / (count - 1)
  return (RING_TOP + index * gap + gap / 2) * 100
}

export function SoilProbe({ moisture, temperature, values }: SoilProbeProps) {
  const valueByTag = useMemo(() => {
    const map = new Map<string, number | null>()
    for (const v of values) if (v.tag_id) map.set(v.tag_id, v.value ?? null)
    return map
  }, [values])

  const toReading = (t: SoilDepthTag): ProbeReading => ({
    tagId: t.tagId,
    depthCm: t.depthCm,
    unit: t.unit,
    value: valueByTag.get(t.tagId) ?? null,
  })

  const moist = [...moisture].sort((a, b) => a.depthCm - b.depthCm).map(toReading)
  const temp = [...temperature].sort((a, b) => a.depthCm - b.depthCm).map(toReading)

  // Уровни измерения (объединение глубин) — линии с равным интервалом по номеру уровня
  const levels = useMemo(
    () => [...new Set([...moisture, ...temperature].map((t) => t.depthCm))].sort((a, b) => a - b),
    [moisture, temperature],
  )
  const levelIndex = useMemo(() => new Map(levels.map((d, i) => [d, i])), [levels])

  return (
    <section className={s.probe} aria-label={ru.postPage.values}>
      {/* шапка как у «Разреза почвы»: заголовок внутри фрейма */}
      <div className={s.soilHead}>
        <h2 className={s.blockTitle}>{ru.postPage.values}</h2>
      </div>

      <div className={s.probePanel} data-testid="soil-probe">
        {levels.map((d, i) => (
          <div
            key={`line${d}`}
            className={s.probeLevelLine}
            style={{ top: `${levelTopPct(i, levels.length)}%` }}
          >
            <span className={s.probeLevelLabel}>Уровень {d} см</span>
          </div>
        ))}
        <div className={s.probeCol} aria-label={ru.soil3d.modeMoisture}>
          <span className={`${s.probeColTitle} ${s.probeColTitleLeft}`}>
            {ru.soil3d.modeMoisture}
          </span>
          {moist.map((r) => (
            <ProbeChip
              key={r.tagId}
              reading={r}
              levelIndex={levelIndex}
              levelCount={levels.length}
            />
          ))}
          {moist.length === 0 && <span className={s.probeNone}>—</span>}
        </div>

        <img className={s.probeImg} src={probeImg} alt={ru.postPage.probeAlt} loading="lazy" />

        <div className={s.probeCol} aria-label={ru.soil3d.modeTemp}>
          <span className={`${s.probeColTitle} ${s.probeColTitleRight}`}>{ru.soil3d.modeTemp}</span>
          {temp.map((r) => (
            <ProbeChip
              key={r.tagId}
              reading={r}
              levelIndex={levelIndex}
              levelCount={levels.length}
            />
          ))}
          {temp.length === 0 && <span className={s.probeNone}>—</span>}
        </div>
      </div>
    </section>
  )
}

/** Показатель уровня — просто надпись: значение и глубина, без плашки */
function ProbeChip({
  reading,
  levelIndex,
  levelCount,
}: {
  reading: ProbeReading
  levelIndex: Map<number, number>
  levelCount: number
}) {
  const idx = levelIndex.get(reading.depthCm) ?? 0
  const top = zoneCenterPct(idx, levelCount)
  return (
    <div
      className={s.probeChip}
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
