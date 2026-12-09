/*
 * Путь возврата после повторного входа (02 §4). Чистые функции без React — покрыты тестами.
 *
 * 09.12 (прод): router.state.location — «браузерный» путь, он ВКЛЮЧАЕТ basename
 * (на сервере '/dash'). Обработчик 401 сравнивал его с '/login' без basename: проверка
 * «уже на экране входа» не срабатывала, второй 401 из серии перезаписывал from на '/dash/login',
 * и после входа роутер приклеивал basename ещё раз — /dash/dash/login (error boundary 404).
 */

/** Путь внутри приложения (без basename): '/dash/o/1' при base '/dash' → '/o/1'.
 *  Отрезается только basename-каталог: '/dashboard' при base '/dash' не трогается. */
export function stripBase(pathname: string, base = '/'): string {
  // g обязателен: VITE_BASE_PATH='/dash/' — срезаются и ведущий, и завершающий слэши
  const root = `/${base.replace(/^\/+|\/+$/g, '')}`
  if (root === '/') return pathname
  if (pathname === root) return '/'
  return pathname.startsWith(`${root}/`) ? pathname.slice(root.length) : pathname
}

/**
 * Куда возвращаться после входа: только путь внутри приложения — с одним ведущим «/»,
 * без basename и не сам '/login' (иначе возврат на экран входа). Иначе '/'.
 * history.state переживает перезагрузку вкладки: в нем мог остаться путь с basename
 * от прошлой сборки ('/dash/login' → после входа /dash/dash/login).
 */
export function safeReturnTo(from: unknown, base: string = import.meta.env.BASE_URL): string {
  if (typeof from !== 'string' || !/^\/(?![/\\])/.test(from)) return '/'
  const path = stripBase(from, base)
  return path === '/login' ? '/' : path
}
