/*
 * Цвет блеска в форме эффекта: один ряд вместо трёх полей
 *
 * У эффекта цвет разложен на `tint`, `dark` и `color_mode` (vmt_effects.py),
 * а человек выбирает одно: цвет, радугу, чёрный или цвет купленного блеска.
 * Здесь перевод между ними и вид блеска для превью. Без DOM: проверяется в Node
 */

import { toLinear } from './sheen-frames.js';

//: Узоры, которые красят их слои: свой (u + 8 hex) и многоцветный готовый
//: (sheen_library.painted)
const OWN_PATTERN = /^(u[0-9a-f]{8}$|c_)/;

/** 'game' - узор игры, 'own' - свой из конструктора, 'ready' - готовый */
export function patternKind(pattern) {
  if (!pattern || pattern === 'game') return 'game';
  return OWN_PATTERN.test(pattern) ? 'own' : 'ready';
}

/** Что можно выбрать у узора: свой красят его слои, чёрной маски игры нет */
export function colorModes(kind) {
  if (kind === 'own') return ['solid', 'bought'];
  return kind === 'ready' ? ['solid', 'rainbow', 'black', 'bought'] : ['solid', 'rainbow', 'bought'];
}

export function colorMode(values) {
  const kind = patternKind(values.pattern);
  if (values.tint === 'game') return 'bought';
  if (kind === 'ready' && values.dark === 'on') return 'black';
  return kind !== 'own' && values.color_mode === 'rainbow' ? 'rainbow' : 'solid';
}

export function setColorMode(values, mode) {
  values.tint = mode === 'bought' ? 'game' : 'own';
  values.dark = mode === 'black' ? 'on' : 'off';
  if (mode === 'solid' || mode === 'rainbow') values.color_mode = mode;
}

const rgb = (hex) => [1, 3, 5].map((i) => parseInt(String(hex).slice(i, i + 2), 16) / 255 || 0).map(toLinear);

/** Вид блеска для превью (blendSheen) в секунду `time`. `tint` - оттенок листа */
export function lookOf(values, tint, time) {
  const mode = colorMode(values);
  if (mode === 'bought') return {};
  const gain = Number(values.bright) || 1;
  if (mode === 'black') return { black: true, gain };
  if (patternKind(values.pattern) === 'own') return { tint, gain };
  if (mode === 'solid') return { tint: rgb(values.color), gain };
  const turn = time / (Number(values.speed) || 3);
  return { tint: [0, 1, 2].map((k) => 0.5 + 0.5 * Math.sin(2 * Math.PI * (turn + k / 3))), gain };
}
