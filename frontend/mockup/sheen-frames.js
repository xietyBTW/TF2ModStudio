/*
 * Кадр блеска на холсте: общий для конструктора узора и формы эффекта
 *
 * Лист кадров приходит от Python, смешивание - как в игре
 * (weapon_sheen_pass): непрозрачность - красный канал маски, цвет - маска x
 * оттенок. В холодной гамме оттенок без красного: красный канал несёт только
 * форму слоя, и чёрный слой темнит
 */

export const FPS = 25;

/**
 * Меняет пиксели маски на то, что ляжет поверх оружия. `tint` - цвет 0..1
 * (null - цвета самой маски), `gain` - яркость, `black` - блеск-тень
 */
export function blendSheen(d, { cold = false, tint = null, gain = 1, black = false } = {}) {
  for (let i = 0; i < d.length; i += 4) {
    d[i + 3] = d[i] * gain;
    if (black) { d[i] = 0; d[i + 1] = 0; d[i + 2] = 0; continue; }
    if (cold) d[i] = 0;
    if (tint) { d[i] *= tint[0]; d[i + 1] *= tint[1]; d[i + 2] *= tint[2]; }
  }
}

/** Фон плитки: чёрный у показа маски, иначе тёмный металл */
export function paintBack(ctx, w, h, mask = false) {
  ctx.globalCompositeOperation = 'source-over';
  if (mask) {
    ctx.fillStyle = '#000';
  } else {
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, '#4a4f55');
    grad.addColorStop(1, '#2c2f33');
    ctx.fillStyle = grad;
  }
  ctx.fillRect(0, 0, w, h);
}

/** Рисует кадр листа. Тот же кадр того же вида второй раз не считается.
 *  `look` - настройки blendSheen, null - маска как есть */
export function createFramePainter() {
  const cell = document.createElement('canvas');
  let shown = '';
  return {
    reset() { shown = ''; },
    paint(ctx, sheet, frame, look, w, h) {
      const { cell_w: cw, cell_h: ch, cols } = sheet;
      const want = `${frame}|${look ? JSON.stringify(look) : 'mask'}`;
      if (want !== shown) {
        shown = want;
        cell.width = cw;
        cell.height = ch;
        const tc = cell.getContext('2d', { willReadFrequently: true });
        tc.drawImage(sheet.img, (frame % cols) * cw, Math.floor(frame / cols) * ch, cw, ch,
                     0, 0, cw, ch);
        if (look) {
          const px = tc.getImageData(0, 0, cw, ch);
          blendSheen(px.data, look);
          tc.putImageData(px, 0, 0);
        }
      }
      ctx.drawImage(cell, 0, 0, cw, ch, 0, 0, w, h);
    },
  };
}

/** Размер холста: по ширине места, высота - по пропорции оружия */
export function fitCanvas(canvas, room, aspect, maxH = 260, minH = 60) {
  if (room <= 0) return;
  let w = room;
  let h = Math.round(w / aspect);
  if (h > maxH) { h = maxH; w = Math.round(h * aspect); }
  if (h < minH) h = minH;
  const dpr = window.devicePixelRatio || 1;
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  canvas.style.width = `${w}px`;
  canvas.style.height = `${h}px`;
}
