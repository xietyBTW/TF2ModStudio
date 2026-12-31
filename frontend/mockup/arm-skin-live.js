/*
 * Кожа рук в кадре, пока открыта её панель
 *
 * Складывает её вьювер (viewer_skin_live.js), Python только даёт, из чего: саму
 * кожу, слои и эскизы. Поэтому правка видна сразу, а картинку материала Python
 * рисует один раз, когда панель закроют
 */

import * as api from './api.js';
import { withViewer } from './stage.js';

export const LAYERS = ['alive', 'veins', 'bruises', 'scars', 'hair', 'dirt', 'blood'];

let kit = null;             // ответ arm_skin_kit, `seed` - для какого узора
let sent = '';              // чьи места уже у вьювера
let pens = null;            // ответ arm_skin_pens для рук в кадре, пустой - ещё готовится
let wanted = null;          // { skin, team, chosen, pick, pen, periodOf }
let open = false;
let turn = 0;
let asked = null;           // для какого узора набор уже просят
let room = null;            // ответ arm_skin_room для игровых рук в кадре
let onWait = () => {};
let onHands = () => {};
//: Такого адреса нет: сложенная кожа уйдёт вместе с руками, на которых лежит
const WITH_HANDS = ['?'];
const files = new Map();    // чего просили: имя -> адрес, пустой - ещё готовится

/** На коже что-то есть */
export const isDrawn = (skin) => Boolean(skin.row || skin.tattoos.length || skin.strokes.length || Object.keys(skin.layers).length);
const seedOf = (skin) => (skin.row ? skin.seed : -1);

/** Складывает ли кожу вьювер. Нет - картинку на каждую правку рисует Python */
export const isLive = () => open && !(kit && kit.covered);

/** `wait` узнаёт, что показ ждёт Python, `hands` - что руки в кадре другие */
export const bindLive = (wait, hands) => { onWait = wait; onHands = hands; };

/** Своя кожа в кадре. Пока на ней ничего нет, руки там игровые */
export const isDressed = () => Boolean(kit);

/** Где у рук в кадре видно кожу, см. arm-skin-room.js */
export const roomNow = () => kit?.room;

/** То же и для игровых рук: первый раз Python собирает свои, это секунды, и просят их
 *  заранее. null - не вышло, и наколка встанет на обычное место */
export async function findRoom() {
  if (kit) return kit.room;
  room ??= api.armSkinRoom().catch(() => { room = null; return null; });
  return room;
}

/** Вьювер загрузился заново и ничего не помнит */
export function forgetLive() { sent = ''; kit = asked = room = null; }

/** Показать кожу такой. `renew` - руки или картинка на них могли смениться */
export function showLive(next, renew = false) {
  open = true;
  wanted = next;
  const seed = seedOf(next.skin);
  const known = asked ?? kit?.seed;
  if (renew || known === undefined || (seed >= 0 && known !== seed)) load(seed);
  push();
}

/** Панель закрыта: сложенная кожа уходит, когда готова картинка. Вернёт состояние
 *  предмета, если в кадр едут другие руки */
export async function closeLive() {
  if (!open) return null;
  open = false;
  turn += 1;
  asked = null;
  if (wanted) { wanted = { ...wanted, pick: false, pen: null }; push(); }
  const { painting, view } = await api.armSkinPaint();
  if (!painting) paintedLive(view ? WITH_HANDS : []);
  return view;
}

/** Python дорисовал кожу в `paths` */
export function paintedLive(paths) {
  if (open) return;
  withViewer((w) => w.dropSkinLook && w.dropSkinLook(paths));
}

async function load(seed) {
  const mine = ++turn;
  asked = seed;
  const res = await api.armSkinKit(seed, sent);
  if (mine !== turn) return;
  asked = null;
  // Рук в кадре ещё нет: о них скажет событие, и набор попросят снова
  if (res.error) { kit = null; push(); return; }
  kit = { ...res, seed };
  if (res.uv) {
    sent = res.key;
    files.clear();
    pens = null;
    withViewer((w) => w.setSkinKit && w.setSkinKit(res));
  }
  if (kit.covered) api.armSkinPaint();
  push();
  onHands();
}

/** Адрес файла, который готовит Python. Пока его нет - '' */
function fileOf(name, ask) {
  if (!files.has(name)) {
    files.set(name, '');
    ask().then(({ path }) => {
      if (path) { files.set(name, api.fileUrl(path)); push(); }
      // Руки как раз собираются заново: о них скажет событие, и файл попросят ещё раз
      else files.delete(name);
    });
  }
  return files.get(name);
}

/** Картинка слоя. `next` - на сколько расстановок дальше той, что на руке */
function layerUrl(skin, name, next = 0) {
  const order = (skin.shuffle[name] || 0) + next;
  return fileOf(`${name} ${order}`, () => api.armSkinLayer(name, order));
}

/** Слой понадобится: первый раз он считается секунду и больше */
export function warmLayers(names) {
  if (kit && wanted) names.forEach((name) => layerUrl(wanted.skin, name));
}

/** «Другой вариант» жмут подряд */
export function warmNext(name) {
  if (kit && wanted?.skin.layers[name]) layerUrl(wanted.skin, name, 1);
}

/** То же для кисти: шум кожи и перья. null - ещё готовится */
export function warmPens() {
  if (!kit) return null;
  if (!pens) {
    const mine = pens = {};
    api.armSkinPens().then((res) => {
      if (pens !== mine) return;
      pens = res.grain ? { ...res, grain: res.grain.map(api.fileUrl) } : null;
      if (pens) push();
    });
  }
  return pens.grain ? pens : null;
}

function push() {
  if (!wanted) return;
  const { skin, team, chosen, pick, pen, periodOf } = wanted;
  onWait(open && (Boolean(kit) || isDrawn(skin)));
  if (!kit || (skin.row && kit.seed !== skin.seed)) return;
  // Кисть не ждёт, пока догрузятся слои
  withViewer((w) => w.setSkinPen && w.setSkinPen(kit.covered ? null : pen));
  const side = kit[team === 'blu' ? 'blue' : 'red'];
  const brushed = pen || skin.strokes.length || skin.layers.blood;
  const look = {
    plain: api.fileUrl(side.plain), drawn: side.drawn && api.fileUrl(side.drawn), faded: api.fileUrl(kit.faded),
    power: skin.row ? skin.power / 100 : 0, usual: side.usual,
    layers: LAYERS.filter((name) => skin.layers[name])
      .map((name) => ({ name, url: layerUrl(skin, name), power: skin.layers[name] / 100 })),
    tattoos: skin.tattoos.map((o) => ({ ...o, period: periodOf(o.sketch),
      url: fileOf(o.sketch, () => api.armSkinSprite(o.sketch)) })),
    strokes: skin.strokes, pens: brushed ? warmPens() : null, chosen, pick, covered: kit.covered,
  };
  if ([...look.layers, ...look.tattoos].some((part) => !part.url) || (brushed && !look.pens)) return;
  onWait(false);
  withViewer((w) => w.setSkinLook && w.setSkinLook(look));
}
