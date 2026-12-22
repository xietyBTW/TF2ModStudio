// Шаг $jigglebone is_flexible так, как его делает игра
// (src/public/jigglebones.cpp SDK 2013, BuildJiggleTransformations)
//
// Тот же шаг лежит в tests/test_charm_physics.py, по нему подобраны формулы
// charms/physics.py: превью и игра качаются одинаково, пока шаг один
//
// Векторы - массивы [x, y, z]. Тяжесть - единичный вектор вниз в осях сцены,
// scale - сколько единиц сцены в одном юните Source (длина и ускорение
// растут вместе с ним, жёсткость и затухание от масштаба не зависят)

// Меньше миллисекунды игра считает миллисекундой
export const MIN_DT = 0.001;
// cl_jiggle_bone_framerate_cutoff 20: реже кость встаёт ровно в цель
export const MAX_DT = 1 / 20;

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
                         a[0] * b[1] - a[1] * b[0]];
const norm = (a) => { const l = Math.hypot(a[0], a[1], a[2]) || 1; return mul(a, 1 / l); };

// goal  - {base, left, up, fwd}: поза кости по родителю, оси единичные
// joint - {length, tipMass, stiffness, damping, angleLimit (градусы или null)}
// state - {tip, vel} с прошлого кадра или null
// Возвращает {state, left, up, fwd}: новые оси кости, основание - goal.base
export function stepBone(state, goal, joint, dt, gravity, scale = 1) {
  const length = joint.length * scale;
  const goalTip = add(goal.base, mul(goal.fwd, length));
  if (!state || dt > MAX_DT) {
    return { state: { tip: goalTip, vel: [0, 0, 0] },
             left: goal.left, up: goal.up, fwd: goal.fwd };
  }
  dt = Math.max(dt, MIN_DT);
  let { tip, vel } = state;
  const err = sub(goalTip, tip);
  let acc = mul(gravity, joint.tipMass * scale);
  acc = add(acc, mul(goal.left, joint.stiffness * dot(goal.left, err)
                                - joint.damping * dot(goal.left, vel)));
  acc = add(acc, mul(goal.up, joint.stiffness * dot(goal.up, err)
                              - joint.damping * dot(goal.up, vel)));
  vel = add(vel, mul(acc, dt));
  tip = add(tip, mul(vel, dt));
  let fwd = norm(sub(tip, goal.base));

  if (joint.angleLimit != null) {
    const d = Math.max(-1, Math.min(1, dot(fwd, goal.fwd)));
    // Игра берёт угол больше 180 по другую сторону, а край ставит хордой:
    // предел больше 90 градусов поэтому ничего не значит
    let between = Math.acos(d);
    if (d < 0) between = 2 * Math.PI - between;
    const limit = joint.angleLimit * Math.PI / 180;
    if (between > limit) {
      const delta = norm(sub(goalTip, tip));
      tip = sub(goalTip, mul(delta, length * Math.sin(limit)));
      fwd = norm(sub(tip, goal.base));
    }
  }
  tip = add(goal.base, mul(fwd, length));
  vel = sub(vel, mul(fwd, dot(vel, fwd)));
  const left = norm(cross(goal.up, fwd));
  return { state: { tip, vel }, left, up: cross(fwd, left), fwd };
}
