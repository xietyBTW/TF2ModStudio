// Пробежка игрока для брелков: в игре их сильнее всего качает не оружие, а
// сам бег, ведь кончик jigglebone живёт в мировых осях
//
// Разгон, трение и прыжок - как в gamemovement.cpp (sv_accelerate 10,
// sv_friction 4, sv_gravity 800). Оси игрока: x вперёд, y влево, z вверх

const SPEED = 300;            // класс со средней скоростью
const JUMP = 289;
const GRAVITY = 800;
const LONGEST = 1 / 60;
// Круг пробежки: до какой секунды что нажато
const KEYS = [[1.6, 1, 0], [2.2, 0, 0], [2.7, 0, 1], [3.2, 0, -1], [3.7, 0, 1], [4.2, 0, -1],
              [5.8, 1, 0], [6.8, 0, 0]];
const JUMP_AT = 4.6;
export const LAP = KEYS[KEYS.length - 1][0];

export function createRunner() {
  let t = 0, height = 0;
  const vel = [0, 0, 0];

  function part(dt) {
    const now = t % LAP;
    const [, fwd, side] = KEYS.find(([until]) => now < until);
    if (height <= 0 && vel[2] <= 0) {
      height = vel[2] = 0;
      const speed = Math.hypot(vel[0], vel[1]);
      const keep = speed > 0 ? Math.max(0, speed - Math.max(speed, 100) * 4 * dt) / speed : 0;
      vel[0] *= keep;
      vel[1] *= keep;
      if (fwd || side) {
        const add = Math.min(Math.max(SPEED - (vel[0] * fwd + vel[1] * side), 0), 10 * SPEED * dt);
        vel[0] += fwd * add;
        vel[1] += side * add;
      }
      if (now <= JUMP_AT && now + dt > JUMP_AT) vel[2] = JUMP;
    } else vel[2] -= GRAVITY * dt;
    height += vel[2] * dt;
    t += dt;
  }

  return {
    // На сколько юнитов игрок сместился за dt. Кадр целиком, без остатка на
    // следующий: игра тоже сглаживает взгляд между тиками, иначе брелок дрожит
    step(dt) {
      const moved = [0, 0, 0];
      const parts = Math.max(1, Math.ceil(dt / LONGEST));
      for (let i = 0; i < parts; i++) {
        part(dt / parts);
        vel.forEach((v, k) => { moved[k] += v * dt / parts; });
      }
      return moved;
    },
  };
}
