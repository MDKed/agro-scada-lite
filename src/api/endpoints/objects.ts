import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { components } from '@/api/types.gen'
import { api } from '../client'
import { getSessionToken } from '@/state/session'

type ObjectT = components['schemas']['Object']
type PostT = components['schemas']['Post']

/** Список объектов; запрос уходит только при наличии токена —
 *  иначе на /login серия 401 перезаписывает state.from редиректа */
export function useObjects(enabled = true) {
  return useQuery({
    queryKey: ['objects'],
    queryFn: () => api.get<ObjectT[]>('/objects'),
    enabled: enabled && getSessionToken() != null,
  })
}

/** Все посты (для страниц без object_id в параметрах, T14/T16) */
export function usePosts(enabled = true) {
  return useQuery({
    queryKey: ['posts', 'all'],
    queryFn: () => api.get<PostT[]>('/posts'),
    enabled: enabled && getSessionToken() != null,
  })
}

/** Изменение поста (BR-FE-9, PUT /posts/{id}): имя, участок, позиция на карте (lat/lon)
 *  и на 3D-сцене (scene_x/y). lat/lon = null снимает пост с карты. */
export function useUpdatePost() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: Partial<PostT> }) =>
      api.put<PostT>(`/posts/${id}`, body),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['posts'] }),
    // при ошибке маркер на карте должен вернуться на сохранённую позицию
    onError: () => void qc.invalidateQueries({ queryKey: ['posts'] }),
  })
}
