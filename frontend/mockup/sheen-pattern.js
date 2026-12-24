/*
 * Узор конструктора блеска: слои, длина и качество, правки и история
 * (Ctrl+Z / Ctrl+Y). Без DOM: окно (sheen-builder.js) зовёт методы и само
 * решает, что перерисовать. Проверяется в Node
 */

import { COLOUR_KEYS, MIN_SPAN, cuts } from './sheen-tools.js';

const HISTORY_MAX = 80;
//: Пауза после правки, прежде чем она встанет в историю: протяжка ползунка -
//: один шаг отмены, а не сотня
const COMMIT_DELAY = 350;
//: Откуда начать ещё один слой того же вида: ровно поверх прежнего его не видно
const STARTS = [0, 0.2, 0.4, 0.6, 0.1, 0.3, 0.5, 0.7];

/** Поля слоя для картинки. Гифка идёт весь проход: бегущая полоса открывала
 *  бы её кусками */
export const pictureFields = (image) => (
  /\.gif$/i.test(image) ? { image, mode: 'still', end: 1 } : { image });

export class SheenPattern {
  /**
   * `schema` - ответ sheenBuilderSchema, `fields` - id, name, layers, length,
   * quality, finish. layers[0] - верхний слой. selected - выбранный, solo -
   * «только этот в превью» (-1 - все), was - показать узор до правок,
   * moving - где картинка живая (приходит с кадрами от Python)
   */
  constructor(schema, fields) {
    this.types = Object.fromEntries(schema.types.map((x) => [x.id, x]));
    this.maxLayers = schema.max_layers;
    this.plainFinish = Object.fromEntries((schema.finish || []).map((f) => [f.key, f.default]));
    this.onHistory = () => {};
    this._timer = null;
    this.open(fields);
  }

  /** Другой узор в том же окне: история начинается заново. `saved` - он уже
   *  лежит в списке таким, какой есть */
  open(fields, saved = true) {
    clearTimeout(this._timer);
    Object.assign(this, { selected: 0, solo: -1, was: false, moving: [], sizes: [] }, fields);
    this.finish = { ...this.plainFinish, ...fields.finish };
    this._history = [this._snap()];
    this._at = 0;
    this._first = this._history[0];
    this._saved = saved ? this.shot() : '';
    this.onHistory();
  }

  /** Имя и содержимое на сейчас: с ними сравнивают сохранённое */
  shot() { return this.name + this._snap(); }

  /** Сохранён под этим id таким, каким был в `shot` */
  markSaved(id, shot) {
    this.id = id;
    this._saved = shot;
  }

  /** Имя сменили в списке: это не правка узора */
  rename(name) {
    const clean = !this.dirty;
    this.name = name;
    if (clean) this._saved = this.shot();
    this.onHistory();
  }

  /** Из списка его удалили: сохранение заведёт новый */
  detach() { this.id = ''; this._saved = ''; }

  _snap() {
    return JSON.stringify({ layers: this.layers, length: this.length, quality: this.quality,
                            finish: this.finish });
  }

  get full() { return this.layers.length >= this.maxLayers; }
  get current() { return this.layers[this.selected]; }
  get canUndo() { return this._at > 0; }
  get canRedo() { return this._at < this._history.length - 1; }
  /** Есть правки, которых нет в сохранённом узоре */
  get dirty() { return this.shot() !== this._saved; }

  /** Имя слоя в списке: у второго такого же - номер. Счёт снизу: новый слой
   *  встаёт наверх и не должен забирать имя у прежнего */
  layerName(i) {
    const layer = this.layers[i];
    if (layer.label) return layer.label;
    const same = this.layers.slice(i).filter((x) => x.type === layer.type).length;
    const label = this.types[layer.type].label;
    return same > 1 ? `${label} ${same}` : label;
  }

  // История
  /** Правку - в историю сразу */
  flush() {
    clearTimeout(this._timer);
    const snap = this._snap();
    if (snap === this._history[this._at]) return;
    this._history.splice(this._at + 1);
    this._history.push(snap);
    if (this._history.length > HISTORY_MAX) this._history.shift();
    this._at = this._history.length - 1;
    this.onHistory();
  }

  /** Правку - в историю, когда правки затихнут */
  commit() {
    clearTimeout(this._timer);
    this._timer = setTimeout(() => this.flush(), COMMIT_DELAY);
  }

