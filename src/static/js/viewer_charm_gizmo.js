// Гизмо на подвеске брелка: сдвиг, поворот и размер мышью
//
// Узел подвески лежит в корне сцены и каждый кадр встаёт на последнюю кость
// брелка (placeParts). Пока его тянут, он «в руках» (held) и кость его не
// двигает. Отпустили - положение относительно кости уходит странице
// (onCharmPendant), Python пересобирает брелок тем же положением, что вшивает
// в мод. TransformControls приходит из страницы (env.TransformControls): этот
// модуль грузится и в Node-тестах, где адреса three/addons нет

export function createCharmGizmo(THREE, env, builtOf, allowed) {
  let controls = null;
  let index = -1;
  let mode = 'translate';
  let dragging = false;
  const bone = new THREE.Matrix4(), local = new THREE.Matrix4(), start = new THREE.Matrix4();
  const pos = new THREE.Vector3(), quat = new THREE.Quaternion(), scale = new THREE.Vector3();

  function ensure() {
    if (controls || !env.TransformControls || !env.camera) return controls;
    controls = new env.TransformControls(env.camera, env.canvas);
    controls.setSize(0.45);       // подвеска мелкая: крупные стрелки её закрывали
    controls.addEventListener('dragging-changed', (e) => {
      dragging = Boolean(e.value);
      if (env.orbit) env.orbit.enabled = !dragging;
      const node = controls.object;
      if (!node) return;
      node.userData.held = dragging;
      node.updateMatrix();
      if (dragging) start.copy(node.matrix);
      // Просто щёлкнули по гизмо - пересобирать нечего
      else if (!node.matrix.equals(start)) commit(node);
    });
    // Размер один на все оси: тянут за одну - растёт целиком
    controls.addEventListener('objectChange', () => {
      const node = controls.object;
      if (node && mode === 'scale') {
        const s = (node.scale.x + node.scale.y + node.scale.z) / 3;
        node.scale.setScalar(s);
      }
      if (env.requestRender) env.requestRender();
    });
    env.scene.add(controls);
    return controls;
  }

  function nodeOf() {
    const built = builtOf();
    return built && (built.parts || []).find((n) => n.userData.charm === index);
  }

  function refresh() {
    const c = index >= 0 ? ensure() : controls;
    if (!c) return;
    if (dragging) return;
    const node = index >= 0 && allowed() ? nodeOf() : null;
    if (node && node.parent) {
      c.setMode(mode);
      if (c.object !== node) c.attach(node);
      c.enabled = true;
    } else {
      c.detach();
      c.enabled = false;
    }
    if (env.requestRender) env.requestRender();
  }

  // Положение в осях кости: сдвиг от середины под цепочкой, поворот, размер
  function commit(node) {
    const built = builtOf();
    const b = built && built.bones[node.userData.bone];
    if (!b) return;
    b.updateWorldMatrix(true, false);
    node.updateMatrix();
    local.multiplyMatrices(bone.copy(b.matrixWorld).invert(), node.matrix);
    // Остаётся там, где отпустили, пока Python не пришлёт пересобранный брелок
    node.userData.local.copy(local);
    local.decompose(pos, quat, scale);
    // Пределы размера те же, что у ползунка (model.SIZE_RANGE)
    const size = Math.min(3, Math.max(0.1, (scale.x + scale.y + scale.z) / 3));
    // Середина без сдвига - под концом цепочки на полувысоту нового размера:
    // так пересобранная подвеска встаёт ровно туда, где её отпустили
    const { top, half } = node.userData;
    const fields = {
      offset: [pos.x, pos.y, pos.z - (top + half * size)],
      rot: [quat.x, quat.y, quat.z, quat.w],
      size,
    };
    if (env.win && typeof env.win.onCharmPendant === 'function') {
      env.win.onCharmPendant(node.userData.charm, fields);
    }
  }

  return {
    dragging: () => dragging,
    editing: () => index >= 0,
    // Мышь на стрелке или уже тянет - щелчок не по сцене
    busy: () => dragging || Boolean(controls && controls.object && controls.axis),
    refresh,
    debug: () => ({ index, mode, attached: Boolean(controls && controls.object) }),
    edit(i, m) {
      index = Number.isInteger(i) ? i : -1;
      if (m) mode = m;
      refresh();
    },
  };
}
