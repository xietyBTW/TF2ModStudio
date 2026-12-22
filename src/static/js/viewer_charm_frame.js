// Брелок в кадре мышью: выбрать щелчком, приблизить камеру, бросить картинку
//
// Подвеска в кадре - десяток точек, поэтому щелчок ищет её шаром вокруг
// середины, а не треугольниками. THREE передаётся параметром, как в
// viewer_charms.js

const CLICK_PX = 4;                     // дальше - это вращали камеру
const GRAB = 1.25;                      // шар чуть больше подвески
const IMAGE = /\.(png|jpe?g|webp|bmp|tga|vtf)$/i;

// builtOf() - показанные брелки, gizmo - их гизмо, ready() - кадр обычный и
// точку не выбирают, shown() - брелки в сцене
export function createCharmFrame(THREE, env, builtOf, gizmo, ready, shown) {
  const ray = new THREE.Raycaster();
  let home = null;                      // камера до первого приближения
  let down = null;

  const aim = (e) => {
    const r = env.canvas.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2((e.clientX - r.left) / r.width * 2 - 1,
                                        1 - (e.clientY - r.top) / r.height * 2), env.camera);
  };
  const sphere = (node) => new THREE.Sphere(new THREE.Vector3().setFromMatrixPosition(node.matrixWorld),
    node.matrixWorld.getMaxScaleOnAxis());

  // Узел подвески под курсором; та, что за оружием, не в счёт
  function partAt(e) {
    const built = builtOf();
    if (!built || !shown()) return null;
    aim(e);
    const wall = env.hits(e)[0];
    let best = null, near = Infinity;
    for (const node of built.parts || []) {
      const s = sphere(node);
      const along = ray.ray.direction.dot(s.center.clone().sub(ray.ray.origin));
      if (along <= 0 || ray.ray.distanceToPoint(s.center) > s.radius * GRAB) continue;
      if (wall && wall.distance < along - s.radius) continue;
      if (along < near) { near = along; best = node; }
    }
    return best;
  }

  function focus(index) {
    const built = builtOf();
    const node = built && (built.parts || []).find((n) => n.userData.charm === index);
    if (!node || !env.fly || !ready()) return;
    node.updateMatrixWorld(true);
    const s = sphere(node);
    const root = built.data.bones.findIndex((b) => b.name === `tf2sg_charm${index}_0`);
    const top = built.bones[root].getWorldPosition(new THREE.Vector3());
    const cam = env.camera, target = top.clone().add(s.center).multiplyScalar(0.5);
    const radius = top.distanceTo(s.center) / 2 + s.radius;
    const from = env.orbit ? env.orbit.target : target;
    if (!home) home = { pos: cam.position.toArray(), target: from.toArray(), up: cam.up.toArray() };
    const dir = cam.position.clone().sub(from).normalize();
    const away = radius * 2 / Math.tan(cam.fov * Math.PI / 360);
    env.fly(target.clone().addScaledVector(dir, away).toArray(), target.toArray(), cam.fov, cam.up.toArray());
  }

  // Назад к оружию целиком
  function leave() {
    if (home && env.fly && ready()) env.fly(home.pos, home.target, env.camera.fov, home.up);
    home = null;
  }

  if (env.canvas) {
    env.canvas.addEventListener('pointerdown', (e) => {
      down = e.button === 0 && gizmo.editing() && !gizmo.busy() ? [e.clientX, e.clientY] : null;
    });
    env.canvas.addEventListener('pointerup', (e) => {
      const at = down;
      down = null;
      if (!at || gizmo.busy() || Math.hypot(e.clientX - at[0], e.clientY - at[1]) > CLICK_PX) return;
      const node = partAt(e);
      if (node && typeof env.win?.onCharmSelect === 'function') env.win.onCharmSelect(node.userData.charm);
    });
  }
  if (env.win && env.win.document) {
    // Раньше общего обработчика кадра: тот положил бы картинку на оружие
    env.win.document.addEventListener('drop', (e) => {
      const file = e.dataTransfer?.files?.[0];
      if (!file || !(file.type.startsWith('image/') || IMAGE.test(file.name))) return;
      const node = partAt(e);
      if (!node || typeof env.win.onCharmTexture !== 'function') return;
      const hit = ray.intersectObjects(node.children, false)[0];
      const mesh = hit ? hit.object : node.children[0];
      if (!mesh.userData.source) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      env.win.endDrag?.();
      env.win.onCharmTexture(node.userData.charm, mesh.userData.source, file);
    }, { capture: true });
    // После щелчка по кадру нажатия приходят сюда, а не странице
    env.win.addEventListener('keydown', (e) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (typeof env.win.onCharmKey === 'function' && env.win.onCharmKey(e.code)) e.preventDefault();
    });
  }
  return { focus, leave, forget() { home = null; }, partAt };
}
