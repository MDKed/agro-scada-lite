import { useEffect } from 'react'
import { render, screen, waitFor } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api } from '@/api/client'
import { installUnauthorizedRedirect } from './router'
import { setSessionToken } from '@/state/session'

// Приёмка T03: 401 → редирект на /login с возвратом на исходную СТРАНИЦУ.
// 04.12 (прод): from больше не равен пути API-запроса — после входа браузер попадал на
// несуществующий маршрут /dash/updates?since=… (error boundary 404). Возврат — на UI-страницу,
// где 401 застал пользователя.

function ProbePage({ path }: { path: string }) {
  useEffect(() => {
    // запрос падает 401 при рендере — как любой экран с данными
    void api.get(path).catch(() => {})
  }, [path])
  return <p>probe</p>
}

afterEach(() => {
  vi.unstubAllGlobals()
})

async function run401(initial: string, requestPath: string): Promise<string | undefined> {
  setSessionToken('t1')
  const router = createMemoryRouter(
    [
      { path: '/', element: <ProbePage path={requestPath} /> },
      { path: '/alarms', element: <ProbePage path={requestPath} /> },
      { path: '/o/:objectId', element: <ProbePage path={requestPath} /> },
      { path: '/o/:objectId/p/:postId', element: <ProbePage path={requestPath} /> },
      { path: '/login', element: <p>login-page</p> },
    ],
    { initialEntries: [initial] },
  )
  installUnauthorizedRedirect(router)

  vi.stubGlobal(
    'fetch',
    vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: { code: 'UNAUTHORIZED', message: 'x' } }), {
        status: 401,
      }),
    ),
  )

  render(<RouterProvider router={router} />)

  await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
  expect(screen.getByText('login-page')).toBeInTheDocument()
  return (router.state.location.state as { from?: string } | null)?.from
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
