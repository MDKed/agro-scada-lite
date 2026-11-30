/*
 * Чистые хелперы страницы поста (07 §3.1) — перенесены из PostPage.tsx
 * (этап 8, §8.7): файл компонента экспортирует только компоненты.
 */

import { formatNumber } from '@/widgets/quality'

/** Ключ базовой станции: 'bs1' → 'БС-1' (формат receptions мока; BR-FE-1) */
export function bsLabel(key: string): string {
  return key.replace(/^bs/i, 'БС-')
}

export function batteryText(batMv: number | null | undefined): string {
  return batMv == null ? '—' : `${formatNumber(batMv / 1000)} В`
}

/**
 * Оценка заряда в % по напряжению: линейно 3,3–3,9 В → 0–100 % [ASSUMPTION:
 * диапазон литиевой батареи мока; реальная кривая разряда зависит от химии].
 */
export function batteryPercent(batMv: number | null | undefined): number | null {
  if (batMv == null) return null
  const pct = Math.round(((batMv - 3300) / (3900 - 3300)) * 100)
  return Math.min(100, Math.max(0, pct))
}
