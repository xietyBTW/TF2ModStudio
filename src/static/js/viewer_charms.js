// Брелки во вьювере: кости, меш и качание jigglebone
//
// Rig считает Python (services/charms/viewer.py) - тот же, что вшивает
// сборка. Здесь его только вешают на кость модели и качают тем же шагом,
// что и игра (viewer_jiggle.js)
//
// Кости и вершины приходят в осях модели Source. Каждая корневая кость
// брелка вешается на свою опору: в обычном превью это узел с позой покоя
// кости модели, в виде от первого лица - кость рук с тем же именем (оружие
// сливается с ней в игре так же). Меш скинится с обратными матрицами покоя
// и единичной bindMatrix, поэтому где он лежит в сцене, не важно
//
// THREE передаётся параметром, как в viewer_skinned.js

import { stepBone } from './viewer_jiggle.js';
import { createCharmGhost } from './viewer_charm_ghost.js';
import { createCharmGizmo } from './viewer_charm_gizmo.js';
import { createCharmFrame } from './viewer_charm_frame.js';
import { createRunner } from './viewer_charm_run.js';

const LONG_STEP = 1 / 30;
const PAUSE = 0.5;

const SETTLED = 1e-3;     // скорость кончика, ниже которой кадр не просим
// Толчок «Встряхнуть», радиан в секунду: брелок отлетает градусов на 60
const KICK = 25;

// data     - scene() из Python
// material - (имя, {finish, color}) -> THREE.Material
export function buildCharms(THREE, data, material) {
  if (!data || !data.bones || !data.bones.length) return null;
  const worlds = data.bones.map(b => new THREE.Matrix4().fromArray(b.world));
  const bones = data.bones.map((spec, i) => {
    const bone = new THREE.Bone();
    bone.name = spec.name;
    bone.userData.rest = new THREE.Matrix4();
    if (spec.parent >= 0) {
      bone.userData.rest.copy(worlds[spec.parent]).invert().multiply(worlds[i]);
    }
    return bone;
  });
  data.bones.forEach((spec, i) => {
    if (spec.parent >= 0) {
      bones[i].userData.rest.decompose(bones[i].position, bones[i].quaternion, bones[i].scale);
      bones[spec.parent].add(bones[i]);
    }
  });
  const skeleton = new THREE.Skeleton(bones, worlds.map(w => w.clone().invert()));
  const look = (name) => material(name, (data.materials || {})[name] || {});
  const meshes = (data.meshes || []).map(m => {
    const mesh = new THREE.SkinnedMesh(geometry(THREE, m, true), look(m.material));
    mesh.name = m.material;
    mesh.userData.charm = true;
    // Меш скинится по костям, а его собственная рамка - в начале модели
    mesh.frustumCulled = false;
    mesh.bind(skeleton, new THREE.Matrix4());
    return mesh;
  });
  // Подвеска - свой узел: кадр за кадром встаёт на последнюю кость по local,
  // а гизмо двигает его, не пересобирая брелок
  const parts = (data.parts || []).map(p => {
    const node = new THREE.Group();
    node.name = `charm-part${p.charm}`;
    node.userData = { charm: p.charm, bone: p.bone, top: p.top, half: p.half,
                      local: new THREE.Matrix4().fromArray(p.local), held: false };
    p.meshes.forEach(m => {
      const mesh = new THREE.Mesh(geometry(THREE, m, false), look(m.material));
      mesh.name = m.material;
      mesh.userData = { charm: true };
      node.add(mesh);
    });
    return node;
  });
  return { data, bones, skeleton, meshes, parts, states: bones.map(() => null),
           gravity: new THREE.Vector3(0, -1, 0) };
}

function geometry(THREE, m, skinned) {
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(m.position, 3));
  geo.setAttribute('normal', new THREE.Float32BufferAttribute(m.normal, 3));
  if (m.uv) geo.setAttribute('uv', new THREE.Float32BufferAttribute(m.uv, 2));
  if (skinned) {
    geo.setAttribute('skinIndex', new THREE.Uint16BufferAttribute(m.skinIndex, 4));
    geo.setAttribute('skinWeight', new THREE.Float32BufferAttribute(m.skinWeight, 4));
  }
  return geo;
}

/** Всё, что брелок кладёт в сцену: меши цепочек и узлы подвесок */
export function charmObjects(built) {
  return built ? [...built.meshes, ...(built.parts || [])] : [];
}

