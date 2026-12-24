/*
 * Слои конструктора блеска прямо на шкале времени: слева имя слоя, справа
 * полоса, которую тянут мышью (середина - сдвиг, края - начало и конец).
 * Порядок строк - порядок слоёв: верхний ложится поверх
 *
 * Края липнут к краям других слоёв, бегунку и ударам ритма, с Alt - нет
 */

import { t } from './i18n.js';
import { contextMenu } from './menu.js';
import { el, button, fillCss } from './sheen-ui.js';
import { MIN_SPAN, beatsOf, snapTo, tapTempo } from './sheen-tools.js';

//: Слой, который не светит сам, а режет слои под ним: метка в списке
const BLEND_BADGES = { mask: 'маска', cut: 'вырезает' };
//: Насколько близко к точке край прилипает, пиксели
const STICK = 7;
const BPM = [30, 300];

//: Ритм сетки, 0 - выключен. Живёт между показами окна
let bpm = 0;

/**
 * `pattern` - SheenPattern, `schema` - ответ sheenBuilderSchema. Колбэки:
 * `changed()` - правка узора, `select(i)` - выбрать слой, `refresh()` -
 * пересчитать превью, `onSeek(f)` - перемотка в долю прохода (false, пока
 * кадров нет), `onLoop(range)` - крутить отрезок (null - весь проход),
 * `onAdd()` - нажато «Добавить слой», `playhead()` - где проход сейчас,
 * `layerMenu(i)` - пункты меню слоя с `run`. `extra` - узлы в шапку списка
 */
export function createTimeline(pattern, schema, hooks) {
  const { changed, select, refresh, onSeek, onLoop, onAdd, extra } = hooks;
  const head = el('div', 'sheenb__layershead');
  head.append(el('h3', 'label', t('Слои')), ...extra);
  // Стоит там, где новый слой и появится
  const addBtn = button(t('+ Добавить слой'), 'sheenb__add');
  addBtn.addEventListener('click', onAdd);

  const ruler = el('div', 'sheenb__ruler');
  ruler.title = t('Тяните - перемотка, с Shift - крутить отрезок, двойной щелчок - снова весь проход');
  const rulerTrack = el('div', 'sheenb__rulertrack');
  const loopBar = el('div', 'sheenb__loop');
  loopBar.hidden = true;
  ruler.append(beatBox(), rulerTrack);
  const lanes = el('div', 'sheenb__lanes');
  const playhead = el('div', 'sheenb__playhead');
  const box = el('section', 'sheenb__layers');
  box.append(head, ruler, addBtn, lanes);

  /** Меню слоя: кнопка «⋯» или правая кнопка по строке */
  async function openMenu(e, i) {
    const items = hooks.layerMenu(i);
    const picked = await contextMenu(e, items.map((item, n) => item && { ...item, value: n }));
    if (picked !== null) items[picked].run();
  }

  /** Ритм: число ударов в минуту и «Тап». Сетка - на шкале и на дорожках */
  function beatBox() {
    const input = Object.assign(el('input', 'input input--num sheenb__bpm'),
      { type: 'number', min: 0, max: BPM[1], step: 1, placeholder: '-' });
    input.title = t('Удары в минуту: сетка, к которой липнут слои. Пусто - без сетки');
    input.setAttribute('aria-label', t('Ритм'));
    const show = () => { input.value = bpm || ''; };
    const set = (v) => {
      bpm = v ? Math.min(BPM[1], Math.max(BPM[0], Math.round(v))) : 0;
      show();
      renderRuler();
    };
    input.addEventListener('change', () => set(Number(input.value) || 0));
    const tap = button(t('Тап'), 'textbtn textbtn--sm', t('Щёлкайте в такт музыке'));
    let taps = [];
    tap.addEventListener('click', () => {
      taps = [...taps.slice(-7), performance.now()];
      const found = tapTempo(taps);
      if (found) set(found);
    });
    show();
    const wrap = el('div', 'sheenb__beat');
    wrap.append(el('span', 'sheenb__lbl', t('Ритм')), input, tap);
    // Щелчок по полю - не перемотка
    wrap.addEventListener('pointerdown', (e) => e.stopPropagation());
    return wrap;
  }

  /** К чему липнут края слоя `i` */
  const magnets = (i) => [0, 1, hooks.playhead(), ...beatsOf(bpm, pattern.length),
    ...pattern.layers.flatMap((l, j) => (j === i ? [] : [l.start, l.end]))];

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
      const points = magnets(i);
      let moved = false;
      const move = (ev) => {
        const d = (ev.clientX - x0) / width;
        const stick = (v) => (ev.altKey ? v : snapTo(v, points, STICK / width));
        // Щелчок с дрогнувшей рукой - выбор слоя, а не сдвиг
        if (!moved && Math.abs(ev.clientX - x0) < 3) return;
        moved = true;
        if (mode === 'l') layer.start = Math.min(b0 - MIN_SPAN, Math.max(0, stick(a0 + d)));
        else if (mode === 'r') layer.end = Math.max(a0 + MIN_SPAN, Math.min(1, stick(b0 + d)));
        else {
          // Липнет тот край, что ближе к своей точке
          const [left, right] = [stick(a0 + d) - a0, stick(b0 + d) - b0];
          const by = Math.abs(left - d) >= Math.abs(right - d) && right !== d ? right : left;
          layer.start = Math.min(1 - (b0 - a0), Math.max(0, a0 + by));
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
    const more = button('⋯', 'textbtn sheenb__morebtn', t('Ещё'));
    more.setAttribute('aria-label', t('Ещё'));
    more.addEventListener('click', (e) => openMenu(e, i));
    row.addEventListener('contextmenu', (e) => { select(i); openMenu(e, i); });
    row.append(nameCell(layer, i), spanCell(layer, i), eye, more);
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
    rulerTrack.append(loopBar);
    // Удары - линиями фона, один на все дорожки
    lanes.style.setProperty('--beat', bpm ? `${100 * 60 / bpm / pattern.length}%` : '0');
    lanes.classList.toggle('has-beat', bpm > 0);
  }

  function setLoop(range) {
    loopBar.hidden = !range;
    if (range) {
      loopBar.style.left = `${range[0] * 100}%`;
      loopBar.style.width = `${(range[1] - range[0]) * 100}%`;
    }
    onLoop(range);
  }

  // Перемотка: щелчок или протяжка по шкале ставит время и паузу, с Shift
  // протяжка отмечает отрезок, который крутится по кругу
  ruler.addEventListener('pointerdown', (e) => {
    const at = (ev) => {
      const r = rulerTrack.getBoundingClientRect();
      return Math.min(1, Math.max(0, (ev.clientX - r.left) / r.width));
    };
    const from = at(e);
    const move = e.shiftKey
      ? (ev) => {
        const [a, b] = [from, at(ev)].map((v) => snapTo(v, beatsOf(bpm, pattern.length), 0.015)).sort((x, y) => x - y);
        if (b - a >= MIN_SPAN) setLoop([a, b]);
      }
      : (ev) => onSeek(at(ev));
    if (!e.shiftKey && !move(e)) return;
    e.preventDefault();
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  });
  ruler.addEventListener('dblclick', () => setLoop(null));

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
    dropLoop() { setLoop(null); },
    focusRow,
  };
}
