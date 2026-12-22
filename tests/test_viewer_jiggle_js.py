"""Шаг jigglebone вьювера (viewer_jiggle.js) против шага движка в Python

Одна и та же цепочка из трёх звеньев на качающемся родителе: если JS и
Python разойдутся, превью брелка перестанет быть похожим на игру
"""

import json
import math
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src.services.charms import hangers

MODULE = Path("src/static/js/viewer_jiggle.js").resolve()

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node недоступен")

DT = 1 / 60
STEPS = 150


def _parent(i):
    """Родитель: качается вокруг X и ездит вбок, как рука в анимации"""
    t = i * DT
    a = math.radians(50) * math.sin(2 * math.pi * 1.3 * t)
    c, s = math.cos(a), math.sin(a)
    m = np.eye(4)
    m[:3, :3] = [[1, 0, 0], [0, c, -s], [0, s, c]]
    m[:3, 3] = [25 * math.sin(2 * math.pi * 0.7 * t), 0, 0]
    # Ось кости +Z вниз: брелок висит
    return m @ np.diag([1.0, -1.0, -1.0, 1.0])


LOOSE = {"liveliness": 1.0, "settle": 0.1}


def _links():
    return hangers.plan("chain", 4.0, 0.6, **LOOSE)


def _python_trace():
    links = _links()
    state, out = [None] * len(links), []
    for i in range(STEPS):
        goal = _parent(i)
        row = []
        for k, link in enumerate(links):
            j = link.jiggle
            base, left, up, fwd = goal[:3, 3], goal[:3, 0], goal[:3, 1], goal[:3, 2]
            goal_tip = base + j.length * fwd
            if state[k] is None:
                tip, vel = goal_tip, np.zeros(3)
                f = fwd
            else:
                tip, vel = state[k]
                err = goal_tip - tip
                acc = np.array([0, 0, -j.tip_mass], float)
                acc += (j.stiffness * (left @ err) - j.damping * (left @ vel)) * left
                acc += (j.stiffness * (up @ err) - j.damping * (up @ vel)) * up
                vel = vel + acc * DT
                tip = tip + vel * DT
                f = (tip - base) / np.linalg.norm(tip - base)
                d = max(-1.0, min(1.0, f @ fwd))
                between = math.acos(d) if d >= 0 else 2 * math.pi - math.acos(d)
                if between > math.radians(j.angle_limit):
                    delta = (goal_tip - tip) / np.linalg.norm(goal_tip - tip)
                    tip = goal_tip - j.length * math.sin(math.radians(j.angle_limit)) * delta
                    f = (tip - base) / np.linalg.norm(tip - base)
                tip = base + j.length * f
                vel = vel - (vel @ f) * f
            state[k] = (tip, vel)
            l2 = np.cross(up, f)
            l2 /= np.linalg.norm(l2)
            m = np.eye(4)
            m[:3, 0], m[:3, 1], m[:3, 2], m[:3, 3] = l2, np.cross(f, l2), f, base
            row.append(f.tolist())
            goal = m.copy()
            goal[:3, 3] = base + link.length * f
        out.append(row)
    return out


def _js_trace():
    joints = [{"length": l.jiggle.length, "tipMass": l.jiggle.tip_mass,
               "stiffness": l.jiggle.stiffness, "damping": l.jiggle.damping,
               "angleLimit": l.jiggle.angle_limit, "bone": l.length} for l in _links()]
    parents = [_parent(i)[:3].tolist() for i in range(STEPS)]
    script = f"""
import {{ stepBone }} from {MODULE.as_uri()!r};
const J = {json.dumps(joints)}, P = {json.dumps(parents)};
const col = (m, c) => [m[0][c], m[1][c], m[2][c]];
const states = J.map(() => null), out = [];
for (const m of P) {{
  let goal = {{ base: col(m, 3), left: col(m, 0), up: col(m, 1), fwd: col(m, 2) }};
  const row = [];
  J.forEach((j, k) => {{
    const r = stepBone(states[k], goal, j, {DT}, [0, 0, -1]);
    states[k] = r.state;
    row.push(r.fwd);
    goal = {{ base: goal.base.map((v, i) => v + r.fwd[i] * j.bone),
              left: r.left, up: r.up, fwd: r.fwd }};
  }});
  out.push(row);
}}
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(["node", "--input-type=module", "-e", script],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_js_step_matches_the_engine_step():
    py, js = np.array(_python_trace()), np.array(_js_trace())
    assert py.shape == js.shape
    assert np.max(np.abs(py - js)) < 1e-9
    # Цепочка правда качалась, а не висела в цели
    assert np.max(np.degrees(np.arccos(np.clip(py[:, -1, 2] * -1, -1, 1)))) > 10


def test_slow_frame_snaps_the_bone_to_its_goal():
    script = f"""
