/*
 * Размер картинки за ручку рамки: тянут одну сторону или угол, а
 * противоположная стоит на месте. Без DOM: проверяется в Node
 */

//: Во сколько раз картинка бывает больше бока оружия (sheen_builder._picture)
export const MAX_ZOOM = 3;
//: Меньше рамку не сжать: ручки сойдутся, и за них не взяться
const MIN_HALF = 4;

const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

/**
 * `g` - рамка в начале жеста: центр cx, cy, полуоси hw, hh, угол a, плитка W×H.
 * `side` - какая ручка: [1, 0] правая, [-1, -1] левый верхний угол.
 * dx, dy - сдвиг мыши, `keep` - угол держит пропорции.
 * Отдаёт новые {cx, cy, hw, hh}
 */
export function resizeFrame(g, [sx, sy], dx, dy, keep = false) {
  const cos = Math.cos(g.a);
  const sin = Math.sin(g.a);
  const top = [g.W * MAX_ZOOM / 2, g.H * MAX_ZOOM / 2];
  let hw = sx ? clamp(g.hw + sx * (dx * cos + dy * sin) / 2, MIN_HALF, top[0]) : g.hw;
  let hh = sy ? clamp(g.hh + sy * (dy * cos - dx * sin) / 2, MIN_HALF, top[1]) : g.hh;
  if (keep && sx && sy) {
    const k = clamp(Math.max(hw / g.hw, hh / g.hh),
                    MIN_HALF / Math.min(g.hw, g.hh), Math.min(top[0] / g.hw, top[1] / g.hh));
    hw = g.hw * k;
    hh = g.hh * k;
  }
  const ox = sx * (hw - g.hw);
  const oy = sy * (hh - g.hh);
  const mx = ox * cos - oy * sin;
  const my = ox * sin + oy * cos;
  // Центр картинки не уходит с плитки. Жест укорачивается целиком: обрезать
  // один центр - значит сдвинуть сторону, которая должна стоять
  const room = (at, move, end) => (move > 0 ? (end - at) / move : move < 0 ? -at / move : 1);
  const part = clamp(Math.min(room(g.cx, mx, g.W), room(g.cy, my, g.H)), 0, 1);
  return { cx: g.cx + mx * part, cy: g.cy + my * part,
           hw: g.hw + (hw - g.hw) * part, hh: g.hh + (hh - g.hh) * part };
}
