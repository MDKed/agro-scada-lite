/* eslint-disable react-refresh/only-export-components -- файл конфигурации роутера,
   не компонент-модуль для HMR */
import { Navigate, createBrowserRouter, type DataRouter } from 'react-router'
import { setUnauthorizedHandler } from '@/api/client'
import { Shell } from './layout/Shell'
import { HomePage } from '@/pages/HomePage'
import { LoginPage } from '@/pages/LoginPage'
import { MorePage } from '@/pages/MorePage'
import { useUiStore } from '@/state/ui'

// 401 из API: сессия уже очищена клиентом — уводим на /login с возвратом
// на исходный путь (02 §4). DataRouter — тип экземпляра createBrowserRouter
export function installUnauthorizedRedirect(router: DataRouter): void {
  // аргумент обработчика — путь API-запроса (/updates?since=…, /channels…); он не UI-маршрут,
  // поэтому не используется: возврат после входа — на СТРАНИЦУ, где 401 застал пользователя
  // (router.state.location). Раньше сохраняли сам путь запроса: после логина попадали
  // на несуществующий маршрут (/dash/updates?since=… → error boundary 404 — прод 04.12).
  setUnauthorizedHandler(() => {
    useUiStore.getState().setSimMode(false)
    const here = router.state.location.pathname
    const from = here !== '/login' ? here : '/'
    void router.navigate('/login', { state: { from }, replace: true })
  })
}

/** /o без id — к выбранному объекту (или первый раздел заглушек) */
function ObjectsRedirect() {
  const selected = useUiStore((st) => st.selectedObjectId)
  return <Navigate to={selected != null ? `/o/${selected}` : '/settings/objects'} replace />
}

// basename — из base Vite (VITE_BASE_PATH), чтобы маршруты работали и под /dash/
export const router = createBrowserRouter(
  [
    { path: '/login', element: <LoginPage /> },
    {
      path: '/',
      element: <Shell />,
      children: [
        { index: true, element: <HomePage /> },
        { path: 'o', element: <ObjectsRedirect /> },
        {
          path: 'o/:objectId',
          lazy: () => import('@/pages/ObjectPage').then((m) => ({ Component: m.ObjectPage })),
        },
        {
          path: 'o/:objectId/p/:postId',
          lazy: () => import('@/pages/PostPage').then((m) => ({ Component: m.PostPage })),
        },
        {
          path: 'a/:actuatorId',
          lazy: () => import('@/pages/DevicePage').then((m) => ({ Component: m.DevicePage })),
        },
        {
          path: 'alarms',
          lazy: () => import('@/pages/AlarmsPage').then((m) => ({ Component: m.AlarmsPage })),
        },
        {
          path: 'charts',
          lazy: () => import('@/pages/ChartsPage').then((m) => ({ Component: m.ChartsPage })),
        },
        {
          path: 'rules',
          lazy: () => import('@/pages/RulesPage').then((m) => ({ Component: m.RulesPage })),
        },
        {
          path: 'schedules',
          lazy: () => import('@/pages/SchedulesPage').then((m) => ({ Component: m.SchedulesPage })),
        },
        {
          path: 'audit',
          lazy: () => import('@/pages/AuditPage').then((m) => ({ Component: m.AuditPage })),
        },
        {
          path: 'settings/*',
          lazy: () => import('@/pages/SettingsPage').then((m) => ({ Component: m.SettingsPage })),
        },
        { path: 'more', element: <MorePage /> },
      ],
    },
    // Витрина токенов — маршрут разработки, вне навигации (DECISIONS D-05)
    {
      path: '/dev/tokens',
      lazy: () => import('@/pages/dev/TokensPage').then((m) => ({ Component: m.TokensPage })),
    },
    // Витрина виджетов (T07) — тоже dev-маршрут вне навигации
    {
      path: '/dev/widgets',
      lazy: () => import('@/pages/dev/WidgetsPage').then((m) => ({ Component: m.WidgetsPage })),
    },
  ],
  {
    basename: import.meta.env.BASE_URL,
  },
)
