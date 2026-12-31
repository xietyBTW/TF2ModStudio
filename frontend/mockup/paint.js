/*
 * Краска из игры в превью шапки
 *
 * Две трети косметики красится по альфа-маске текстуры: что именно
 * закрасится у своей текстуры, автор иначе видит только в игре. Кнопка у
 * команд открывает банки игры, выбор красит и карточки, и модель - решает
 * Python (view_state), страница применяет ответ, как у команд.
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { applyView } from './preview.js';
import { still, staggerIn } from './motion.js';
import { loadPaints, paintCans, paintsNow } from './paint-cans.js';

const button = document.getElementById('paint');
const box = document.getElementById('paints');
//: Ключ выбранной банки - из ответа Python (см. syncPaint)
let chosen = '';
const byKey = (key) => paintsNow().find((p) => p.key === key) || null;

/** Точка цвета на кнопке: видно, что превью покрашено, не открывая список */
export function syncPaint(st) {
  const was = chosen;
  // У трети косметики материал краску не берёт: банка ничего бы не изменила
  button.disabled = !st.paintable;
  button.title = t(st.paintable ? 'Как выглядит с краской из игры' : 'Этот предмет в игре не красится');
  chosen = st.paintable ? st.paint || '' : '';
  const dot = button.querySelector('.paint__dot');
  // Краска выбрана до того, как список спросили (Python помнит её между
  // перезагрузками страницы): цвет точки узнаём и возвращаемся
  if (chosen && !paintsNow().length) {
    loadPaints().then(() => syncPaint(st));
    return;
  }
  const paint = byKey(chosen);
  dot.hidden = !chosen;
  if (paint) {
    dot.style.setProperty('--c', paint.red);
    dot.style.setProperty('--c2', paint.blu);
    // Краска сменилась - точка на кнопке подпрыгивает: превью перекрашено
    if (paint.key !== was && !still()) {
      dot.animate([{ transform: 'scale(.3)' }, { transform: 'scale(1.35)' }, { transform: 'none' }],
                  { duration: 460, easing: 'cubic-bezier(.2, .7, .2, 1)' });
    }
  }
  button.classList.toggle('is-active', Boolean(chosen));
}

function close() {
  if (box.matches(':popover-open')) box.hidePopover();
  document.removeEventListener('mousedown', onAway, true);
  document.removeEventListener('keydown', onKey, true);
}
const onAway = (e) => { if (!box.contains(e.target) && e.target !== button) close(); };
const onKey = (e) => { if (e.key === 'Escape') close(); };

async function pick(key) {
  close();
  applyView(await api.setPaint(key));
}

async function open() {
  if (box.matches(':popover-open')) { close(); return; }
  await loadPaints();
  const [none, grid] = paintCans(byKey(chosen), (p) => pick(p ? p.key : ''));
  box.replaceChildren(none, grid);
  box.showPopover();
  staggerIn(grid.children, Infinity);     // банки высыпаются лесенкой
  // Под кнопкой, правым краем к ней: кнопка у правого края экрана
  const at = button.getBoundingClientRect();
  const size = box.getBoundingClientRect();
  box.style.top = (at.bottom + 8) + 'px';
  box.style.left = Math.max(8, at.right - size.width) + 'px';
  document.addEventListener('mousedown', onAway, true);
  document.addEventListener('keydown', onKey, true);
}

button.addEventListener('click', open);
