/*
 * Правки шейдера материала слоями
 *
 * Обработчик onBeforeCompile у материала three.js один: огонь, поставленный
 * после блеска, стирал бы его. Здесь каждый слой стоит под своим именем
 */

const _patches = new WeakMap();   // материал -> Map(имя слоя -> правка шейдера)

/** Ставит материалу слой `name`, `patch` null - снимает */
export function patchShader(material, name, patch) {
  let own = _patches.get(material);
  if (!own) {
    if (!patch) return;
    _patches.set(material, own = new Map());
  }
  if ((own.get(name) || null) === patch) return;
  if (patch) own.set(name, patch);
  else own.delete(name);
  material.onBeforeCompile = (shader, renderer) => own.forEach((fn) => fn(shader, renderer));
  // Программы three.js хранит по этому ключу. Обработчик в нём остаётся:
  // показ одной части временно ставит свой поверх слоёв
  material.customProgramCacheKey = () => [...own.keys()].join('+') + material.onBeforeCompile;
  // Не needsUpdate: вернувшись к уже собранной программе, three.js оставляет
  // материалу uniform от прошлой, и новый слой рисует чужими значениями
  material.dispose();
}
