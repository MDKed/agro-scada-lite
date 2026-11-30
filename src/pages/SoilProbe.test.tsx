import { describe, expect, it } from 'vitest'
import { render, screen } from '@testing-library/react'
import { SoilProbe, levelTopPct, zoneCenterPct } from './SoilProbe'
import type { SoilDepthTag } from './Soil3D'

function tag(tagId: string, depthCm: number, unit = '%'): SoilDepthTag {
  return { tagId, depthCm, unit }
}

describe('levelTopPct / zoneCenterPct — равные интервалы уровней', () => {
  it('линии уровней идут с равным шагом (первая сверху, последняя снизу зонда)', () => {
    const tops = [0, 1, 2, 3, 4].map((i) => levelTopPct(i, 5))
    expect(tops[0]).toBeCloseTo(20, 0)
    expect(tops[4]).toBeCloseTo(78, 0)
    const gaps = tops.slice(1).map((t, i) => t - tops[i]!)
    for (const g of gaps) expect(g).toBeCloseTo(tops[1]! - tops[0]!, 6)
  })

  it('фрейм — строго посередине своей зоны между линиями', () => {
    const center0 = zoneCenterPct(0, 5)
    expect(center0).toBeCloseTo((levelTopPct(0, 5) + levelTopPct(1, 5)) / 2, 6)
    const center2 = zoneCenterPct(2, 5)
    expect(center2).toBeCloseTo((levelTopPct(2, 5) + levelTopPct(3, 5)) / 2, 6)
  })

  it('один уровень — середина зонда', () => {
    expect(levelTopPct(0, 1)).toBeCloseTo(49, 0)
    expect(zoneCenterPct(0, 1)).toBeCloseTo(49, 0)
  })
})

describe('SoilProbe — показания по зонам измерения', () => {
  it('влажность слева, температура справа, значение + глубина', () => {
    render(
      <SoilProbe
        moisture={[tag('m1', 10), tag('m2', 20)]}
        temperature={[tag('t1', 10, '°C')]}
        values={[
          { tag_id: 'm1', value: 23.4 },
          { tag_id: 'm2', value: null },
          { tag_id: 't1', value: 18.2 },
        ]}
      />,
    )
    const m1 = screen.getByTestId('probe-chip-m1')
    const t1 = screen.getByTestId('probe-chip-t1')
    // оба вида — одинаковый фрейм (единый класс, выключка по центру задаётся CSS)
    expect(m1.className).toContain('probeChip')
    expect(t1.className).toContain('probeChip')
    expect(m1).toHaveTextContent('23,4 %')
    expect(m1).toHaveTextContent('10 см')
    // нет данных — прочерк без выдуманного значения
    expect(screen.getByTestId('probe-chip-m2')).toHaveTextContent('—')
    // линии-разделители с подписями: по одной на каждый уровень (10 и 20 см — общие)
    expect(screen.getAllByText(/^Уровень \d+ см$/)).toHaveLength(2)
    expect(screen.getByText('Уровень 10 см')).toBeInTheDocument()
    expect(screen.getByText('Уровень 20 см')).toBeInTheDocument()
  })

  it('колонка без каналов — прочерк-заглушка', () => {
    render(
      <SoilProbe
        moisture={[tag('m1', 10)]}
        temperature={[]}
        values={[{ tag_id: 'm1', value: 20 }]}
      />,
    )
    expect(screen.getByText('—')).toBeInTheDocument()
    expect(screen.queryByTestId('probe-chip-t1')).not.toBeInTheDocument()
  })
})
