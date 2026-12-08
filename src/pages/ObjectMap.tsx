import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { createRoot, type Root } from 'react-dom/client'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import type { components } from '@/api/types.gen'
import { useUpdatePost } from '@/api/endpoints/objects'
import { formatApiError } from '@/api/errors'
import { ru } from '@/i18n/ru'
import {
  DEFAULT_VIEW,
  STATUS_COLOR,
  STATUS_LABEL,
  drawingBounds,
  modemsOfPost,
  offlineTileUrl,
  postPoint,
  ringCentroid,
  roundLatLng,
  splitPlaced,
  valuesOfPost,
  zoneStyle,
  type DrawingCalib,
} from './map-helpers'
import s from './object-map.module.css'

/*
 * Функциональная карта объекта (вкладка «Карта»). Заменяет iframe офлайн-планировщика
 * (D-49): там посты были зашиты в файл и к БД не относились. Здесь:
 *  - посты — из БД (GET /posts), цвет маркера = worst_status (тревога / нет связи / в норме),
 *    popup с текущими значениями и переходом на экран поста;
 *  - позиция: маркер перетаскивается, «Разместить» ставит пост кликом по карте, «Снять с карты»
 *    в popup стирает координаты (пост уходит в список «Не размещён»);
 *    сохранение — PUT /posts/{id} (lat/lon, 6 знаков), ошибка → маркер возвращается;
 *  - подложка: зоны посадок (218 кварталов из KML) и геопривязанные чертежи полива
 *    (2024/2021, калибровка из офлайн-редактора — public/map/*), тайлы спутника:
 *    офлайн-кэш /dash/tiles (LAN без интернета) с подменой из интернета, если тайла нет.
 * Офлайн-планировщик остаётся доступен кнопкой «Планировщик полива» (отдельное окно).
 */

type PostT = components['schemas']['Post']
type TagValueT = components['schemas']['TagValue']
type ModemT = components['schemas']['Modem']

type ZonesFC = GeoJSON.FeatureCollection<
  GeoJSON.Polygon,
  { id?: string; code?: string; name?: string; variety?: string; ha?: number | null; cat?: string }
>

const BASE = import.meta.env.BASE_URL
const ESRI_URL =
  'https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}'
const OSM_URL = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png'
const ATTR_ESRI = 'Esri, Maxar, Earthstar Geographics'
const ATTR_OSM = '© OpenStreetMap'
/** офлайн-кэш: tools/fetch_offline_tiles.py качает z12..z17, дальше Leaflet растягивает z17 */
const OFFLINE_MAX_NATIVE_ZOOM = 17

type BaseKind = 'offline' | 'esri' | 'osm' | 'none'
type PostFilter = 'all' | 'problems' | 'offline'

function esriUrl(z: number, x: number, y: number): string {
  return ESRI_URL.replace('{z}', String(z)).replace('{x}', String(x)).replace('{y}', String(y))
}

