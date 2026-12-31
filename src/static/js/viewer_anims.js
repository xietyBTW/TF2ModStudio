/*
 * Анимации текстур во вьювере: гифка на материале крутится списком кадров
 *
 * На модели их несколько сразу: у каждого материала своя, со своей частотой.
 * Имя '' - анимация на все меши: она красит и чужие материалы, поэтому с
 * именными не живёт
 *
 * Здесь нет ни сцены, ни three.js: кадр на меши кладёт `apply`, текстуры
 * отпускает `retire`, поэтому проверяется через Node
 */

/** Номер кадра по часам, а не по счёту тиков: карточка альбома берёт его здесь
 *  же (preview-frames.js) и показывает тот же кадр, что и модель */
export const frameAt = (fps, count, now = Date.now()) =>
  Math.floor((now * Math.max(0.1, fps)) / 1000) % count;

export function createAnims({ apply, retire }) {
  //: имя меша или материала -> {key, frames, fps, at}. Пока fps пуст, кадры грузятся
  const live = new Map();

  function stop(name) {
    const anim = live.get(name);
    if (!anim) return;
    // Сначала из списка: кадры остальных анимаций retire трогать не должен,
    // а свои - уже может
    live.delete(name);
    retire(anim.frames);
  }

  function stopAll() { [...live.keys()].forEach(stop); }

  /**
   * Занимает имя под анимацию. null - такая же уже идёт или грузится
   *
   * `frames` - массив, который вызывающий заполняет по мере загрузки: так
   * оборванная на полпути загрузка отдаёт и то, что успело приехать
   */
  function claim(name, key, frames) {
    const was = live.get(name);
    if (was && was.key === key) return null;
    if (name === '') stopAll();
    else { stop(''); stop(name); }
    const anim = { key, frames, fps: null, at: -1 };
    live.set(name, anim);
    return anim;
  }

  const owns = (name, anim) => live.get(name) === anim;

  /** Кадры загружены: крутим. Имя уже отдано другой анимации - молчим */
  function start(name, anim, fps) {
    if (owns(name, anim)) anim.fps = fps;
  }

  /** Зовётся каждым кадром сцены: на меши ложатся только сменившиеся кадры */
  function step(now) {
    for (const [name, anim] of live) {
      if (anim.fps === null) continue;
      const at = frameAt(anim.fps, anim.frames.length, now);
      if (at === anim.at) continue;
      anim.at = at;
      apply(name, anim.frames[at]);
    }
  }

  return {
    claim, start, step, stop, stopAll, owns,
    /** Крутится ли что-то на этом имени - своя анимация или общая */
    covers: (name) => live.has('') || live.has(name),
    /** Кадры всех анимаций: их нельзя отпускать, пока они в работе */
    frames: () => [...live.values()].flatMap((anim) => anim.frames),
  };
}
