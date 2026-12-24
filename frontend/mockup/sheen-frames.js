/*
 * Кадр блеска на холсте: общий для конструктора узора и формы эффекта
 *
 * Лист кадров - сама маска от Python, здесь её смешивание из шейдера игры
 * (weapon_sheen_pass): непрозрачность - красный канал маски x самый яркий
 * канал оттенка, цвет - маска x оттенок, всё в линейном свете
 */

export const FPS = 25;

//: Яркость оружия, как в sheen_palette.py
const BACK = 0.05;
const FINE = 4096;
export const toLinear = (c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);
const toSrgb = (c) => (c <= 0.0031308 ? c * 12.92 : 1.055 * c ** (1 / 2.4) - 0.055);
const LINEAR = Float32Array.from({ length: 256 }, (_, i) => toLinear(i / 255));
const SRGB = Float32Array.from({ length: FINE + 1 }, (_, i) => 255 * toSrgb(i / FINE));

/**
 * Меняет пиксели маски на то, что ляжет поверх оружия. `tint` - линейный
 * оттенок эффекта, `gain` - яркость, `black` - блеск-тень
 *
 * Холст смешивает в sRGB, поэтому цвет подобран так, чтобы на обычном оружии
 * вышло то же, что в игре
 */
export function blendSheen(d, { tint = [1, 1, 1], gain = 1, black = false } = {}) {
  const colour = tint.map((c) => (black ? 0 : c * gain));
  const cover = gain * (black ? 1 : Math.max(...tint));
  const back = SRGB[Math.round(BACK * FINE)];
  for (let i = 0; i < d.length; i += 4) {
    const alpha = Math.min(1, LINEAR[d[i]] * cover);
    d[i + 3] = alpha * 255;
    if (!alpha) continue;
    for (let k = 0; k < 3; k += 1) {
      const light = alpha * Math.min(1, LINEAR[d[i + k]] * colour[k]) + (1 - alpha) * BACK;
      const shown = (SRGB[(light * FINE + 0.5) | 0] - (1 - alpha) * back) / alpha;
      d[i + k] = shown < 0 ? 0 : shown > 255 ? 255 : shown;
    }
  }
}

//: Фоны плитки: цвет сверху и снизу
export const BACKS = { metal: ['#4a4f55', '#2c2f33'], dark: ['#1b1c1e', '#0e0f10'],
                       light: ['#dad7d1', '#b1ada5'], wood: ['#8d5b36', '#4a2d1a'] };

export function paintBack(ctx, w, h, back = 'metal') {
  const [top, bottom] = BACKS[back];
  const grad = ctx.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, top);
  grad.addColorStop(1, bottom);
  ctx.globalCompositeOperation = 'source-over';
  ctx.fillStyle = grad;
  ctx.fillRect(0, 0, w, h);
}

/** Блеск на картинке оружия: на нём в полную силу, мимо - еле видно */
export function createWeaponPainter() {
  const layer = document.createElement('canvas');
  return (ctx, weapon, w, h, paint) => {
    paintBack(ctx, w, h, 'dark');
    ctx.drawImage(weapon, 0, 0, w, h);
    if (!paint) return;
    layer.width = w;
    layer.height = h;
    const lc = layer.getContext('2d');
    paint(lc);
    ctx.globalAlpha = 0.18;
    ctx.drawImage(layer, 0, 0);
    ctx.globalAlpha = 1;
    lc.globalCompositeOperation = 'destination-in';
    lc.drawImage(weapon, 0, 0, w, h);
    ctx.drawImage(layer, 0, 0);
  };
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