/** Узлы подвесок - на свои кости; тот, что держит гизмо, не трогаем */
export function placeParts(built) {
  for (const node of built.parts || []) {
    const bone = built.bones[node.userData.bone];
    if (node.userData.held || !bone || !bone.parent) continue;
    node.matrix.multiplyMatrices(bone.matrixWorld, node.userData.local);
    node.matrix.decompose(node.position, node.quaternion, node.scale);
  }
}

// Опора для корней: anchor(имя) -> {object, ref: Matrix4 покоя кости модели}
// или null. host - куда положить меши. Корни без опоры не вешаются
export function mountCharms(THREE, built, anchor, host) {
  unmountCharms(built);
  let mounted = 0;
  built.data.bones.forEach((spec, i) => {
    if (spec.parent >= 0) return;
    const a = anchor(spec.anchor);
    if (!a) return;
    const bone = built.bones[i];
    bone.userData.rest.copy(a.ref).invert().multiply(new THREE.Matrix4().fromArray(spec.world));
    bone.userData.rest.decompose(bone.position, bone.quaternion, bone.scale);
    a.object.add(bone);
    mounted++;
  });
  if (!mounted) return false;
  charmObjects(built).forEach(m => host.add(m));
  built.states = built.bones.map(() => null);
  return true;
}

export function unmountCharms(built) {
  if (!built) return;
  built.bones.forEach((b, i) => {
    if (built.data.bones[i].parent < 0 && b.parent) b.parent.remove(b);
  });
  charmObjects(built).forEach(m => m.parent && m.parent.remove(m));
}

export function disposeCharms(built) {
  if (!built) return;
  unmountCharms(built);
  built.meshes.forEach(m => { m.geometry.dispose(); m.material.dispose(); });
  (built.parts || []).forEach(n => n.children.forEach(m => { m.geometry.dispose(); m.material.dispose(); }));
  built.skeleton.dispose();
}

// Шаг всех костей по порядку (родитель раньше ребёнка). built.gravity -
// единичный вектор вниз в мировых осях. frame - мировая матрица осей модели:
// с ней корень берёт свой низ покоя (spec.down), и звенья брелка за ним.
// drift - на сколько игрок сместился за шаг, в мировых осях: сцена стоит на
// месте, поэтому от него отстают кончики. Возвращает true, пока брелки качаются
export function stepCharms(THREE, built, dt, frame = null, drift = null) {
  if (!built) return false;
  const goal = new THREE.Matrix4(), world = new THREE.Matrix4(), inv = new THREE.Matrix4();
  const e = goal.elements;
  const own = new THREE.Vector3();
  let g = built.gravity.toArray();
  let moving = false;
  built.data.bones.forEach((spec, i) => {
    const bone = built.bones[i];
    if (!bone.parent) return;
    if (spec.parent < 0) {
      bone.parent.updateWorldMatrix(true, false);
      g = frame && spec.down ? own.fromArray(spec.down).transformDirection(frame).toArray()
                             : built.gravity.toArray();
    }
    goal.multiplyMatrices(bone.parent.matrixWorld, bone.userData.rest);
    const scale = Math.hypot(e[8], e[9], e[10]);
    const axis = (c) => [e[c] / scale, e[c + 1] / scale, e[c + 2] / scale];
    if (drift && built.states[i]) {
      built.states[i].tip = built.states[i].tip.map((v, k) => v - drift.getComponent(k));
    }
    const r = stepBone(built.states[i],
                       { base: [e[12], e[13], e[14]], left: axis(0), up: axis(4), fwd: axis(8) },
                       spec.joint, dt, g, scale);
    built.states[i] = r.state;
    if (Math.hypot(...r.state.vel) > SETTLED * scale) moving = true;
    world.set(r.left[0] * scale, r.up[0] * scale, r.fwd[0] * scale, e[12],
              r.left[1] * scale, r.up[1] * scale, r.fwd[1] * scale, e[13],
              r.left[2] * scale, r.up[2] * scale, r.fwd[2] * scale, e[14],
              0, 0, 0, 1);
    inv.copy(bone.parent.matrixWorld).invert();
    inv.multiply(world).decompose(bone.position, bone.quaternion, bone.scale);
    bone.updateMatrixWorld(true);
  });
  placeParts(built);
  return moving;
}

