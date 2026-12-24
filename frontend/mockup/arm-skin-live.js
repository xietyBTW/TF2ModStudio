/*
 * Кожа рук в кадре, пока открыта её панель
 *
 * Складывает её вьювер (viewer_skin_live.js), Python только даёт, из чего: саму
 * кожу, слои и эскизы. Поэтому правка видна сразу, а картинку материала Python
 * рисует один раз, когда панель закроют
 */

import * as api from './api.js';
import { withViewer } from './stage.js';

const UNDER = ['alive', 'veins', 'bruises', 'scars'];
const OVER = ['hair', 'dirt'];

let kit = null;             // ответ arm_skin_kit, `seed` - для какого узора
let sent = '';              // чьи места уже у вьювера
let wanted = null;          // { skin, team, chosen, pick, periodOf }
let open = false;
let turn = 0;
let asked = null;           // для какого узора набор уже просят
let onWait = () => {};
const files = new Map();    // чего просили: имя -> адрес, пустой - ещё готовится

const seedOf = (skin) => (skin.row ? skin.seed : -1);

/** Складывает ли кожу вьювер. Нет - картинку на каждую правку рисует Python */
export const isLive = () => open && !(kit && kit.covered);

/** `wait` узнаёт, что показ ждёт Python */
export const bindLive = (wait) => { onWait = wait; };

/** Вьювер загрузился заново и ничего не помнит */
export function forgetLive() { sent = ''; kit = asked = null; }

/** Показать кожу такой. `renew` - руки или картинка на них могли смениться */
export function showLive(next, renew = false) {
  open = true;
  wanted = next;
  const seed = seedOf(next.skin);
  const known = asked ?? kit?.seed;
  if (renew || known === undefined || (seed >= 0 && known !== seed)) load(seed);
  push();
}

/** Панель закрыта: сложенная кожа уходит, когда готова картинка */
export async function closeLive() {
  if (!open) return;
  open = false;
  turn += 1;
  asked = null;
  if (wanted) { wanted = { ...wanted, pick: false }; push(); }
  const { painting } = await api.armSkinPaint();
  if (!painting && !open) paintedLive([]);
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
  if (res.error) return;
  kit = { ...res, seed };
  if (res.uv) {
    sent = res.key;
    files.clear();
    withViewer((w) => w.setSkinKit && w.setSkinKit(res));
  }
  if (kit.covered) api.armSkinPaint();
  push();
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

const layerUrl = (name, shuffle) => fileOf(`${name} ${shuffle}`, () => api.armSkinLayer(name, shuffle));

/** Слой понадобится: первый раз он считается секунду и больше */
export function warmLayers(names) {
  if (kit && wanted) names.forEach((name) => layerUrl(name, wanted.skin.shuffle));
}

function push() {
  if (!wanted) return;
  const { skin, team, chosen, pick, periodOf } = wanted;
  onWait(open);
  if (!kit || (skin.row && kit.seed !== skin.seed)) return;
  const side = kit[team === 'blu' ? 'blue' : 'red'];
  const layers = (names) => names.filter((name) => skin.layers[name])
    .map((name) => ({ url: layerUrl(name, skin.shuffle), power: skin.layers[name] / 100 }));
  const look = {
    plain: api.fileUrl(side.plain), drawn: side.drawn && api.fileUrl(side.drawn), faded: api.fileUrl(kit.faded),
    power: skin.row ? skin.power / 100 : 0, usual: side.usual, under: layers(UNDER), over: layers(OVER),
    tattoos: skin.tattoos.map((o) => ({ ...o, period: periodOf(o.sketch),
      url: fileOf(o.sketch, () => api.armSkinSprite(o.sketch)) })),
    chosen, pick, covered: kit.covered,
  };
  if ([...look.under, ...look.over, ...look.tattoos].some((part) => !part.url)) return;
  onWait(false);
  withViewer((w) => w.setSkinLook && w.setSkinLook(look));
}
