/*
 * Узор конструктора блеска: слои, длина и качество, правки и история
 * (Ctrl+Z / Ctrl+Y). Без DOM: окно (sheen-builder.js) зовёт методы и само
 * решает, что перерисовать. Проверяется в Node
 */

const HISTORY_MAX = 80;
//: Пауза после правки, прежде чем она встанет в историю: протяжка ползунка -
//: один шаг отмены, а не сотня
const COMMIT_DELAY = 350;
//: Откуда начать ещё один слой того же вида: ровно поверх прежнего его не видно
const STARTS = [0, 0.2, 0.4, 0.6, 0.1, 0.3, 0.5, 0.7];
//: Чем задан цвет слоя (sheen_builder._COMMON)
const COLOUR_KEYS = ['fill', 'color', 'stops', 'gangle'];
const cuts = (layer) => layer.blend === 'mask' || layer.blend === 'cut';

/** Поля слоя для картинки. Гифка идёт весь проход: бегущая полоса открывала
 *  бы её кусками */
export const pictureFields = (image) => (
  /\.gif$/i.test(image) ? { image, mode: 'still', end: 1 } : { image });

export class SheenPattern {
  /**
   * `schema` - ответ sheenBuilderSchema, `fields` - id, name, layers, length,
   * quality. layers[0] - верхний слой. selected - выбранный, solo - «только
   * этот в превью» (-1 - все), needs - какие гаммы просят слои, moving - где
   * картинка живая (оба приходят с кадрами от Python)
   */
  constructor(schema, fields) {
    this.types = Object.fromEntries(schema.types.map((x) => [x.id, x]));
    this.maxLayers = schema.max_layers;
    Object.assign(this, { selected: 0, solo: -1, needs: [], moving: [] }, fields);
    this.onHistory = () => {};
    this._history = [this._snap()];
    this._at = 0;
    this._timer = null;
    this._saved = this.name + this._snap();
  }

  _snap() {
    return JSON.stringify({ layers: this.layers, length: this.length, quality: this.quality });
  }

  get full() { return this.layers.length >= this.maxLayers; }
  get current() { return this.layers[this.selected]; }
  get canUndo() { return this._at > 0; }
  get canRedo() { return this._at < this._history.length - 1; }
  /** Есть правки, которых нет в сохранённом узоре */
  get dirty() { return this.name + this._snap() !== this._saved; }

  /** Имя слоя в списке: у второго такого же - номер. Счёт снизу: новый слой
   *  встаёт наверх и не должен забирать имя у прежнего */
  layerName(i) {
    const layer = this.layers[i];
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

  usePreset(layers) {
    this.layers = structuredClone(layers);
    this.selected = 0;
    this.solo = -1;
  }

  toggleSolo(i) {
    this.solo = this.solo === i ? -1 : i;
  }

  /** Не уживётся ли цвет выбранного слоя с другими: в игре у узора одна
   *  гамма, `cold` - цвет из тёмной */
  clashes(cold) {
    const other = cold ? 'warm' : 'cold';
    return this.needs.length === this.layers.length
      && this.needs.some((n, i) => i !== this.selected && n.includes(other));
  }

  /** Слои для превью: «только этот слой» в узор не уходит */
  previewLayers() {
    // Маску в одиночку показываем как обычный слой: под ней всё равно
    // ничего нет
    return this.solo >= 0
      ? this.layers.map((l, i) => ({ ...l, on: i === this.solo, blend: 'max' }))
      : this.layers;
  }

  /** Узор, как его сохраняет и считает Python */
  spec() {
    return { layers: this.layers, quality: this.quality };
  }
}
