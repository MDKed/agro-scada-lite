import { ru } from '@/i18n/ru'
import s from './poliv.module.css'

/*
 * Вкладка «Карта» (D-49, решение владельца): встроенный офлайн-редактор
 * полива «Золотая Балка» (public/poliv/index_single.html) вместо уличной
 * карты OSM. Модуль самодостаточен (Leaflet, чертёж и стартовые посты
 * Agro-SCADA внутри); приложение открывает его в iframe на всю высоту
 * контейнера. Кнопка «В окне» (D-50) открывает тот же модуль в отдельном
 * окне браузера — редактору нужна большая площадь, чем встроенная карточка.
 */
export function PolivFrame() {
  const src = `${import.meta.env.BASE_URL}poliv/index_single.html`
  return (
    <div>
      <div className={s.bar}>
        <button
          type="button"
          className={s.windowBtn}
          onClick={() => {
            window.open(src, 'poliv', 'width=1200,height=850')
          }}
        >
          ⧉ {ru.objectPage.openInWindow}
        </button>
      </div>
      <div className={s.frameWrap}>
        <iframe className={s.frame} src={src} title={ru.objectPage.viewMap} />
      </div>
    </div>
  )
}
