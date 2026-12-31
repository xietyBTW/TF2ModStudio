/*
 * Тот же предмет собран заново: прежний кадр стоит, пока новая модель не раскрашена
 *
 * Без надписи о загрузке, серой модели и отлёта камеры: для человека предмет не менялся
 */

const LONGEST = 2000;       // мс: у материала может и не быть картинки

export function createSwap(model, now = () => performance.now()) {
  let since = null;
  const bare = () => {
    let found = !model();
    model()?.traverse((c) => { found ||= Boolean(c.isMesh && c.visible && [c.material].flat().some((m) => !m.map)); });
    return found;
  };
  return {
    start() { since = now(); },
    stop() { since = null; },
    get on() { return since !== null; },
    /** Показывать новую модель ещё рано */
    waits() {
      if (since !== null && !(bare() && now() - since < LONGEST)) since = null;
      return since !== null;
    },
  };
}
