/*
 * Плитки конструктора блеска: готовые узоры и виды нового слоя. Стоят на
 * месте настроек слоя, чтобы окно не прыгало
 */

import * as api from './api.js';
import { t } from './i18n.js';
import { el, button } from './sheen-ui.js';

const IMAGE_HINT = 'PNG, JPG, GIF';

/** Раздел с плитками. `items` - [{label, preset, text}]: preset - чья
 *  картинка, text - надпись, когда картинки нет */
function tilesBox(title, note, items, onPick) {
  const box = el('section', 'sheenb__presets');
  const tiles = el('div', 'sheenb__tiles');
  for (const item of items) {
    const b = button('', 'sheenf__tile');
    if (item.preset) b.dataset.preset = item.preset;
    b.append(el('span', 'sheenf__pic', item.text || ''), el('span', 'sheenf__name', item.label));
    b.addEventListener('click', () => onPick(item));
    tiles.append(b);
  }
  box.append(el('h3', 'sheenb__propstitle', title), el('p', 'sheenb__note', note), tiles);
  return box;
}

/** Готовые узоры и начало со своей картинки. `onPick(layers)` - выбран
 *  узор, `onImage()` - нажата «Своя картинка» */
export const createPresets = (schema, onPick, onImage) => tilesBox(
  t('Готовые узоры'), t('Заменит слои, отменить - Ctrl+Z.'),
  [...schema.presets.map((p) => ({ label: p.label, preset: p.id, layers: p.spec.layers })),
    { label: t('Своя картинка'), text: IMAGE_HINT }],
  (item) => (item.layers ? onPick(item.layers) : onImage()));

/** Виды слоёв. Картинка вида - у готового узора из одного такого слоя */
export const createLayerTypes = (schema, onPick) => tilesBox(
  t('Новый слой'), t('Ляжет поверх остальных.'),
  schema.types.map((type) => ({
    label: type.label,
    type: type.id,
    preset: schema.presets.find((p) => p.spec.layers.length === 1 && p.spec.layers[0].type === type.id)?.id,
    text: type.id === 'image' ? IMAGE_HINT : '',
  })),
  (item) => onPick(item.type));

/** Картинки плиток: без них остаются подписи */
export async function loadThumbs(...boxes) {
  const res = await api.sheenPresetThumbs().catch(() => ({}));
  for (const b of boxes.flatMap((box) => [...box.querySelectorAll('[data-preset]')])) {
    const src = res.thumbs?.[b.dataset.preset];
    if (src) b.firstChild.append(Object.assign(el('img'), { alt: '', src: api.fileUrl(src) }));
  }
}
