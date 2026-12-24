/*
 * Плитки конструктора блеска: готовые узоры и виды нового слоя.
 * Стоят на месте настроек слоя, чтобы окно не прыгало
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { still } from './motion.js';
import { matchTypos, wordsOf } from './typo-search.js';
import { el, button } from './sheen-ui.js';

const IMAGE_HINT = 'PNG, JPG, GIF';

export function tile(label, text = '') {
  const b = button('', 'sheenf__tile');
  b.append(el('span', 'sheenf__pic', text), el('span', 'sheenf__name', label));
  return b;
}

/** Картинка плитки: без неё остаётся подпись */
export function setPicture(node, src) {
  if (!src) return;
  const img = Object.assign(el('img'), { alt: '', src: api.fileUrl(src) });
  node.firstChild.replaceChildren(img);
  if (!still()) img.animate([{ opacity: 0 }, { opacity: 1 }], 200);
}

/** Раздел с плитками и поиском. `sections` - [{label, items}], item -
 *  {label, text, key} */
function tilesBox(title, note, sections, onPick) {
  const box = el('section', 'sheenb__presets');
  const find = Object.assign(el('input', 'input sheenb__find'), { type: 'search', placeholder: t('Поиск') });
  find.setAttribute('aria-label', t('Поиск'));
  const tiles = new Map();
  const parts = sections.map(({ label, items }) => {
    const grid = el('div', 'sheenb__tiles');
    for (const item of items) {
      const b = tile(item.label, item.text);
      b.addEventListener('click', () => onPick(item));
      tiles.set(item, b);
      grid.append(b);
    }
    const part = el('div', 'sheenb__part');
    part.append(...(label ? [el('h4', 'label', label)] : []), grid);
    return [part, items];
  });
  const all = sections.flatMap((s) => s.items);
  find.addEventListener('input', () => {
    const found = new Set(search(all, find.value, (x) => x.label));
    for (const [part, items] of parts) {
      for (const item of items) tiles.get(item).hidden = !found.has(item);
      part.hidden = !items.some((x) => found.has(x));
    }
  });
  box.append(el('h3', 'sheenb__propstitle', title), el('p', 'sheenb__note', note), find, ...parts.map(([p]) => p));
  return { box, tiles };
}

/** Записи, чья подпись подходит под запрос, точные раньше найденных с опечаткой */
export function search(items, query, labelOf) {
  const words = wordsOf(query);
  if (!words.length) return items;
  return items.map((x) => [x, matchTypos(labelOf(x).toLowerCase(), words)])
    .filter(([, typos]) => typos >= 0).sort((a, b) => a[1] - b[1]).map(([x]) => x);
}

/** Готовые узоры и начало со своей картинки. `onPick(spec)` - выбран узор,
 *  `onImage()` - нажата «Своя картинка» */
export function createPresets(schema, onPick, onImage) {
  const made = tilesBox(t('Готовые узоры'), t('Заменит слои, отменить - Ctrl+Z.'), [{ items: [
    ...schema.presets.map((p) => ({ label: p.label, id: p.id, spec: p.spec })),
    { label: t('Своя картинка'), text: IMAGE_HINT }] }],
  (item) => (item.spec ? onPick(item.spec) : onImage()));
  api.sheenPresetThumbs().then(({ thumbs = {} }) => {
    for (const [item, node] of made.tiles) setPicture(node, thumbs[item.id]);
  }).catch(() => {});
  return made.box;
}

/** Виды слоёв по разделам. Картинка вида - слой, каким он появится */
export function createLayerTypes(schema, onPick) {
  const item = (x) => ({ label: x.label, type: x, text: x.id === 'image' ? IMAGE_HINT : '' });
  const made = tilesBox(t('Новый слой'), t('Ляжет поверх остальных.'), schema.sections.map((s) => ({
    label: s.label, items: schema.types.filter((x) => x.section === s.id).map(item) })),
  (picked) => onPick(picked.type.id));
  const drawn = [...made.tiles].filter(([x]) => x.type.id !== 'image');
  api.sheenSpecThumbs(drawn.map(([x]) => ({ layers: [x.type.defaults] }))).then(({ thumbs = [] }) => {
    drawn.forEach(([, node], i) => setPicture(node, thumbs[i]));
  }).catch(() => {});
  return made.box;
}
