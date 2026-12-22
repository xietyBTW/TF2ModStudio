/*
 * Слои конструктора блеска прямо на шкале времени: слева имя слоя, справа
 * полоса, которую тянут мышью (середина - сдвиг, края - начало и конец).
 * Порядок строк - порядок слоёв: верхний ложится поверх
 */

import { t } from './i18n.js';
import { el, button, fillCss } from './sheen-ui.js';

//: Слой, который не светит сам, а режет слои под ним: метка в списке
const BLEND_BADGES = { mask: 'маска', cut: 'вырезает' };
const MIN_SPAN = 0.03;

/**
 * `pattern` - SheenPattern, `schema` - ответ sheenBuilderSchema. Колбэки:
 * `changed()` - правка узора, `select(i)` - выбрать слой, `refresh()` -
 * пересчитать превью, `onSeek(f)` - перемотка в долю прохода (false, пока
 * кадров нет), `onAdd()` - нажато «Добавить слой». `extra` - узлы в шапку списка
 */
export function createTimeline(pattern, schema, dlg, { changed, select, refresh, onSeek, onAdd, extra }) {
  const head = el('div', 'sheenb__layershead');
  head.append(el('h3', 'label', t('Слои')), ...extra);
  // Стоит там, где новый слой и появится
  const addBtn = button(t('+ Добавить слой'), 'sheenb__add');
  addBtn.addEventListener('click', onAdd);

  const ruler = el('div', 'sheenb__ruler');
  ruler.title = t('Щёлкните или тяните, чтобы перемотать');
  const rulerTrack = el('div', 'sheenb__rulertrack');
  ruler.append(rulerTrack);
  const lanes = el('div', 'sheenb__lanes');
  const playhead = el('div', 'sheenb__playhead');
  const box = el('section', 'sheenb__layers');
  box.append(head, ruler, addBtn, lanes);

  // Меню «⋯» строки слоя
  let openMenu = null;
  const closeMenu = () => { if (openMenu) openMenu.hidden = true; openMenu = null; };
  dlg.addEventListener('click', closeMenu);
  function rowMenu(i) {
    const wrap = el('div', 'sheenb__more');
    const more = button('⋯', 'textbtn sheenb__morebtn', t('Ещё'));
    more.setAttribute('aria-label', t('Ещё'));
    const menu = el('div', 'sheenb__menu');
    menu.hidden = true;
    const item = (label, fn, on = true) => {
      const b = button(label, 'sheenb__menuitem');
      b.disabled = !on;
      b.addEventListener('click', (e) => { e.stopPropagation(); closeMenu(); fn(); });
      menu.append(b);
    };
    item(pattern.solo === i ? t('Показывать все слои') : t('Только этот слой в превью'), () => {
      pattern.toggleSolo(i);
      render();
      refresh();
    });
    item(t('Выше'), () => { pattern.move(i, i - 1); changed(); }, i > 0);
    item(t('Ниже'), () => { pattern.move(i, i + 1); changed(); }, i < pattern.layers.length - 1);
    item(t('Копия'), () => { pattern.duplicate(i); changed(); }, !pattern.full);
    item(t('Удалить'), () => { pattern.remove(i); changed(); });
    more.addEventListener('click', (e) => {
      e.stopPropagation();
      const was = !menu.hidden;
      closeMenu();
      if (!was) {
        menu.hidden = false;
        openMenu = menu;
        // У нижних строк меню уходит под край прокручиваемой колонки
        menu.scrollIntoView({ block: 'nearest' });
      }
    });
    wrap.append(more, menu);
    return wrap;
  }

  let dragFrom = -1;
  /** Имя слоя: выбирает его, а за него строку переставляют */
  function nameCell(layer, i) {
    const b = button('', 'sheenb__lname');
    const swatch = el('span', 'sheenb__swatch');
    swatch.style.background = fillCss(layer);
    b.append(swatch, el('span', 'sheenb__ltext', pattern.layerName(i)));
    if (pattern.solo === i) b.append(el('span', 'sheenb__badge', t('соло')));
    if (BLEND_BADGES[layer.blend]) b.append(el('span', 'sheenb__badge', t(BLEND_BADGES[layer.blend])));
    b.title = t('Тяните, чтобы переставить');
    b.draggable = true;
    b.setAttribute('aria-pressed', i === pattern.selected);
    b.addEventListener('click', () => select(i));
    b.addEventListener('dragstart', (e) => {
      dragFrom = i;
      e.dataTransfer.effectAllowed = 'move';
      e.dataTransfer.setData('text/plain', '');
    });
    b.addEventListener('dragend', () => { dragFrom = -1; });
    return b;
  }

  /** Полоса слоя на шкале: середина - сдвиг, края - начало и конец */
  function spanCell(layer, i) {
    const track = el('div', 'sheenb__track');
    const bar = el('div', 'sheenb__span');
    bar.style.background = fillCss(layer);
    const place = () => {
      bar.style.left = `${layer.start * 100}%`;
      bar.style.width = `${(layer.end - layer.start) * 100}%`;
    };
    place();
    const drag = (mode) => (e) => {
      e.preventDefault();
      e.stopPropagation();
      const width = track.getBoundingClientRect().width;
      if (!width) return;
      const x0 = e.clientX;
      const { start: a0, end: b0 } = layer;
      let moved = false;
      const move = (ev) => {
        const d = (ev.clientX - x0) / width;
        // Щелчок с дрогнувшей рукой - выбор слоя, а не сдвиг
        if (!moved && Math.abs(ev.clientX - x0) < 3) return;
        moved = true;
        if (mode === 'l') layer.start = Math.min(b0 - MIN_SPAN, Math.max(0, a0 + d));
        else if (mode === 'r') layer.end = Math.max(a0 + MIN_SPAN, Math.min(1, b0 + d));
        else {
          layer.start = Math.min(1 - (b0 - a0), Math.max(0, a0 + d));
          layer.end = layer.start + (b0 - a0);
        }
        place();
        refresh();
      };
      // Строки перерисовываются только в конце жеста: раньше это отцепило
      // бы полосу, которую тянут
      const up = () => {
        window.removeEventListener('pointermove', move);
        window.removeEventListener('pointerup', up);
        window.removeEventListener('pointercancel', up);
        pattern.selected = i;
        if (moved) changed();
        else select(i);
        focusRow();
      };
      window.addEventListener('pointermove', move);
      window.addEventListener('pointerup', up);
      window.addEventListener('pointercancel', up);
    };
    bar.addEventListener('pointerdown', drag('m'));
    for (const side of ['l', 'r']) {
      const h = el('span', `sheenb__handle sheenb__handle--${side}`);
      h.addEventListener('pointerdown', drag(side));
      bar.append(h);
    }
    track.append(bar);
    return track;
  }

  function buildRow(layer, i) {
    const row = el('div', 'sheenb__lane' + (i === pattern.selected ? ' is-active' : '')
      + (layer.on ? '' : ' is-off') + (pattern.solo >= 0 && pattern.solo !== i ? ' is-muted' : ''));
    const eye = Object.assign(el('input'), { type: 'checkbox', checked: layer.on });
    eye.title = t('Показывать слой');
    eye.addEventListener('change', () => { layer.on = eye.checked; changed(); });
    row.append(nameCell(layer, i), spanCell(layer, i), eye, rowMenu(i));
    row.addEventListener('dragover', (e) => {
      if (dragFrom < 0) return;
      e.preventDefault();
      row.classList.add('is-target');
    });
    row.addEventListener('dragleave', () => row.classList.remove('is-target'));
    row.addEventListener('drop', (e) => {
      if (dragFrom < 0) return;
      e.preventDefault();
      row.classList.remove('is-target');
      if (dragFrom === i) return;
      pattern.move(dragFrom, i);
      dragFrom = -1;
      changed();
    });
    return row;
  }

  const focusRow = () => lanes.querySelector('.is-active .sheenb__lname')?.focus({ preventScroll: true });

  function render() {
    const focused = lanes.contains(document.activeElement);
    openMenu = null;
    addBtn.disabled = pattern.full;
    addBtn.title = pattern.full ? t(`В узоре не больше ${schema.max_layers} слоёв`) : '';
    lanes.replaceChildren(...pattern.layers.map(buildRow));
    if (pattern.layers.length) lanes.append(playhead);
    if (focused) focusRow();
  }

  function renderRuler() {
    rulerTrack.replaceChildren();
    const step = pattern.length > 5 ? 1 : 0.5;
    for (let s = 0; s <= pattern.length + 1e-6; s += step) {
      const whole = Math.abs(s - Math.round(s)) < 1e-6;
      const tick = el('span', 'sheenb__tick' + (whole ? ' is-major' : ''),
        whole && s < pattern.length - 0.2 ? t(`${Math.round(s)} с`) : '');
      tick.style.left = `${(s / pattern.length) * 100}%`;
      rulerTrack.append(tick);
    }
  }

  // Перемотка: щелчок или протяжка по шкале ставит время и паузу
  ruler.addEventListener('pointerdown', (e) => {
    const seek = (ev) => {
      const r = rulerTrack.getBoundingClientRect();
      return onSeek(Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width)));
    };
    if (!seek(e)) return;
    e.preventDefault();
    const up = () => {
      window.removeEventListener('pointermove', seek);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', seek);
    window.addEventListener('pointerup', up);
  });

  return {
    box,
    render,
    renderRuler,
    /** Справа открыт выбор нового слоя */
    markAdding(on) {
      addBtn.classList.toggle('is-active', on);
      addBtn.setAttribute('aria-expanded', on);
    },
    /** Образец и полоса выбранного слоя - по его цвету, без перерисовки строк */
    syncColour() {
      const row = lanes.children[pattern.selected];
      const css = pattern.current && fillCss(pattern.current);
      row?.querySelectorAll('.sheenb__swatch, .sheenb__span').forEach((x) => { x.style.background = css; });
    },
    /** Бегунок прохода: `pos` 0..1, меньше нуля - спрятать */
    showPlayhead(pos) {
      playhead.hidden = pos < 0;
      if (pos >= 0) playhead.style.setProperty('--at', pos);
    },
    dispose() { dlg.removeEventListener('click', closeMenu); },
  };
}
