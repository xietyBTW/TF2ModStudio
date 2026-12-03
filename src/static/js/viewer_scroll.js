/*
 * Бегущая текстура: прокси TextureScroll из VMT (неон, экраны, энергия)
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
 * each(fn) - обойти меши модели, hintOf(имя материала) - подсказка из VMT,
 * still() - анимации выключены
 */
export function createScroll(THREE, { each, hintOf, still, requestRender }) {
  let timer = null;
  const tick = () => {
    if (still()) return;
    let moved = false;
    each((mesh) => {
      const mat = mesh.material;
      const scroll = mat && !Array.isArray(mat) && mat.map && hintOf(mat.name)?.scroll;
      if (!scroll) return;
      if (mat.map.wrapS !== THREE.RepeatWrapping) {
        mat.map.wrapS = mat.map.wrapT = THREE.RepeatWrapping;
        mat.map.needsUpdate = true;
      }
      const { u, v } = scrollOffset(scroll, performance.now() / 1000);
      mat.map.offset.set(u, v);
      moved = true;
    });
    if (moved) requestRender();
  };
  /** Пришли новые подсказки: крутить есть что или уже нет */
  return (hints) => {
    const need = Object.values(hints || {}).some((h) => h.scroll);
    if (need && !timer) timer = setInterval(tick, TICK_MS);
    if (!need && timer) { clearInterval(timer); timer = null; }
  };
}
