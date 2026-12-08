// Токен сессии: память + sessionStorage, не localStorage (02_ARCHITECTURE_FE §4).
// 401 из API → clearSession() + переход на /login (обвязка в app/router.tsx).
// Роль (universal/viewer, 08.12): viewer = учётка заказчика — настройки скрыты, мутации
// запрещены на бекенде (403), кроме перемещения постов (PUT /posts/{id} lat/lon).

const KEY = 'agro-scada.session.token'
const USER_KEY = 'agro-scada.session.user'
const ROLE_KEY = 'agro-scada.session.role'

let token: string | null = readStorage()
let userLogin: string | null = readUser()
let role: string = readRole()

function readStorage(): string | null {
  try {
    return sessionStorage.getItem(KEY)
  } catch {
    // sessionStorage недоступен (иные ограничения) — токен только в памяти
    return null
  }
}

function readUser(): string | null {
  try {
    return sessionStorage.getItem(USER_KEY)
  } catch {
    return null
  }
}

function readRole(): string {
  try {
    return sessionStorage.getItem(ROLE_KEY) ?? 'universal'
  } catch {
    return 'universal'
  }
}

export function getSessionToken(): string | null {
  return token
}

/** Логин пользователя для шапки (T06); хранится вместе с токеном */
export function getSessionUser(): string | null {
  return userLogin
}

/** Роль сессии: 'viewer' — только просмотр и перемещение постов (08.12) */
export function getSessionRole(): string {
  return role
}

export function setSessionToken(value: string, login?: string, userRole?: string): void {
  token = value
  userLogin = login ?? userLogin
  role = userRole ?? role
  try {
    sessionStorage.setItem(KEY, value)
    if (login) sessionStorage.setItem(USER_KEY, login)
    sessionStorage.setItem(ROLE_KEY, role)
  } catch {
    // память уже обновлена — продолжаем
  }
}

export function clearSession(): void {
  token = null
  userLogin = null
  role = 'universal'
  try {
    sessionStorage.removeItem(KEY)
    sessionStorage.removeItem(USER_KEY)
    sessionStorage.removeItem(ROLE_KEY)
  } catch {
    // память уже очищена — продолжаем
  }
}