// Картинки подвесок-моделей: брелок пересобирается на каждую правку, а
// картинка у него та же - грузим её один раз
const _textures = new Map();
function charmTexture(THREE, url, ready) {
  let tex = _textures.get(url);
  if (!tex) {
    tex = new THREE.TextureLoader().load(url, () => tex.userData.wait.splice(0).forEach(f => f()));
    tex.userData.wait = [];
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
    _textures.set(url, tex);
  }
  if (ready && !tex.image) tex.userData.wait.push(ready);
  return tex;
}

// Каждый мазок кистью - новая картинка: прошлые из памяти карты долой
function dropTextures(materials) {
  const used = new Set(Object.values(materials || {}).map(m => m.texture));
  for (const [url, tex] of _textures) if (!used.has(url)) { tex.dispose(); _textures.delete(url); }
}

// Материалы брелка: металл блестит, шнурок матовый, своя картинка - поверх
// любого. ghost - полупрозрачный призрак под курсором
export function charmMaterial(THREE, name, look, ghost = false, ready = null) {
  const opts = { color: new THREE.Color((!look.texture && look.color) || (look.texture ? '#ffffff' : '#b8b8b8')),
                 map: look.texture ? charmTexture(THREE, look.texture, ready) : null };
  const [specular, shininess] = look.finish === 'model' ? [0x333333, 20] : [0x999999, 60];
  const mat = look.finish === 'cord' ? new THREE.MeshLambertMaterial(opts)
    : new THREE.MeshPhongMaterial({ ...opts, specular, shininess });
  if (ghost) Object.assign(mat, { transparent: true, opacity: 0.6, depthWrite: false });
  mat.name = name;
  return mat;
}

