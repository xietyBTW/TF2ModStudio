/*
 * Голая кожа рук, пока её правят: сложенная картинка, рамка наколки и кисть
 *
 * Страница зовёт win.setSkinKit, setSkinLook, setSkinPen и dropSkinLook (arm-skin-live.js)
 */

import { createSkinFrame } from './viewer_skin_frame.js';
import { createSkinLive } from './viewer_skin_live.js';
import { createSkinPen } from './viewer_skin_pen.js';
import { createSkinPlaces } from './viewer_skin_place.js';

// env: { renderer, model(), requestRender, win, camera, orbit, fly, firstPerson(),
//        hits(событие), hold(остановить ли анимацию) }
export function createSkin(THREE, given) {
  const env = { ...given, material: 'tf2sg_arm_bare_skin', canvas: given.renderer.domElement };
  const live = createSkinLive(THREE, env), places = createSkinPlaces(THREE, env);
  const frame = createSkinFrame(THREE, { ...env, places, image: live.image });
  const pen = createSkinPen(THREE, { ...env, places, live });
  const { win } = env;

  let picks = false, draws = false, key = '';
  // Мазок доводится до конца раньше, чем уйдёт кожа под ним
  win.setSkinKit = (next) => {
    if (next.key !== key) pen.set(null);
    key = next.key;
    places.kit(live.kit(next));
    frame.renew();
  };
  win.setSkinLook = (look) => {
    picks = look.pick;
    if (look.covered) live.drop([]); else live.set(look);
    frame.set(look);
  };
  win.setSkinPen = (next) => { draws = Boolean(next); pen.set(next); };
  win.dropSkinLook = (paths) => { picks = false; win.setSkinPen(null); live.drop(paths || []); frame.set(null); };
  win.skinDebug = () => ({ ...live.debug(), ...frame.debug(), ...pen.debug(), pixels: live.pixels });
  // После щелчка по кадру клавиши приходят сюда, а не странице
  win.addEventListener('keydown', (e) => {
    if ((picks || draws) && !e.ctrlKey && !e.metaKey && !e.altKey && win.onSkinKey?.(e.key)) e.preventDefault();
  });

  return { wear: live.wear, step() { pen.step(); return live.step(); }, draw: frame.draw };
}
