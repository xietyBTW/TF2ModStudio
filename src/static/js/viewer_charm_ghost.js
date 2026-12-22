// Призрак брелка под курсором, пока выбирают точку
//
// Это тот же Rig, что у настоящего брелка (Python строит его для точки в
// начале модели), только полупрозрачный. Его корень держится за узел, который
// ездит за курсором по модели, поэтому звенья тянутся следом и качаются тем
// же шагом jigglebone, что в игре

import { buildCharms, mountCharms, disposeCharms, stepCharms, charmMaterial, charmObjects } from './viewer_charms.js';

// frameOf(model) - группа осей Source под моделью (как у слоя брелков)
export function createCharmGhost(THREE, env, frameOf) {
  let ghost = null, frame = null, node = null, on = null, shown = false;
  const offset = new THREE.Matrix4(), place = new THREE.Matrix4();

  function unmount() {
    if (frame) frame.removeFromParent();
    frame = node = on = null;
  }

  function show(visible) {
    shown = visible;
    charmObjects(ghost).forEach((m) => { m.visible = visible; });
    if (env.requestRender) env.requestRender();
  }

  // Корень призрака стоит в точке `at` его Rig: узел сдвигаем так, чтобы
  // точка легла под курсор, а оси опоры остались как в модели
  function mount(model) {
    unmount();
    const root = ghost.data.bones.find((b) => b.parent < 0);
    const anchors = ghost.data.anchors || {};
    const key = Object.keys(anchors).find((n) => n.toLowerCase() === String(root.anchor).toLowerCase())
      || Object.keys(anchors)[0];
    if (!key) return false;
    const ref = new THREE.Matrix4().fromArray(anchors[key]);
    const at = new THREE.Vector3().setFromMatrixPosition(new THREE.Matrix4().fromArray(root.world));
    offset.copy(ref).setPosition(new THREE.Vector3().setFromMatrixPosition(ref).sub(at));
    frame = frameOf(model);
    node = new THREE.Object3D();
    frame.add(node);
    on = model;
    return mountCharms(THREE, ghost, () => ({ object: node, ref }), env.scene);
  }

  return {
    active: () => Boolean(ghost),
    debug: () => ({ active: Boolean(ghost), shown, at: node ? node.position.toArray().map((v) => +v.toFixed(2)) : null }),
    set(data) {
      if (ghost) { unmount(); disposeCharms(ghost); }
      shown = false;
      ghost = data && data.bones && data.bones.length
        ? buildCharms(THREE, data, (name, look) => charmMaterial(THREE, name, look, true, env.requestRender))
        : null;
      if (ghost) show(false);
      else if (env.requestRender) env.requestRender();
    },
    // point - точка на модели в осях Source, null - курсор мимо модели
    move(point) {
      if (!ghost) return;
      const model = env.model();
      if (!point || !model) { if (shown) show(false); return; }
      if (on !== model && !mount(model)) return;
      place.makeTranslation(point[0], point[1], point[2]).multiply(offset);
      place.decompose(node.position, node.quaternion, node.scale);
      if (!shown) {
        node.updateMatrixWorld(true);
        ghost.states = ghost.bones.map(() => null);    // встаёт сразу на место, без рывка
        show(true);
      }
      if (env.requestRender) env.requestRender();
    },
    step(dt) {
      if (!ghost || !shown || !frame) return false;
      ghost.gravity.fromArray(ghost.data.down).transformDirection(frame.matrixWorld);
      stepCharms(THREE, ghost, dt, frame.matrixWorld);
      return true;                   // курсор может сдвинуться в любой кадр
    },
  };
}
