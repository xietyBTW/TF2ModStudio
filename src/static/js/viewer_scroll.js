/*
 * Движущаяся текстура из прокси VMT: TextureScroll (неон, экраны, энергия) и
 * поворот TextureTransform, угол которому гонит LinearRamp (линзы Гипноглаза)
 *
 * Сдвиг считается как в клиенте TF2 (texturescrollmaterialproxy.cpp):
 * скорость * время вдоль угла. Вьювер рисует по запросу, поэтому тикает только
 * пока в кадре есть такой материал.
 */

const TICK_MS = 33;

/** Сдвиг текстуры {u, v} на секунде `sec`. V у three.js смотрит вверх */
export function scrollOffset([rate, angle], sec) {
  const rad = angle * Math.PI / 180;
  const wrap = (x) => ((x % 1) + 1) % 1;
  return { u: wrap(Math.cos(rad) * rate * sec), v: wrap(-Math.sin(rad) * rate * sec) };
}

/**
 * Поворот текстуры на секунде `sec`: {rotation, cu, cv} для three.js.
 * Source поворачивает координаты выборки при V вниз, three.js - на минус угол
 * при V вверх, поэтому угол тот же, а центр по V зеркалится
 */
export function spinTransform([rate, initial, cu, cv], sec) {
  const deg = ((initial + rate * sec) % 360 + 360) % 360;
  return { rotation: deg * Math.PI / 180, cu, cv: 1 - cv };
}

/**
 * each(fn) - обойти меши модели, hintOf(имя материала) - подсказка из VMT,
 * still() - анимации выключены
 */
export function createScroll(THREE, { each, hintOf, still, requestRender }) {
  let timer = null;
  const tick = () => {
    if (still()) return;
    const sec = performance.now() / 1000;
    let moved = false;
    each((mesh) => {
      const mat = mesh.material;
      const hint = mat && !Array.isArray(mat) && mat.map && hintOf(mat.name);
      if (!hint || !(hint.scroll || hint.spin)) return;
      if (mat.map.wrapS !== THREE.RepeatWrapping) {
        mat.map.wrapS = mat.map.wrapT = THREE.RepeatWrapping;
        mat.map.needsUpdate = true;
      }
      if (hint.scroll) {
        const { u, v } = scrollOffset(hint.scroll, sec);
        mat.map.offset.set(u, v);
      }
      if (hint.spin) {
        const { rotation, cu, cv } = spinTransform(hint.spin, sec);
        mat.map.center.set(cu, cv);
        mat.map.rotation = rotation;
      }
      moved = true;
    });
    if (moved) requestRender();
  };
  /** Пришли новые подсказки: двигать есть что или уже нет */
  return (hints) => {
    const need = Object.values(hints || {}).some((h) => h.scroll || h.spin);
    if (need && !timer) timer = setInterval(tick, TICK_MS);
    if (!need && timer) { clearInterval(timer); timer = null; }
  };
}