  /** Шаг по истории (-1 - отменить, 1 - вернуть). Отдаёт, сдвинулся ли узор */
  travel(d) {
    // Правка, что ещё ждёт записи, сначала встаёт в историю: иначе
    // Ctrl+Z сразу после неё терял бы её без возврата
    this.flush();
    const j = this._at + d;
    if (j < 0 || j >= this._history.length) return false;
    this._at = j;
    Object.assign(this, JSON.parse(this._history[this._at]));
    this.selected = Math.min(Math.max(0, this.selected), this.layers.length - 1);
    this.solo = -1;
    return true;
  }

  dispose() { clearTimeout(this._timer); }

  // Правки слоёв
  /** Новый слой наверх: маска и вырезание действуют только на слои под собой.
   *  Цвет берёт у выбранного: белый в тёмном узоре игра не покажет.
   *  `image` - файл слоя «Картинка» */
  add(type, image = '') {
    const layer = structuredClone(this.types[type].defaults);
    const like = [this.current, ...this.layers].find((l) => l && !cuts(l) && l.fill !== 'image');
    if (like) for (const key of COLOUR_KEYS) layer[key] = structuredClone(like[key]);
    const same = this.layers.filter((l) => l.type === type);
    layer.start = STARTS.find((at) => same.every((l) => Math.abs(l.start - at) > 0.04)) ?? 0;
    if (layer.start) layer.end = 1;
    if ('seed' in layer) layer.seed += same.length;
    if (image) Object.assign(layer, pictureFields(image));
    this.layers.unshift(layer);
    this.selected = 0;
    this.solo = -1;
  }

  duplicate(i) {
    this.layers.splice(i, 0, structuredClone(this.layers[i]));
    this.selected = i;
    this.solo = -1;
  }

  remove(i) {
    this.layers.splice(i, 1);
    if (this.selected > i) this.selected -= 1;
    this.selected = Math.min(this.selected, this.layers.length - 1);
    if (this.solo === i) this.solo = -1;
    else if (this.solo > i) this.solo -= 1;
  }

  move(from, to) {
    const [moved] = this.layers.splice(from, 1);
    this.layers.splice(to, 0, moved);
    this.selected = to;
    this.solo = -1;
  }

  /** Готовый узор вместо слоёв. Имя, длина и качество остаются */
  usePreset({ layers, finish }) {
    this.finish = { ...this.plainFinish, ...finish };
    this.setLayers(structuredClone(layers), 0);
  }

  /** Слои после правки всего узора сразу (sheen-tools.js) */
  setLayers(layers, selected = this.selected) {
    this.layers = layers;
    this.selected = Math.min(Math.max(0, selected), layers.length - 1);
    this.solo = -1;
  }

  /** Чужие слои поверх: из буфера или другого узора. Отдаёт, сколько встало */
  paste(layers) {
    const fits = structuredClone(layers.slice(0, this.maxLayers - this.layers.length));
    this.layers.unshift(...fits);
    if (fits.length) { this.selected = 0; this.solo = -1; }
    return fits.length;
  }

  /** Начало или конец выбранного слоя в долю прохода `at` */
  setEdge(side, at) {
    const layer = this.current;
    if (!layer) return;
    if (side === 'start') {
      layer.start = Math.min(at, 1 - MIN_SPAN);
      layer.end = Math.max(layer.end, layer.start + MIN_SPAN);
    } else {
      layer.end = Math.max(at, MIN_SPAN);
      layer.start = Math.min(layer.start, layer.end - MIN_SPAN);
    }
  }

  toggleSolo(i) {
    this.solo = this.solo === i ? -1 : i;
  }

  /** Слои для превью: «только этот слой» в узор не уходит */
  previewLayers() {
    // Маску в одиночку показываем как обычный слой: под ней всё равно
    // ничего нет
    return this.solo >= 0
      ? this.layers.map((l, i) => ({ ...l, on: i === this.solo, blend: 'max' }))
      : this.layers;
  }

  /** Что считать для превью: {spec, length}. «Было» - узор, каким его открыли */
  preview(quality) {
    if (this.was) {
      const { layers, finish, length } = JSON.parse(this._first);
      return { spec: { layers, finish, quality }, length };
    }
    return { spec: { layers: this.previewLayers(), finish: this.finish, quality }, length: this.length };
  }

  /** Узор, как его сохраняет и считает Python */
  spec() {
    return { layers: this.layers, quality: this.quality, finish: this.finish };
  }
}
