/*
 * Настройки выбранного слоя в конструкторе блеска: цвет, главные поля и
 * свёрнутые «Ещё настройки». Какие поля главные - решает Python
 * (sheen_builder.MAIN_FIELDS)
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { chooseFile, paintTrack } from './util.js';
import { tagRow } from './effect-fields.js';
import { el, button, angleDial } from './sheen-ui.js';
import { colourRows } from './sheen-color.js';
import { pictureFields } from './sheen-pattern.js';

//: Только то, что читает сборка (Pillow): SVG и HEIC она не откроет
export const IMAGE_TYPES = '.png,.jpg,.jpeg,.gif,.bmp,.webp,.tga';
//: Такому слою цвет не нужен: он только режет слои под собой
const SHAPE_ONLY = new Set(['mask', 'cut']);
//: Поля, от которых при этих значениях ничего не меняется, спрятаны
const USED = {
  spacing: (l) => l.count > 1,
  trail: (l) => l.count > 1,
  waves: (l) => l.wave > 0,
  bounce: (l) => l.repeat > 1,
  angle: (l) => l.type !== 'image' || l.mode === 'reveal',
  width: (l) => l.type !== 'image' || l.mode === 'reveal',
  play: (l, moving) => moving,
  // Одна строка на обе: ширину и высоту меняет рамка на превью
  wide: (l) => l.wide !== 1 || l.tall !== 1,
  tall: () => false,
};

//: Раскрыты ли «Ещё настройки» - между слоями и показами окна
let moreOpen = false;

function row(label, ...nodes) {
  const box = el('div', 'sheenb__row');
  const ctl = el('div', 'sheenb__rowctl');
  ctl.append(...nodes);
  box.append(el('span', 'sheenb__lbl', label), ctl);
  return box;
}

/** Колбэки: `changed({list})` - правка слоя (list - перерисовать строки),
 *  `syncColour()` - обновить цвет выбранного слоя в списке, `say` - ошибка */
