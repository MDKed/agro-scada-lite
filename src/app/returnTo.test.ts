import { describe, expect, it } from 'vitest'
import { safeReturnTo, stripBase } from './returnTo'

// 09.12 (прод): путь возврата должен быть путём ВНУТРИ приложения — без basename.
// router.state.location.pathname включает '/dash'; после входа получали /dash/dash/login (404).

describe('stripBase — отрезать basename', () => {
  it('basename отрезается как каталог-префикс', () => {
    expect(stripBase('/dash/o/1', '/dash')).toBe('/o/1')
    expect(stripBase('/dash/login', '/dash')).toBe('/login')
    expect(stripBase('/dash', '/dash')).toBe('/')
    expect(stripBase('/dash/o/1', '/dash/')).toBe('/o/1') // как VITE_BASE_PATH
  })

  it('корень и «похожий, но другой каталог» — путь не меняется', () => {
    expect(stripBase('/o/1', '/')).toBe('/o/1')
    expect(stripBase('/o/1', undefined)).toBe('/o/1')
    expect(stripBase('/dashboard', '/dash')).toBe('/dashboard')
    expect(stripBase('/o/1', '/dash')).toBe('/o/1')
  })
})

describe('safeReturnTo — возврат только на внутреннюю страницу', () => {
  it('внутренний путь остаётся как есть', () => {
    expect(safeReturnTo('/o/1/p/10', '/')).toBe('/o/1/p/10')
    expect(safeReturnTo('/', '/')).toBe('/')
    expect(safeReturnTo('/charts?from=1', '/')).toBe('/charts?from=1')
  })

  it('экран входа, пустое значение и не-путь — на главную', () => {
    expect(safeReturnTo('/login', '/')).toBe('/')
    expect(safeReturnTo(undefined, '/')).toBe('/')
    expect(safeReturnTo(null, '/')).toBe('/')
    expect(safeReturnTo(42, '/')).toBe('/')
    expect(safeReturnTo('o/1', '/')).toBe('/')
  })

  it('не внутренний адрес: два ведущих слэша или обратный слэш', () => {
    expect(safeReturnTo('//evil.example/x', '/')).toBe('/')
    expect(safeReturnTo('/\\evil.example', '/')).toBe('/')
  })

  it('остаток старой сборки в history.state: путь с basename', () => {
    expect(safeReturnTo('/dash/login', '/dash/')).toBe('/')
    expect(safeReturnTo('/dash/o/1', '/dash/')).toBe('/o/1')
    expect(safeReturnTo('/o/1', '/dash/')).toBe('/o/1')
  })
})
