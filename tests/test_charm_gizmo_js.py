"""Гизмо подвески: где её отпустили во вьювере, туда же её ставит Python"""

import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from src.services.charms import model, pose, rig as rig_mod, viewer
from src.services.charms.build import Prepared

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="нет node")

THREE_JS = Path("src/static/js/three.module.js").resolve()
CHARMS_JS = Path("src/static/js/viewer_charms.js").resolve()
GIZMO_JS = Path("src/static/js/viewer_charm_gizmo.js").resolve()


def _scene(charm):
    mount = [rig_mod.Mount("weapon_bone", pose.hang_rotation(pose.WORLD_DOWN))]
    built = rig_mod.build([charm], mount)
    return built, viewer.scene(Prepared([], {0: ("weapon_bone", -1)}, {0: np.eye(4)}, built, mount))


def test_dropped_pendant_is_rebuilt_where_it_was_left():
    charm = model.Charm(anchor=(1.0, 2.0, 3.0), hanger="chain", length=4.0, size=0.6)
    _built, data = _scene(charm)
    script = f"""
import * as THREE from {THREE_JS.as_uri()!r};
import {{ buildCharms, mountCharms, placeParts }} from {CHARMS_JS.as_uri()!r};
import {{ createCharmGizmo }} from {GIZMO_JS.as_uri()!r};
class FakeControls extends THREE.Object3D {{
  constructor() {{ super(); this.on = {{}}; }}
  addEventListener(t, f) {{ this.on[t] = f; }}
  setSize() {{}} setMode() {{}} attach(o) {{ this.object = o; }} detach() {{ this.object = null; }}
}}
const scene = new THREE.Scene(), anchor = new THREE.Object3D();
scene.add(anchor);
const built = buildCharms(THREE, {json.dumps(data)}, () => new THREE.MeshBasicMaterial());
mountCharms(THREE, built, () => ({{ object: anchor, ref: new THREE.Matrix4() }}), scene);
anchor.updateMatrixWorld(true);
placeParts(built);
let fields = null;
const env = {{ TransformControls: FakeControls, camera: {{}}, canvas: {{}}, scene,
              win: {{ onCharmPendant: (i, f) => {{ fields = f; }} }} }};
const gizmo = createCharmGizmo(THREE, env, () => built, () => true);
gizmo.edit(0, 'rotate');
const tc = scene.children.find(c => c instanceof FakeControls);
tc.on['dragging-changed']({{ value: true }});
const node = tc.object;
node.rotateX(Math.PI / 2);
node.rotateZ(0.4);
node.position.x += 0.5;
node.scale.multiplyScalar(1.5);
tc.on['dragging-changed']({{ value: false }});
node.updateMatrixWorld(true);
const pos = node.children[0].geometry.attributes.position;
const out = [];
for (let i = 0; i < pos.count; i++) out.push(new THREE.Vector3().fromBufferAttribute(pos, i).applyMatrix4(node.matrixWorld).toArray());
console.log(JSON.stringify({{ fields, out }}));
"""
    proc = subprocess.run(["node", "--input-type=module"], input=script,
                          capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout.strip().splitlines()[-1])
    moved = model.from_dict({**charm.to_dict(), **got["fields"]})
    assert moved.size == pytest.approx(0.9)
    rebuilt, _data = _scene(moved)
    part = rebuilt.parts[0]
    pts = [p for _m, verts in rebuilt.mesh.triangles[part.first:part.first + part.count]
           for p, *_rest in verts]
    assert np.max(np.abs(np.array(pts) - np.array(got["out"]))) < 1e-3
