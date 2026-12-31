/*
 * Какому месту руки отвечает точка её меша в кадре. Меры те же, что в
 * arm_bare/looks/spot.py: по ним ложатся и наколка, и кисть
 */

const CELLS = 64;

// env: { model(), material - имя материала кожи }
export function createSkinPlaces(THREE, env) {
  let kit = null, cells = null;
  let places = new WeakMap();       // геометрия -> место каждой её вершины

  const onSkin = (hit) => Boolean(hit?.face) && hit.object.material?.name === env.material;

  /** Место вершин меша: у той же точки картинки оно то же, что в наборе */
  function of(geometry) {
    let out = places.get(geometry);
    if (out) return out;
    const uv = geometry.attributes.uv, cell = (v) => Math.min(Math.max(Math.floor(v * CELLS), 0), CELLS - 1);
    if (!cells) {
      cells = Array.from({ length: CELLS * CELLS }, () => []);
      for (let i = 0; i < kit.uv.length / 2; i++) cells[cell(kit.uv[2 * i + 1]) * CELLS + cell(kit.uv[2 * i])].push(i);
    }
    out = new Int32Array(uv.count);
    for (let i = 0; i < uv.count; i++) {
      const u = uv.getX(i) - Math.floor(uv.getX(i)), v = uv.getY(i) - Math.floor(uv.getY(i));
      let best = 0, least = Infinity;
      for (let y = Math.max(cell(v) - 1, 0); y <= Math.min(cell(v) + 1, CELLS - 1); y++) {
        for (let x = Math.max(cell(u) - 1, 0); x <= Math.min(cell(u) + 1, CELLS - 1); x++) {
          for (const k of cells[y * CELLS + x]) {
            const away = (kit.uv[2 * k] - u) ** 2 + (kit.uv[2 * k + 1] - v) ** 2;
            if (away < least) { least = away; best = k; }
          }
        }
      }
      out[i] = best;
    }
    places.set(geometry, out);
    return out;
  }

  /** { along, turn в радианах, far, left, face } из углов набора с их долями */
  function mix(ids, shares) {
    const sum = [0, 0, 0, 0], face = [0, 0, 0];
    ids.forEach((id, n) => {
      sum.forEach((_, k) => { sum[k] += kit.place[5 * id + k] * shares[n]; });
      face.forEach((_, k) => { face[k] += kit.facing[3 * Math.floor(id / 3) + k] * shares[n]; });
    });
    return { along: sum[0], turn: Math.atan2(sum[2], sum[1]), far: sum[3], left: kit.place[5 * ids[0] + 4] > 0.5, face };
  }

  /** Место под лучом и чего стоит единица руки в мире. null - треугольник вырожден */
  function at(hit) {
    const { a, b, c } = hit.face, mesh = hit.object, all = of(mesh.geometry), ids = [all[a], all[b], all[c]];
    const local = [a, b, c].map((i) => mesh.getVertexPosition(i, new THREE.Vector3()));
    const share = THREE.Triangle.getBarycoord(mesh.worldToLocal(hit.point.clone()), ...local, new THREE.Vector3());
    if (!share) return null;
    const world = local.map((p) => mesh.localToWorld(p));
    const rest = ids.map((id) => { const p = mix([id], [1]); return [p.along, p.far * Math.cos(p.turn), p.far * Math.sin(p.turn)]; });
    const [far, near] = [world[0].distanceTo(world[1]) + world[1].distanceTo(world[2]),
      Math.hypot(...rest[0].map((v, k) => v - rest[1][k])) + Math.hypot(...rest[1].map((v, k) => v - rest[2][k]))];
    return { ...mix(ids, share.toArray()), unit: far / Math.max(near, 1e-6) };
  }

  return {
    kit(next) { if (next !== kit) { kit = next; cells = null; places = new WeakMap(); } },
    of, mix, at, onSkin,
    meshes() {
      const out = [];
      env.model()?.traverse((o) => { if (o.isMesh && o.visible && o.material.name === env.material) out.push(o); });
      return out;
    },
  };
}
