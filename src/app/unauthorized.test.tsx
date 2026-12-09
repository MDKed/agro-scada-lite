import { useEffect, type ReactNode } from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/api/client'
import { LoginPage } from '@/pages/LoginPage'
import { clearSession, setSessionToken } from '@/state/session'
import { installUnauthorizedRedirect } from './router'

// Приёмка T03: 401 → редирект на /login с возвратом на исходную СТРАНИЦУ.
// 04.12 (прод): from больше не равен пути API-запроса — после входа браузер попадал на
// несуществующий маршрут /dash/updates?since=… (error boundary 404). Возврат — на UI-страницу,
// где 401 застал пользователя.
// 09.12 (прод): router.state.location включает basename, а сравнивали с '/login' без него —
// проверка «уже на экране входа» не срабатывала, from становился '/dash/login', и после
// повторного входа получали /dash/dash/login (error boundary 404).

function ProbePage({ path }: { path: string }) {
  useEffect(() => {
    // запрос падает 401 при рендере — как любой экран с данными
    void api.get(path).catch(() => {})
  }, [path])
  return <p>probe</p>
}

const UNAUTHORIZED = () =>
  new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'x' } }), {
    status: 401,
  })

type MountOptions = { basename?: string; login?: ReactNode; okPassword?: string }

/** Страница с запросом, падающим 401. С okPassword вход этим паролем отвечает токеном 't2';
 *  запросы с ним проходят (страница после входа не уходит снова на /login) */
async function mount401(initial: string, requestPath: string, opts: MountOptions = {}) {
  setSessionToken('t1')
  const router = createMemoryRouter(
    [
      { path: '/', element: <ProbePage path={requestPath} /> },
      { path: '/alarms', element: <ProbePage path={requestPath} /> },
      { path: '/o/:objectId', element: <ProbePage path={requestPath} /> },
      { path: '/o/:objectId/p/:postId', element: <ProbePage path={requestPath} /> },
      { path: '/login', element: opts.login ?? <p>login-page</p> },
    ],
    { initialEntries: [initial], ...(opts.basename ? { basename: opts.basename } : {}) },
  )
  installUnauthorizedRedirect(router)

  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('/auth/login')) {
        if (!opts.okPassword) return UNAUTHORIZED()
        const body = JSON.parse(String(init?.body ?? '{}')) as { password?: string }
        if (body.password !== opts.okPassword) return UNAUTHORIZED()
        return new Response(
          JSON.stringify({ token: 't2', user: { id: 1, login: 'demo', role: 'universal' } }),
          { status: 200 },
        )
      }
      return new Headers(init?.headers).get('Authorization') === 'Bearer t2'
        ? new Response('[]', { status: 200 })
        : UNAUTHORIZED()
    }),
  )

  render(<RouterProvider router={router} />)
  return router
}

const fromOf = (router: { state: { location: { state: unknown } } }) =>
  (router.state.location.state as { from?: string } | null)?.from

afterEach(() => {
  vi.unstubAllGlobals()
  clearSession()
})

async function run401(initial: string, requestPath: string): Promise<string | undefined> {
  const router = await mount401(initial, requestPath)
  await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
  expect(screen.getByText('login-page')).toBeInTheDocument()
  return fromOf(router)
}

describe('401 → редирект на /login', () => {
  it('после 401 роутер оказывается на /login; с главной — возврат на главную', async () => {
    expect(await run401('/', '/objects')).toBe('/')
  })

  it('from = страница, где застал 401 (поллер /updates — как на проде), а не путь API-запроса', async () => {
    expect(await run401('/alarms', '/updates?since=2026-12-04T00:00:00.000%2B03:00')).toBe(
      '/alarms',
    )
  })

  it('from хранит и параметры маршрута (экран поста)', async () => {
    expect(await run401('/o/1/p/5', '/tags/current?ids=a,b')).toBe('/o/1/p/5')
  })
})

describe('401 → редирект на /login под basename (прод: /dash)', () => {
  it('from — путь БЕЗ basename (иначе после входа /dash/dash/o/1)', async () => {
    const router = await mount401('/dash/o/1', '/objects', { basename: '/dash' })
    await waitFor(() => expect(router.state.location.pathname).toBe('/dash/login'))
    expect(fromOf(router)).toBe('/o/1')
  })

  it('серия 401 на экране входа не перезаписывает from (иначе /dash/dash/login)', async () => {
    const router = await mount401('/dash/o/1', '/objects', { basename: '/dash' })
    await waitFor(() => expect(router.state.location.pathname).toBe('/dash/login'))
    // несколько ответов 401 подряд: часть приходит, когда мы уже на экране входа
    await api.get('/updates?since=x').catch(() => {})
    await api.get('/tags/current?ids=a').catch(() => {})
    expect(router.state.location.pathname).toBe('/dash/login')
    expect(fromOf(router)).toBe('/o/1')
  })

  it('как у заказчика: токен протух → вход → возврат на ту же страницу', async () => {
    const user = userEvent.setup()
    const router = await mount401('/dash/o/1/p/10', '/tags/current?ids=a', {
      basename: '/dash',
      login: <LoginPage />,
      okPassword: 'demo',
    })
    await waitFor(() => expect(router.state.location.pathname).toBe('/dash/login'))

    // неверный пароль: 401 от /auth/login не должен трогать путь возврата
    await user.type(screen.getByLabelText('Логин'), 'demo')
    await user.type(screen.getByLabelText('Пароль'), 'wrong')
    await user.click(screen.getByRole('button', { name: 'Войти' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Неверный логин или пароль')
    expect(fromOf(router)).toBe('/o/1/p/10')

    await user.clear(screen.getByLabelText('Пароль'))
    await user.type(screen.getByLabelText('Пароль'), 'demo')
    await user.click(screen.getByRole('button', { name: 'Войти' }))

    await waitFor(() => expect(router.state.location.pathname).toBe('/dash/o/1/p/10'))
    expect(screen.getByText('probe')).toBeInTheDocument()
    expect(router.state.location.pathname).not.toContain('/dash/dash')
  })
})