export function createProps(pattern, schema, { changed, syncColour, say }) {
  const box = el('section', 'sheenb__props');
  let mark = () => {};

  function render() {
    const layer = pattern.current;
    mark = () => {};
    if (!layer) { box.replaceChildren(); return; }
    const type = pattern.types[layer.type];
    const built = [];
    const sync = () => built.forEach(([f, node]) => { 
      node.hidden = Boolean(USED[f.key]) && !USED[f.key](layer, pattern.moving[pattern.selected]);
    });
    const edited = () => { sync(); changed(); };
    const add = (f) => {
      const node = fieldRow(layer, f, edited);
      built.push([f, node]);
      return node;
    };
    const common = (key) => add(schema.common.find((f) => f.key === key));

    let colour = [];
    let markColour = () => {};
    if (!SHAPE_ONLY.has(layer.blend)) {
      const made = colourRows(pattern, schema, row, {
        changed: () => { syncColour(); changed(); },
        redraw: () => { render(); syncColour(); changed(); },
      });
      colour = made.rows;
      markColour = made.mark;
    }
    const main = type.main.map((key) => add(type.fields.find((f) => f.key === key)));
    const rest = type.fields.filter((f) => !type.main.includes(f.key)).map(add);

    const more = el('details', 'sheenb__tuning');
    more.open = moreOpen;
    more.addEventListener('toggle', () => { moreOpen = more.open; });
    more.append(el('summary', 'label', t('Ещё настройки')), ...rest, common('blend'),
      timeRow(layer), common('fade'), common('repeat'), common('bounce'));
    box.replaceChildren(el('h3', 'sheenb__propstitle', pattern.layerName(pattern.selected)),
      ...colour, common('power'), ...main, more);
    // Пришли кадры: по ним видно, какие цвета уживутся и живая ли картинка
    mark = () => { markColour(); sync(); };
    mark();
  }

  /** Начало и конец слоя в секундах - числами, точнее, чем мышью */
  function timeRow(layer) {
    const num = (key) => {
      const input = Object.assign(el('input', 'input input--num sheenb__num'),
        { type: 'number', min: 0, max: pattern.length, step: 0.1 });
      input.value = (layer[key] * pattern.length).toFixed(1);
      input.addEventListener('change', () => {
        const v = Math.min(1, Math.max(0, Number(input.value) / pattern.length));
        if (key === 'start') {
          layer.start = Math.min(v, 0.97);
          if (layer.end - layer.start < 0.03) layer.end = layer.start + 0.03;
        } else {
          layer.end = Math.max(v, 0.03);
          if (layer.end - layer.start < 0.03) layer.start = layer.end - 0.03;
        }
        changed({ list: true });
      });
      return input;
    };
    return row(t('С и до'), num('start'), el('span', 'sheenb__unit', '-'), num('end'),
      el('span', 'sheenb__unit', t('с')));
  }

  function fieldRow(layer, f, edited) {
    // Единица из подписи («Наклон, °») - после числа, как в частицах
    const [, short, unit] = /^(.*?)(?:, (\S{1,3}))?$/.exec(f.label);
    if (f.view === 'angle') {
      return row(f.label, angleDial(layer[f.key], (a) => { layer[f.key] = a; edited(); }));
    }
    if (f.view === 'choice') {
      return row(f.label, ...tagRow(f.choices, () => layer[f.key], (v) => {
        layer[f.key] = v;
        // Смешивание меняет и цвет, и метку слоя в списке
        if (f.key === 'blend') changed({ list: true });
        else edited();
      }).tags);
    }
    if (f.view === 'seed') {
      const again = button(t('Перемешать'), 'tag');
      again.addEventListener('click', () => { layer[f.key] = Math.floor(Math.random() * 10000); edited(); });
      return row(f.label, again);
    }
    if (f.view === 'free') {
      const back = button(t('Вернуть как у картинки'), 'tag');
      back.addEventListener('click', () => { layer.wide = layer.tall = 1; edited(); });
      return row(f.label, back);
    }
    if (f.view === 'image') return imageRow(layer, f);
    return row(short, ...rangeNodes(layer, f, edited), ...(unit ? [el('span', 'sheenb__unit', unit)] : []));
  }

  function rangeNodes(layer, f, edited) {
    const input = Object.assign(el('input', 'slider'),
      { type: 'range', min: f.min, max: f.max, step: f.step, value: layer[f.key] });
    input.setAttribute('aria-label', f.label);
    const out = Object.assign(el('input', 'input input--num sheenb__num'),
      { type: 'number', min: f.min, max: f.max, step: f.step });
    out.setAttribute('aria-label', f.label);
    const digits = f.step >= 1 ? 0 : (f.step >= 0.1 ? 1 : 2);
    const show = () => { out.value = Number(layer[f.key]).toFixed(digits); };
    input.addEventListener('input', () => { layer[f.key] = Number(input.value); show(); edited(); });
    out.addEventListener('change', () => {
      layer[f.key] = Math.min(f.max, Math.max(f.min, Number(out.value) || 0));
      input.value = layer[f.key];
      paintTrack(input);
      show();
      edited();
    });
    show();
    paintTrack(input);
    return [input, out];
  }

  function imageRow(layer, f) {
    const thumb = el('img', 'sheenb__thumb');
    thumb.alt = '';
    thumb.hidden = !layer.image;
    if (layer.image) thumb.src = api.fileUrl(layer.image, true);
    thumb.addEventListener('error', () => { thumb.hidden = true; });
    const pick = button(layer.image ? t('Заменить') : t('Выбрать'), 'tag');
    pick.addEventListener('click', async () => {
      const file = await chooseFile(IMAGE_TYPES);
      if (!file) return;
      try {
        const image = await api.upload(file);
        // Гифку сменили гифкой: как она появляется, уже выбрано
        Object.assign(layer, pattern.moving[pattern.selected] ? { image } : pictureFields(image));
      } catch (err) { say(err.message); return; }
      changed({ list: true });
    });
    const line = row(f.label, thumb, pick);
    line.title = t('Светлое и непрозрачное проявляется блеском, чёрное и прозрачное - нет.');
    return line;
  }

  return { box, render, mark: () => mark() };
}