// Слой брелков в сцене вьювера
//
// env: { scene, model(), skinned(), firstPerson(), crit(), requestRender } -
// что сейчас показано; canvas и hits(событие) - для выбора точки, win - куда
// положить setCharms, setCharmPick, setCharmGhost и charmsDebug. Брелки переживают смену модели:
// шаг кадра замечает новую и вешает их на неё, как гирлянду
export function createCharmLayer(THREE, env) {
  let built = null;
  let frame = null;           // оси Source под обычной моделью
  let picking = false;
  let mountedOn;              // модель, на которой висят сейчас
  let runner = null;          // пробежка игрока, null - стоит
  const drift = new THREE.Vector3(), below = new THREE.Vector3(), axes = new THREE.Matrix4();

  const refOf = (name) => {
    const anchors = (built && built.data.anchors) || {};
    const key = Object.keys(anchors).find(n => n.toLowerCase() === String(name || '').toLowerCase());
    return key ? { name: key, ref: new THREE.Matrix4().fromArray(anchors[key]) } : null;
  };

  const sourceFrame = (model) => {
    const f = new THREE.Group();
    f.name = 'charm-frame';
    f.rotation.x = -Math.PI / 2;      // (x, y, z) Source -> (x, z, -y) как у OBJ
    model.add(f);
    f.updateWorldMatrix(true, false);
    return f;
  };

  function mount() {
    mountedOn = env.model();
    if (env.requestRender) env.requestRender();   // и снятые брелки должны уйти с кадра
    if (!built) { gizmo.refresh(); return; }
    unmountCharms(built);
    if (frame) { frame.removeFromParent(); frame = null; }
    gizmo.refresh();
    const model = env.model(), skinned = env.skinned();
    // Поза от первого лица без анимации приходит уже в осях глаза
    if (!model || env.crit() || (env.firstPerson() && !skinned)) return;
    let anchor;
    if (skinned) {
      const bones = skinned.skeleton.bones;
      anchor = (name) => {
        for (const n of [name, 'weapon_bone']) {
          const bone = bones.find(b => b.name.toLowerCase() === String(n || '').toLowerCase());
          const r = bone && refOf(n);
          if (r) return { object: bone, ref: r.ref };
        }
        return null;
      };
    } else {
      frame = sourceFrame(model);
      const nodes = {};
      anchor = (name) => {
        const r = refOf(name);
        if (!r) return null;
        if (!nodes[r.name]) {
          // Узел - кость в позе idle, как стоит модель; брелок держится за
          // него так же, как в bind-позе (ref)
          const at = (built.data.posed || {})[r.name];
          const m = at ? new THREE.Matrix4().fromArray(at) : r.ref;
          nodes[r.name] = new THREE.Object3D();
          m.decompose(nodes[r.name].position, nodes[r.name].quaternion, nodes[r.name].scale);
          frame.add(nodes[r.name]);
        }
        return { object: nodes[r.name], ref: r.ref };
      };
    }
    mountCharms(THREE, built, anchor, env.scene);
    // Подвески встают по мировым матрицам костей, а до кадра они старые
    built.bones.forEach((b, i) => { if (built.data.bones[i].parent < 0) b.updateWorldMatrix(true, true); });
    placeParts(built);
    gizmo.refresh();
  }

  const axesOnly = (m) => axes.copy(m).setPosition(0, 0, 0);

  // Смещение бегущего игрока за шаг в мировых осях сцены. В руках оси глаза
  // известны, у модели в кадре «вперёд» - любое направление поперёк низа
  function strideOf(dt) {
    const [fwd, side, up] = runner.step(dt);
    const skinned = env.skinned();
    if (!frame) return skinned && drift.set(fwd, side, up).applyMatrix4(axesOnly(skinned.group.matrixWorld));
    const down = below.copy(built.gravity);
    const ahead = new THREE.Vector3(1, 0, 0).applyMatrix4(axesOnly(frame.matrixWorld));
    const scale = ahead.length();
    ahead.addScaledVector(down, -ahead.dot(down)).normalize();
    const left = new THREE.Vector3().crossVectors(ahead, down);
    return drift.set(0, 0, 0).addScaledVector(ahead, fwd * scale)
      .addScaledVector(left, side * scale).addScaledVector(down, -up * scale);
  }
  // Меши лежат в корне сцены: модель ушла - прячем, пока не повесят на новую
  function attached() {
    if (!built) return false;
    const i = built.data.bones.findIndex(b => b.parent < 0);
    for (let o = built.bones[i]; o; o = o.parent) if (o === env.scene) return true;
    return false;
  }

  const ghost = createCharmGhost(THREE, env, (model) => sourceFrame(model));
  // Гизмо только в обычном виде: от первого лица модель в руках движется
  const gizmo = createCharmGizmo(THREE, env, () => built,
                                 () => Boolean(frame) && !picking && attached());
  const view = createCharmFrame(THREE, env, () => built, gizmo, () => Boolean(frame), attached);

  const all = () => (built ? [...built.meshes, ...built.parts.flatMap(n => n.children)] : []);

  const layer = {
    set(data) {
      disposeCharms(built);
      dropTextures(data && data.materials);
      if (frame) { frame.removeFromParent(); frame = null; }
      built = buildCharms(THREE, data,
                          (name, look) => charmMaterial(THREE, name, look, false, env.requestRender));
      mount();
    },
    mount,
    // Новые картинки на те же меши. Прежняя держится, пока не придёт своя
    looks(materials) {
      dropTextures(materials);
      for (const mesh of all().filter(m => materials[m.name])) {
        const put = () => {
          if (mesh.userData.next !== mat) { mat.dispose(); return; }
          mesh.material.dispose();
          mesh.material = mat;
          if (env.requestRender) env.requestRender();
        };
        const mat = charmMaterial(THREE, mesh.name, materials[mesh.name], false, put);
        mesh.userData.next = mat;
        if (!mat.map || mat.map.image) put();
      }
    },
    meshes: () => (built && attached() ? all() : []),
    // Кости качаются, а рамку меша three считает один раз
    hit(ray) {
      const meshes = layer.meshes();
      meshes.forEach(m => { if (m.isSkinnedMesh) m.boundingSphere = m.boundingBox = null; });
      return ray.intersectObjects(meshes, false);
    },
    // Шаг кадра; true - брелки ещё качаются и кадр нужен
    step(dt) {
      if (env.model() !== mountedOn) { view.forget(); mount(); }
      const ghostMoving = ghost.step(dt);
      if (!built) return ghostMoving;
      const on = attached();
      charmObjects(built).forEach(m => { m.visible = on; });
      if (!on) return false;
      if (gizmo.dragging()) return true;     // кость стоит, пока подвеску тянут
      const skinned = env.skinned();
      // В обычном превью модель не движется: тяжесть - низ покоя от первого
      // лица, и брелок висит так, как висел бы в руках
      if (frame) built.gravity.fromArray(built.data.down).transformDirection(frame.matrixWorld);
      else if (skinned) built.gravity.set(0, 0, -1).transformDirection(skinned.group.matrixWorld);
      // Игра реже 20 к/с физику выключает, и подвес торчит палкой. Превью на
      // слабом компьютере дробит длинный кадр, а после паузы начинает с покоя
      const parts = dt > PAUSE ? 1 : Math.max(1, Math.ceil(dt / LONG_STEP));
      let moving = false;
      for (let i = 0; i < parts; i++) {
        moving = stepCharms(THREE, built, dt / parts, frame && frame.matrixWorld,
                            runner && strideOf(dt / parts));
      }
      return moving || ghostMoving || Boolean(runner);
    },
    debug() {
      if (!built) return { ghost: ghost.debug(), gizmo: gizmo.debug() };
      return { bones: built.bones.length, attached: attached(),
               meshes: built.meshes.map(m => ({ name: m.name, visible: m.visible,
                                                verts: m.geometry.attributes.position.count })),
               tips: built.bones.map(b => b.getWorldPosition(new THREE.Vector3()).toArray()
                                          .map(v => +v.toFixed(3))),
               gravity: built.gravity.toArray().map(v => +v.toFixed(3)),
               down: built.data.down, frame: !!frame,
               skinned: !!env.skinned(), ghost: ghost.debug(), gizmo: gizmo.debug() };
    },
    // Толчок брелку `index`: всем его звеньям одна скорость вбок, дальше
    // качание и успокоение считает тот же шаг, что в игре
    shake(index) {
      if (!built) return;
      if (env.requestRender) env.requestRender();
      const prefix = `tf2sg_charm${index}_`;
      const dir = new THREE.Vector3().randomDirection();
      const column = new THREE.Vector3();
      built.data.bones.forEach((spec, i) => {
        const state = built.states[i];
        if (!state || !spec.name.startsWith(prefix)) return;
        const scale = column.setFromMatrixColumn(built.bones[i].matrixWorld, 2).length();
        const speed = KICK * spec.joint.length * scale;
        state.vel = state.vel.map((v, k) => v + dir.getComponent(k) * speed);
      });
    },
    // Игрок бегает по кругу: разгон, остановка, стрейфы, прыжок
    run(on) {
      runner = on ? createRunner() : null;
      if (env.requestRender) env.requestRender();
    },
    // Режим выбора точки: щелчок по обычной модели - точка в осях Source
    pick(on) {
      picking = Boolean(on);
      if (env.canvas) env.canvas.style.cursor = picking ? 'crosshair' : '';
      if (!picking) ghost.set(null);
      gizmo.refresh();
    },
    // Гизмо на подвеске брелка `index` (-1 - убрать): 'translate' | 'rotate' | 'scale'
    edit(index, mode) { gizmo.edit(index, mode); },
  };

  function modelPoint(world) {
    const model = env.model();
    if (!model || env.skinned() || env.firstPerson()) return null;
    const f = sourceFrame(model);
    const p = f.worldToLocal(world.clone());
    f.removeFromParent();
    return [p.x, p.y, p.z];
  }

  if (env.canvas) {
    env.canvas.addEventListener('pointerdown', (e) => {
      if (!picking || e.button !== 0) return;
      const hit = env.hits(e)[0];
      const point = hit && modelPoint(hit.point);
      if (!point) return;
      e.stopImmediatePropagation();    // мимо вращения камеры
      ghost.set(null);
      if (env.win && typeof env.win.onCharmPoint === 'function') env.win.onCharmPoint(point);
    }, { capture: true });
    // Призрак едет за курсором по модели, мимо модели - прячется
    env.canvas.addEventListener('pointermove', (e) => {
      if (!picking || !ghost.active()) return;
      const hit = env.hits(e)[0];
      ghost.move(hit ? modelPoint(hit.point) : null);
    });
    env.canvas.addEventListener('pointerleave', () => ghost.move(null));
  }
  if (env.win) {
    Object.assign(env.win, { setCharms: (data) => layer.set(data),
                             setCharmLooks: (materials) => layer.looks(materials),
                             setCharmPick: (on) => layer.pick(on),
                             shakeCharm: (index) => layer.shake(index),
                             runCharms: (on) => layer.run(on),
                             setCharmGhost: (data) => ghost.set(data),
                             setCharmEdit: (index, mode) => layer.edit(index, mode),
                             focusCharm: (index) => (index >= 0 ? view.focus(index) : view.leave()),
                             charmsDebug: () => layer.debug() });
  }
  return layer;
}