function esc(v: unknown): string {
  return String(v ?? '').replace(
    /[&<>"]/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c] ?? c,
  )
}

function fmtVal(v: number | null | undefined): string {
  return v == null ? '—' : String(Math.round(v * 10) / 10).replace('.', ',')
}

/** Чертёж с поворотом листа: Leaflet позиционирует картинку через style.transform
 *  (translate3d + scale) — добавляем rotate, не затирая его (как RotatedOverlay офлайн-редактора). */
type RotatedOptions = L.ImageOverlayOptions & { rotation?: number }
const RotatedOverlay = L.ImageOverlay.extend({
  options: { rotation: 0 },
  _reset(this: L.ImageOverlay & { _image?: HTMLElement; _baseTf?: string }) {
    // _reset — внутренний метод Leaflet (в типах не описан): базовое позиционирование картинки
    const proto = L.ImageOverlay.prototype as unknown as { _reset: () => void }
    proto._reset.call(this)
    const img = this._image
    if (!img) return
    if (this._baseTf === undefined || !img.style.transform.startsWith(this._baseTf)) {
      this._baseTf = img.style.transform
    }
    const rotation = (this.options as RotatedOptions).rotation ?? 0
    img.style.transform = `${this._baseTf} rotate(${rotation}deg)`
    img.style.transformOrigin = 'center center'
  },
}) as unknown as new (
  url: string,
  bounds: L.LatLngBoundsExpression,
  options?: RotatedOptions,
) => L.ImageOverlay

function postIcon(color: string): L.DivIcon {
  return L.divIcon({
    className: '',
    html: `<div class="${s.postIcon}" style="background:${color}" data-testid="map-post">💧</div>`,
    iconSize: [28, 28],
    iconAnchor: [14, 14],
  })
}

function statusOf(p: PostT) {
  return p.worst_status ?? 'ok'
}

function matchesFilter(p: PostT, f: PostFilter): boolean {
  if (f === 'offline') return statusOf(p) === 'offline'
  if (f === 'problems') return statusOf(p) === 'alarm' || statusOf(p) === 'warn'
  return true
}

function modemNames(postId: number, current: TagValueT[], modems: ModemT[]): string[] {
  const euis = new Set(modemsOfPost(postId, current))
  return modems
    .filter((m) => m.dev_eui != null && euis.has(m.dev_eui))
    .map((m) => m.dev_name ?? m.dev_eui ?? '')
}

/*
 * Содержимое popup поста. Живёт в ОТДЕЛЬНОМ React-корне (DOM-узел Leaflet, createRoot), то есть
 * вне <RouterProvider>: <Link> из react-router здесь падает (контекст роутера null → пустой
 * popup). Переход на пост и «Снять с карты» — колбэки из основного дерева.
 */
function PostPopup({
  post,
  values,
  modems,
  onOpen,
  onUnplace,
  onLayout,
}: {
  post: PostT
  values: TagValueT[]
  modems: string[]
  onOpen: () => void
  onUnplace: () => void
  onLayout: () => void
}) {
  // Leaflet измеряет DOM popup только при открытии/обновлении и про React не знает: после
  // КАЖДОГО коммита (первый рендер, свежие значения) даём ему пересчитать размер и позицию
  useLayoutEffect(onLayout)
  const st = statusOf(post)
  return (
    <div className={s.pop}>
      <strong>{post.name}</strong>
      {post.plot_name ? <span className={s.hint}> · {post.plot_name}</span> : null}
      <div className={s.popMeta}>
        <span className={s.dot} style={{ background: STATUS_COLOR[st] }} />
        {STATUS_LABEL[st]}
        {modems.length > 0 && ` · ${ru.objectMap.modem}: ${modems.join(', ')}`}
      </div>
      {values.length === 0 ? (
        <div className={s.hint}>{ru.objectMap.noValues}</div>
      ) : (
        <div className={s.popList}>
          {values.slice(0, 8).map((v, i) => (
            <div key={`${v.tag_id ?? ''}-${i}`} className={s.popRow}>
              <span>{v.name ?? v.tag_id}</span>
              <b>
                {fmtVal(v.value)} {v.unit}
              </b>
            </div>
          ))}
        </div>
      )}
      <div className={s.popActions}>
        <button type="button" className={`${s.popBtn} ${s.popLink}`} onClick={onOpen}>
          {ru.objectPage.openPost} →
        </button>
        <button type="button" className={s.popBtn} onClick={onUnplace}>
          {ru.objectMap.unplace}
        </button>
      </div>
    </div>
  )
}

export function ObjectMap({
  objectId,
  posts,
  current,
  modems,
}: {
  objectId: number
  posts: PostT[]
  current: TagValueT[]
  modems: ModemT[]
}) {
  const elRef = useRef<HTMLDivElement>(null)
  const layersRef = useRef<HTMLDivElement>(null)
  const sideRef = useRef<HTMLElement>(null)
  const mapRef = useRef<L.Map | null>(null)
  const baseLayerRef = useRef<L.Layer | null>(null)
  const zonesLayerRef = useRef<L.GeoJSON | null>(null)
  const labelsLayerRef = useRef<L.LayerGroup | null>(null)
  const drawLayerRef = useRef<L.ImageOverlay | null>(null)
  const markersRef = useRef(new Map<number, L.Marker>())
  const fittedRef = useRef(false)

  const update = useUpdatePost()
  const [base, setBase] = useState<BaseKind>('offline')
  const [showZones, setShowZones] = useState(true)
  const [showLabels, setShowLabels] = useState(false)
  // по умолчанию чертёж скрыт (08.12, владелец) — включается в панели «Слои»
  const [drawKey, setDrawKey] = useState<'main' | 'old' | null>(null)
  const [opacity, setOpacity] = useState(0.7)
  const [filter, setFilter] = useState<PostFilter>('all')
  const [placingId, setPlacingId] = useState<number | null>(null)
  const [sideOpen, setSideOpen] = useState(
    () => typeof window === 'undefined' || window.innerWidth >= 900,
  )
  // окошко «Слои» сворачивается: на узком экране оно закрывало больше половины карты
  const [layersOpen, setLayersOpen] = useState(
    () => typeof window === 'undefined' || window.innerWidth >= 900,
  )
  const [zones, setZones] = useState<ZonesFC | null>(null)
  const [drawings, setDrawings] = useState<Record<string, DrawingCalib> | null>(null)
  const [flash, setFlash] = useState<{ text: string; kind: 'ok' | 'err' } | null>(null)

  // свежие данные для обработчиков Leaflet (замыкания в effect'ах не устаревают)
  const dataRef = useRef({ posts, current, modems, filter })
  useEffect(() => {
    dataRef.current = { posts, current, modems, filter }
  })
  const objectIdRef = useRef(objectId)
  useEffect(() => {
    objectIdRef.current = objectId
  })

  const flashRef = useRef<(text: string, kind: 'ok' | 'err') => void>(() => {})
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined
    flashRef.current = (text, kind) => {
      setFlash({ text, kind })
      if (timer) clearTimeout(timer)
      timer = setTimeout(() => setFlash(null), 4000)
    }
    return () => {
      if (timer) clearTimeout(timer)
    }
  }, [])

  // сохранение позиции: PUT /posts/{id} (ll = null — снять с карты); при ошибке useUpdatePost
  // инвалидирует posts → маркер вернётся на сохранённую позицию
  const saveRef = useRef<(id: number, ll: L.LatLng | null) => void>(() => {})
  useEffect(() => {
    saveRef.current = (id, ll) => {
      update.mutate(
        {
          id,
          body: {
            lat: ll ? roundLatLng(ll.lat) : null,
            lon: ll ? roundLatLng(ll.lng) : null,
          },
        },
        {
          onSuccess: () =>
            flashRef.current(ll ? ru.objectMap.saved : ru.objectMap.unplacedSaved, 'ok'),
          onError: (err) => flashRef.current(formatApiError(err), 'err'),
        },
      )
    }
  })

  // popup — React-корень в DOM-узле Leaflet; активен один, при закрытии корень размонтируется
  const activePopupRef = useRef<{
    pid: number
    root: Root
    marker: L.Marker
    dispose: () => void
  } | null>(null)

  // «Открыть пост»: navigate из основного дерева (в корне popup нет роутера — см. PostPopup)
  const navigate = useNavigate()
  const openPostRef = useRef<(post: PostT) => void>(() => {})
  useEffect(() => {
    openPostRef.current = (post) => {
      if (post.id != null) navigate(`/o/${objectIdRef.current}/p/${post.id}`)
    }
  })

  // «Снять с карты»: popup закрывается сразу, координаты стираются через PUT (lat/lon = null)
  const unplaceRef = useRef<(post: PostT, marker: L.Marker) => void>(() => {})
  useEffect(() => {
    unplaceRef.current = (post, marker) => {
      const pid = post.id
      if (pid == null) return
      marker.closePopup()
      saveRef.current(pid, null)
    }
  })

  /** Отступы автопанорамирования popup. «Слои» (и на узком экране список постов) лежат ПОВЕРХ
   *  карты: popup-слой Leaflet внутри трансформируемой map-pane, z-index его выше не поднимет.
   *  Поэтому Leaflet панорамирует карту так, чтобы popup встал рядом с панелью, а не под ней. */
  function popupPadding() {
    const mapEl = elRef.current
    const m = mapEl?.getBoundingClientRect()
    let tlX = 5
    let tlY = 5
    let brX = 5
    const lb = layersRef.current?.getBoundingClientRect()
    if (m && lb) {
      tlX = Math.max(5, lb.right - m.left + 6)
      tlY = Math.max(5, lb.bottom - m.top + 6)
    }
    const sd = sideRef.current?.getBoundingClientRect()
    // на широком экране список постов — сосед карты, не перекрывает её
    if (m && sd && sd.left < m.right - 1) brX = Math.max(5, m.right - sd.left + 6)
    return {
      autoPanPaddingTopLeft: L.point(tlX, tlY),
      autoPanPaddingBottomRight: L.point(brX, 5),
    }
  }

  const openPopupRef = useRef<(post: PostT, marker: L.Marker) => void>(() => {})
  useEffect(() => {
    openPopupRef.current = (post, marker) => {
      const pid = post.id
      if (pid == null) return
      const { current: cur, modems: md, posts: list } = dataRef.current
      // обработчик клика маркера создан один раз — берём свежую версию поста
      const fresh = list.find((x) => x.id === pid) ?? post
      activePopupRef.current?.dispose()
      activePopupRef.current = null
      const node = document.createElement('div')
      const root = createRoot(node)
      let disposed = false
      const dispose = () => {
        if (disposed) return
        disposed = true
        root.unmount()
      }
      let opened = false
      // popup открывается только после ПЕРВОГО коммита React: иначе Leaflet измеряет ещё
      // пустой узел и позиционирует окно как пустышку (готовое вылезало за край карты);
      // следующие коммиты (свежие значения) → пересчёт размера и позиции
      const afterRender = () => {
        if (disposed) return
        if (!opened) {
          opened = true
          marker.bindPopup(node, { maxWidth: 340, minWidth: 240, ...popupPadding() }).openPopup()
          marker.once('popupclose', () => {
            dispose()
            if (activePopupRef.current?.dispose === dispose) activePopupRef.current = null
          })
          return
        }
        const popup = marker.getPopup() as L.Popup | undefined
        popup?.update()
      }
      root.render(
        <PostPopup
          post={fresh}
          values={valuesOfPost(pid, cur)}
          modems={modemNames(pid, cur, md)}
          onOpen={() => openPostRef.current(fresh)}
          onUnplace={() => unplaceRef.current(fresh, marker)}
          onLayout={afterRender}
        />,
      )
      activePopupRef.current = { pid, root, marker, dispose }
    }
  })

  /** Синхронизация маркеров с posts: без пересоздания, чтобы открытый popup не закрывался */
  const syncMarkers = useCallback(() => {
    const map = mapRef.current
    if (!map) return
    const { posts: list, filter: f } = dataRef.current
    // на карте — только посты с координатами; потерявшие их (сняли в другом окне) убираются
    const placed = list.filter((p) => p.id != null && postPoint(p) && matchesFilter(p, f))
    const ids = new Set(placed.map((p) => p.id as number))
    const markers = markersRef.current
    for (const [id, m] of markers) {
      if (!ids.has(id)) {
        // открытый popup закрываем сами: его React-корень освобождается в popupclose
        m.closePopup()
        map.removeLayer(m)
        markers.delete(id)
      }
    }
    for (const p of placed) {
      const ll = postPoint(p)
      if (!ll) continue
      const pid = p.id as number
      const color = STATUS_COLOR[statusOf(p)]
      let marker = markers.get(pid)
      if (marker) {
        marker.setLatLng(ll)
        marker.setIcon(postIcon(color))
      } else {
        marker = L.marker(ll, {
          icon: postIcon(color),
          draggable: true,
          zIndexOffset: 500,
          title: p.name,
        })
        const mk = marker
        marker.on('dragend', () => saveRef.current(pid, mk.getLatLng()))
        marker.on('click', () => openPopupRef.current(p, mk))
        markers.set(pid, marker)
      }
      marker.addTo(map)
    }
  }, [])
  useEffect(() => {
    syncMarkers()
  }, [syncMarkers, posts, filter])

  // данные обновились (поллер 60 с) → перерисовать открытый popup свежими значениями
  useEffect(() => {
    const active = activePopupRef.current
    if (!active) return
    const { posts: list, current: cur, modems: md } = dataRef.current
    const post = list.find((x) => x.id === active.pid)
    if (!post) return
    active.root.render(
      <PostPopup
        post={post}
        values={valuesOfPost(active.pid, cur)}
        modems={modemNames(active.pid, cur, md)}
        onOpen={() => openPostRef.current(post)}
        onUnplace={() => unplaceRef.current(post, active.marker)}
        onLayout={() => {
          const popup = active.marker.getPopup() as L.Popup | undefined
          popup?.update()
        }}
      />,
    )
  }, [posts, current, modems])

  // --- инициализация карты ---
  useEffect(() => {
    const el = elRef.current
    if (!el || mapRef.current) return
    const map = L.map(el, { zoomControl: false, attributionControl: true }).setView(
      DEFAULT_VIEW.center,
      DEFAULT_VIEW.zoom,
    )
    L.control.zoom({ position: 'bottomright' }).addTo(map)
    mapRef.current = map
    const markers = markersRef.current
    syncMarkers()
    return () => {
      activePopupRef.current?.dispose()
      activePopupRef.current = null
      markers.clear()
      map.remove()
      mapRef.current = null
    }
  }, [syncMarkers])

  // --- статические слои: зоны и калибровки чертежей (public/map) ---
  useEffect(() => {
    let alive = true
    void fetch(`${BASE}map/zones.geojson`)
      .then((r) => r.json() as Promise<ZonesFC>)
      .then((j) => {
        if (!alive) return
        setZones(j)
      })
      .catch(() => {
        /* без файла зон карта остаётся рабочей — просто без контуров */
      })
    void fetch(`${BASE}map/drawings.json`)
      .then((r) => r.json() as Promise<Record<string, DrawingCalib>>)
      .then((j) => {
        if (alive) setDrawings(j)
      })
      .catch(() => {
        /* чертежи необязательны */
      })
    return () => {
      alive = false
    }
  }, [])

  // --- подложка ---
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    baseLayerRef.current?.remove()
    baseLayerRef.current = null
    let layer: L.Layer
    if (base === 'offline') {
      const tiles = L.tileLayer(offlineTileUrl(BASE), {
        minZoom: 11,
        maxZoom: 19,
        maxNativeZoom: OFFLINE_MAX_NATIVE_ZOOM,
        attribution: ATTR_ESRI,
      })
      // тайла нет в кэше (или он не читается) → берём из интернета; сети нет — остаётся пустым.
      // dataset.fallback защищает от бесконечного «ошибка → подмена → ошибка».
      tiles.on('tileerror', (e: L.TileErrorEvent) => {
        const img = e.tile as HTMLImageElement
        if (img.dataset.fallback) return
        img.dataset.fallback = '1'
        img.src = esriUrl(e.coords.z, e.coords.x, e.coords.y)
      })
      layer = tiles
    } else if (base === 'esri') {
      layer = L.tileLayer(ESRI_URL, { maxZoom: 19, attribution: ATTR_ESRI })
    } else if (base === 'osm') {
      layer = L.tileLayer(OSM_URL, { maxZoom: 19, attribution: ATTR_OSM })
    } else {
      layer = L.layerGroup()
    }
    layer.addTo(map)
    baseLayerRef.current = layer
    return () => {
      layer.remove()
      if (baseLayerRef.current === layer) baseLayerRef.current = null
    }
  }, [base])

  // --- зоны посадок + подписи кодов (с зума 14, как в редакторе) ---
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    zonesLayerRef.current?.remove()
    zonesLayerRef.current = null
    labelsLayerRef.current?.remove()
    labelsLayerRef.current = null
    if (!showZones || !zones) return
    const gl = L.geoJSON(zones, {
      style: (f) => zoneStyle(f?.properties?.cat),
      onEachFeature: (f, ly) => {
        const p = f.properties ?? {}
        ly.bindTooltip(
          `<b>${esc(p.name)}</b>${p.variety ? `<br>${esc(p.variety)}` : ''}${
            p.ha ? `<br>${esc(p.ha)} га` : ''
          }`,
          { sticky: true },
        )
      },
    }).addTo(map)
    zonesLayerRef.current = gl
    const labels = L.layerGroup()
    for (const f of zones.features ?? []) {
      const code = f.properties?.code
      const ring = f.geometry?.type === 'Polygon' ? f.geometry.coordinates[0] : undefined
      if (!code || !ring) continue
      L.marker(ringCentroid(ring), {
        interactive: false,
        icon: L.divIcon({
          className: '',
          html: `<div class="${s.zoneLabel}">${esc(code)}</div>`,
          iconSize: [0, 0],
        }),
      }).addTo(labels)
    }
    labelsLayerRef.current = labels
    // первый показ — охват зон (как init() офлайн-редактора); дальше вид не трогаем
    if (!fittedRef.current) {
      fittedRef.current = true
      map.fitBounds(gl.getBounds().pad(0.02))
    }
  }, [zones, showZones])

  useEffect(() => {
    const map = mapRef.current
    const labels = labelsLayerRef.current
    if (!map || !labels) return
    const apply = () => {
      if (showLabels && map.getZoom() >= 14) labels.addTo(map)
      else labels.remove()
    }
    apply()
    map.on('zoomend', apply)
    return () => {
      map.off('zoomend', apply)
    }
  }, [showLabels, zones, showZones])

  // --- чертёж полива (поворотный imageOverlay, калибровка из drawings.json) ---
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    drawLayerRef.current?.remove()
    drawLayerRef.current = null
    const d = drawKey ? drawings?.[drawKey] : undefined
    if (!d) return
    const ov = new RotatedOverlay(`${BASE}${d.img}`, drawingBounds(d), {
      opacity,
      rotation: d.rotCss ?? 0,
      interactive: false,
    })
    ov.addTo(map)
    drawLayerRef.current = ov
    return () => {
      ov.remove()
      if (drawLayerRef.current === ov) drawLayerRef.current = null
    }
  }, [drawings, drawKey, opacity])

  // --- режим размещения: клик по карте ставит пост и сохраняет ---
  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const container = map.getContainer()
    if (placingId == null) {
      container.style.cursor = ''
      return
    }
    container.style.cursor = 'crosshair'
    const onClick = (e: L.LeafletMouseEvent) => {
      saveRef.current(placingId, e.latlng)
      setPlacingId(null)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPlacingId(null)
    }
    map.once('click', onClick)
    window.addEventListener('keydown', onKey)
    return () => {
      container.style.cursor = ''
      map.off('click', onClick)
      window.removeEventListener('keydown', onKey)
    }
  }, [placingId])

  // --- боковая панель: после сворачивания карта занимает её место ---
  useEffect(() => {
    const raf = requestAnimationFrame(() => mapRef.current?.invalidateSize())
    return () => cancelAnimationFrame(raf)
  }, [sideOpen])

  const { placed, unplaced } = splitPlaced(posts)
  const shown = posts.filter((p) => matchesFilter(p, filter))

  function focusPost(p: PostT) {
    const map = mapRef.current
    const ll = postPoint(p)
    if (!map || !ll) return
    map.setView(ll, Math.max(map.getZoom(), 16), { animate: true })
    const marker = p.id != null ? markersRef.current.get(p.id) : undefined
    if (marker) marker.fire('click')
  }

  return (
    <div>
      <div className={s.bar}>
        {placingId != null && <span className={s.placeHint}>{ru.objectMap.placeHint}</span>}
        {flash && (
          <span className={flash.kind === 'ok' ? s.flashOk : s.flashErr}>{flash.text}</span>
        )}
        <button
          type="button"
          className={s.windowBtn}
          onClick={() =>
            window.open(`${BASE}poliv/index_single.html`, 'poliv', 'width=1200,height=850')
          }
          title={ru.objectMap.plannerHint}
        >
          ✎ {ru.objectMap.planner}
        </button>
      </div>
      <div className={s.wrap}>
        <div className={s.map} ref={elRef} data-testid="object-map" />

        <div className={s.layers} ref={layersRef}>
          <button
            type="button"
            className={s.layersHead}
            aria-expanded={layersOpen}
            onClick={() => setLayersOpen((v) => !v)}
          >
            {ru.objectMap.layers}
            <span aria-hidden="true">{layersOpen ? '▴' : '▾'}</span>
          </button>
          {layersOpen && (
            <>
              <hr />
              {(
                [
                  ['offline', ru.objectMap.baseOffline],
                  ['esri', ru.objectMap.baseEsri],
                  ['osm', ru.objectMap.baseOsm],
                  ['none', ru.objectMap.baseNone],
                ] as const
              ).map(([key, label]) => (
                <label key={key}>
                  <input
                    type="radio"
                    name="map-base"
                    checked={base === key}
                    onChange={() => setBase(key)}
                  />
                  {label}
                </label>
              ))}
              <hr />
              <label>
                <input
                  type="checkbox"
                  checked={showZones}
                  onChange={(e) => setShowZones(e.target.checked)}
                />
                {ru.objectMap.zones}
              </label>
              <label>
                <input
                  type="checkbox"
                  checked={showLabels}
                  onChange={(e) => setShowLabels(e.target.checked)}
                />
                {ru.objectMap.zoneLabels}
              </label>
              <label>
                <select
                  className={s.select}
                  aria-label={ru.objectMap.drawing}
                  value={drawKey ?? ''}
                  onChange={(e) => setDrawKey((e.target.value || null) as 'main' | 'old' | null)}
                >
                  <option value="">{ru.objectMap.drawingNone}</option>
                  <option value="main">2024</option>
                  <option value="old">2021</option>
                </select>
              </label>
              <label className={s.inline}>
                {ru.objectMap.opacity}
                <input
                  type="range"
                  min={20}
                  max={100}
                  value={Math.round(opacity * 100)}
                  onChange={(e) => setOpacity(Number(e.target.value) / 100)}
                  style={{ width: 90 }}
                />
              </label>
              <hr />
              {(
                [
                  ['all', ru.objectMap.postsAll],
                  ['problems', ru.objectMap.postsProblems],
                  ['offline', ru.objectMap.postsOffline],
                ] as const
              ).map(([key, label]) => (
                <label key={key}>
                  <input
                    type="radio"
                    name="map-filter"
                    checked={filter === key}
                    onChange={() => setFilter(key)}
                  />
                  {label}
                </label>
              ))}
            </>
          )}
        </div>

        <button
          type="button"
          className={s.sideToggle}
          aria-label={sideOpen ? 'Скрыть список постов' : 'Показать список постов'}
          aria-expanded={sideOpen}
          onClick={() => setSideOpen((v) => !v)}
        >
          {sideOpen ? '›' : '‹'}
        </button>

        {sideOpen && (
          <aside className={s.side} ref={sideRef}>
            <div className={s.sideHead}>{ru.objectMap.postsAll}</div>
            <div className={s.list} data-testid="map-post-list">
              {shown.length === 0 && <div className={s.hintPad}>{ru.objectMap.noPosts}</div>}
              {shown.map((p) => {
                const st = statusOf(p)
                const placedOnMap = postPoint(p) != null
                const values = valuesOfPost(p.id ?? -1, current)
                return (
                  <div
                    key={p.id}
                    className={s.row}
                    role="button"
                    tabIndex={0}
                    onClick={() => placedOnMap && focusPost(p)}
                    onKeyDown={(e) => {
                      if ((e.key === 'Enter' || e.key === ' ') && placedOnMap) {
                        e.preventDefault()
                        focusPost(p)
                      }
                    }}
                  >
                    <span className={s.dot} style={{ background: STATUS_COLOR[st] }} />
                    <span className={s.rowMain}>
                      <span className={s.rowName}>
                        {p.name}
                        {p.plot_name ? <span className={s.hint}> · {p.plot_name}</span> : null}
                      </span>
                      <span className={s.rowMeta}>
                        {placedOnMap ? STATUS_LABEL[st] : ru.objectMap.unplaced}
                        {placedOnMap &&
                          values.length > 0 &&
                          ` · ${values[0]?.name ?? ''}: ${fmtVal(values[0]?.value)} ${values[0]?.unit ?? ''}`}
                      </span>
                    </span>
                    {!placedOnMap && p.id != null && (
                      <button
                        type="button"
                        className={s.btn}
                        disabled={placingId === p.id}
                        onClick={(e) => {
                          e.stopPropagation()
                          setPlacingId(p.id ?? null)
                        }}
                      >
                        {placingId === p.id ? '…' : ru.objectMap.place}
                      </button>
                    )}
                    {placedOnMap && (
                      <Link
                        className={s.link}
                        to={`/o/${objectId}/p/${p.id}`}
                        onClick={(e) => e.stopPropagation()}
                      >
                        →
                      </Link>
                    )}
                  </div>
                )
              })}
            </div>
            <div className={s.sideFoot}>
              {ru.objectMap.placed}: {placed.length} · {ru.objectMap.unplaced}: {unplaced.length}
              <div className={s.hint}>{ru.objectMap.dragHint}</div>
            </div>
          </aside>
        )}
      </div>
    </div>
  )
}
