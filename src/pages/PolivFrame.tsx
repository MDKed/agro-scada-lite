import { ru } from '@/i18n/ru'
import s from './poliv.module.css'

/*
 * Вкладка «Карта» (D-49, решение владельца): встроенный офлайн-редактор
 * полива «Золотая Балка» (public/poliv/index_single.html) вместо уличной
 * карты OSM. Модуль самодостаточен (Leaflet, чертёж и стартовые посты
 * Agro-SCADA внутри); приложение открывает его в iframe на всю высоту
 * контейнера.
 */
export function PolivFrame() {
  const src = `${import.meta.env.BASE_URL}poliv/index_single.html`
  return (
    <div className={s.frameWrap}>
      <iframe className={s.frame} src={src} title={ru.objectPage.viewMap} />
    </div>
  )
}
