import { describe, expect, it } from 'vitest'
import { batteryPercent } from './post-helpers'

describe('batteryPercent — оценка заряда по напряжению', () => {
  it('диапазон 3,3–3,9 В → 0–100 %', () => {
    expect(batteryPercent(3300)).toBe(0)
    expect(batteryPercent(3600)).toBe(50)
    expect(batteryPercent(3900)).toBe(100)
  })

  it('клампится за пределами диапазона и обрабатывает нет данных', () => {
    expect(batteryPercent(2900)).toBe(0)
    expect(batteryPercent(4200)).toBe(100)
    expect(batteryPercent(null)).toBeNull()
    expect(batteryPercent(undefined)).toBeNull()
  })
})