import {{ stepBone, MAX_DT }} from {MODULE.as_uri()!r};
const goal = {{ base: [0, 0, 0], left: [1, 0, 0], up: [0, 1, 0], fwd: [0, 0, -1] }};
const j = {{ length: 2, tipMass: 500, stiffness: 50, damping: 5, angleLimit: 45 }};
let r = stepBone(null, goal, j, 1 / 60, [0, 1, 0]);
for (let i = 0; i < 20; i++) r = stepBone(r.state, goal, j, 1 / 60, [0, 1, 0]);
const swung = r.fwd[2];
r = stepBone(r.state, goal, j, MAX_DT * 2, [0, 1, 0]);
console.log(JSON.stringify([swung, r.fwd[2], r.state.vel]));
"""
    proc = subprocess.run(["node", "--input-type=module", "-e", script],
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    swung, snapped, vel = json.loads(proc.stdout.strip().splitlines()[-1])
    assert swung > -0.99 and snapped == -1 and vel == [0, 0, 0]


THREE_JS = Path("src/static/js/three.module.js").resolve()
CHARMS_JS = Path("src/static/js/viewer_charms.js").resolve()


def test_charm_layer_swings_like_the_bare_step():
    # Настоящий three: кости брелка на качающейся опоре против голого шага
    # той же цепочки. Расходятся - значит, сцена неверно читает матрицы
    from src.services.charms import model, pose, rig as rig_mod, viewer
    from src.services.charms.build import Prepared

    charm = model.Charm(anchor=(0.0, 0.0, 0.0), hanger="chain", length=4.0, size=0.6, **LOOSE)
    built = rig_mod.build([charm], [rig_mod.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))])
    ready = Prepared([], {0: ("weapon_bone", -1)}, {0: np.eye(4)}, built,
                     [rig_mod.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))])
    data = viewer.scene(ready)
    # Опора такая, чтобы цель первой кости совпала с родителем голого шага
    rest = np.eye(4)
    rest[:3, :3] = pose.hang_rotation(pose.WORLD_DOWN)
    parents = [_parent(i) @ np.linalg.inv(rest) for i in range(STEPS)]
    script = f"""
import * as THREE from {THREE_JS.as_uri()!r};
import {{ buildCharms, mountCharms, stepCharms }} from {CHARMS_JS.as_uri()!r};
const data = {json.dumps(data)}, P = {json.dumps([p.T.reshape(-1).tolist() for p in parents])};
const scene = new THREE.Scene(), anchor = new THREE.Object3D();
anchor.matrixAutoUpdate = false;
scene.add(anchor);
const built = buildCharms(THREE, data, () => new THREE.MeshBasicMaterial());
built.gravity.set(0, 0, -1);
mountCharms(THREE, built, () => ({{ object: anchor, ref: new THREE.Matrix4() }}), scene);
const out = [];
for (const m of P) {{
  anchor.matrix.fromArray(m);
  anchor.updateMatrixWorld(true);
  stepCharms(THREE, built, {DT});
  out.push(built.bones.map(b => {{ const e = b.matrixWorld.elements; return [e[8], e[9], e[10]]; }}));
}}
console.log(JSON.stringify(out));
"""
    proc = subprocess.run(["node", "--input-type=module"], input=script,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    layer = np.array(json.loads(proc.stdout.strip().splitlines()[-1]))
    bare = np.array(_python_trace())
    assert layer.shape == bare.shape
    assert np.max(np.abs(layer - bare)) < 1e-5


def test_drift_is_the_same_as_a_moving_weapon():
    """Пробежка сдвигает кончики назад вместо сцены вперёд. Разницы быть не
    должно: в игре едет сам игрок"""
    from src.services.charms import model, pose, rig as rig_mod, viewer
    from src.services.charms.build import Prepared

    mount = rig_mod.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))
    built = rig_mod.build([model.Charm(anchor=(0.0, 0.0, 0.0), length=3.0, size=0.6)], [mount])
    data = viewer.scene(Prepared([], {0: ("weapon_bone", -1)}, {0: np.eye(4)}, built, [mount]))
    script = f"""
import * as THREE from {THREE_JS.as_uri()!r};
import {{ buildCharms, mountCharms, stepCharms }} from {CHARMS_JS.as_uri()!r};
import {{ createRunner, LAP }} from {(CHARMS_JS.parent / "viewer_charm_run.js").as_uri()!r};
const data = {json.dumps(data)};
function lap(moving, dt = {DT}) {{
  const scene = new THREE.Scene(), anchor = new THREE.Object3D(), runner = createRunner();
  scene.add(anchor);
  const built = buildCharms(THREE, data, () => new THREE.MeshBasicMaterial());
  built.gravity.set(0, 0, -1);
  mountCharms(THREE, built, () => ({{ object: anchor, ref: new THREE.Matrix4() }}), scene);
  const out = [];
  for (let t = 0; t < LAP; t += dt) {{
    const by = new THREE.Vector3(...runner.step(dt));
    if (moving) anchor.position.add(by);
    stepCharms(THREE, built, dt, null, moving ? null : by);
    const e = built.bones[built.bones.length - 1].matrixWorld.elements;
    out.push([e[8], e[9], e[10]]);
  }}
  return out;
}}
console.log(JSON.stringify([lap(false), lap(true), lap(false, 1 / 165)]));
"""
    proc = subprocess.run(["node", "--input-type=module"], input=script,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    still, moving, fast = (np.array(v) for v in json.loads(proc.stdout.strip().splitlines()[-1]))
    assert np.max(np.abs(still - moving)) < 1e-4
    assert 15 < np.max(np.degrees(np.arccos(np.clip(-still[:, 2], -1, 1)))) < 90
    # Р РѕРІРЅС‹Р№ Р±РµРі РЅР° 165 Рє/СЃ: Р±СЂРµР»РѕРє РѕС‚РєРёРЅСѓС‚ Рё РЅРµ РґСЂРѕР¶РёС‚
    even = np.degrees(np.arccos(-fast[int(1.3 * 165):int(1.55 * 165), 2]))
    assert np.max(np.abs(np.diff(even))) < 0.2
