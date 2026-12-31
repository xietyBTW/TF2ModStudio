/*
 * Куда на руке встаёт новая наколка и какие сейчас закрыты одеждой
 *
 * Где кожу видно, говорит Python (arm_bare/room.py): рука поделена на клетки
 * вдоль и вокруг. Пока он не ответил, открытой считается вся
 */

export const SPAN = 2.2;      // от середины до края эскиза, sketches.SPAN
export const GIRTH = 2.5;     // spot.GIRTH
const CORE = 0.65;            // до самого края эскиз не достаёт
const OPEN = 0.7;             // столько наколки видно - место годится
const HIDDEN = 0.15;
const NEAR = 2.5;
const GRID = [-1, -0.75, -0.5, -0.25, 0, 0.25, 0.5, 0.75, 1];
//: [левая ли, вдоль руки, тыльная ли сторона кисти]. Сначала правая: левой от первого
//: лица часто нет в кадре
const PLACES = [[false, 5.5], [true, 5.5], [false, 2], [true, 2], [false, 9], [true, 9],
  [false, -2.5, true], [true, -2.5, true]];

/** Какая доля наколки лежит на открытой коже. `band` - узор вокруг руки */
export function seen(room, { left, along, turn, size }, band) {
  const cells = room?.[left ? 'left' : 'right']?.open;
  if (!cells) return 1;
  const reach = SPAN * CORE * size;
  let all = 0, open = 0;
  for (const u of GRID) {
    for (const v of GRID) {
      if (!band && u * u + v * v > 1) continue;
      const angle = turn + (band ? 180 * v : v * reach / GIRTH * 180 / Math.PI);
      const row = Math.floor((along + u * reach - room.from) / room.step);
      const col = ((Math.floor((angle / 360 + 0.5) * room.round) % room.round) + room.round) % room.round;
      all += 1;
      open += row >= 0 && cells[row * room.round + col] === '1';
    }
  }
  return open / all;
}

export const isCovered = (room, tattoo, band) => seen(room, tattoo, band) < HIDDEN;

/** Место новой наколки: на виду и подальше от прежних */
export function placeFor(room, worn, band) {
  // Узору вокруг руки место у запястья
  const order = band ? [...PLACES.slice(2), ...PLACES.slice(0, 2)] : PLACES;
  let best = null;
  for (const [left, along, back] of order) {
    const turn = back ? room?.[left ? 'left' : 'right']?.back : 0;
    if (turn === undefined || turn === null) continue;
    const place = { left, along, turn, size: back ? 0.6 : band ? 0.7 : 0.8 };
    const share = seen(room, place, band);
    const free = !worn.some((o) => o.left === left && Math.abs(o.along - along) < NEAR);
    const score = (share >= OPEN ? 2 : share) - (free ? 0 : 0.5);
    if (!best || score > best.score) best = { place, score };
  }
  return best.place;
}
