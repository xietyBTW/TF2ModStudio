/*
 * Карты нормалей во вьювере (галка «Normal Map»)
 *
 * Строит их Python (app/relief.py) - те же картинки, что уйдут в мод. Здесь
 * только наложение. Материалы пересоздаются на каждую смену текстуры, поэтому
 * нормаль цепляется при создании материала, а не один раз.
 */

export function createNormalLayer(THREE, { model, isDecor, load, requestRender }) {
  let normals = new Map();   // материал ('' - все меши предмета) -> {tex, url}
  let wanted = null;         // последний список: ответы на прежние не нужны

  function normalOf(mat) {
    const name = String(mat.name || '');
    if (isDecor(name) || name.startsWith('ghost:')) return null;
    return (normals.get(name) || normals.get(''))?.tex || null;
  }

  function dress(mat) {
    if (!mat || Array.isArray(mat) || !mat.isMeshLambertMaterial) return mat;
    mat.normalMap = normalOf(mat);
    // Нормаль Source - «DirectX» (Y вниз), three.js ждёт «OpenGL»: зеленый
    // канал переворачивается здесь, а не в картинке - она уходит в мод как есть
    mat.normalScale.set(1, -1);
    mat.needsUpdate = true;
    return mat;
  }

  const meshes = fn => model()?.traverse(child => { if (child.isMesh) fn(child); });
  const apply = () => { meshes(mesh => dress(mesh.material)); requestRender(); };

  /** [{url, material}]: PNG нормали и материал. Пусто - убрать */
  function set(list) {
    wanted = list;
    const keep = new Map();
    for (const [name, n] of normals) {
      // Прежняя стоит, пока не загрузится новая: иначе ползунок мигал бы
      if (list.some(m => m.material === name)) keep.set(name, n);
      else n.tex.dispose();
    }
    normals = keep;
    apply();
    for (const { url, material } of list) {
      if (normals.get(material)?.url === url) continue;
      load(url, tex => {
        if (wanted !== list) { tex.dispose(); return; }  // уже другие
        tex.colorSpace = THREE.NoColorSpace;   // векторы, а не цвет
        normals.get(material)?.tex.dispose();
        normals.set(material, { tex, url });
        apply();
      });
    }
  }

  /** Для автопроверки: на каких мешах сейчас лежит нормаль */
  function debug() {
    const out = [];
    meshes(({ material: m }) => {
      if (m && !Array.isArray(m)) out.push({ name: m.name, normal: !!m.normalMap });
    });
    return out;
  }

  return { dress, set, debug };
}
