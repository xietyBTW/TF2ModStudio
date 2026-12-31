/*
 * Рисование в картинку на видеокарте: общее у сложенной кожи (viewer_skin_live.js)
 * и у кисти (viewer_skin_brush.js)
 */

const VERTEX = 'void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }';

export function createPainter(THREE, renderer) {
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);

  return {
    material: (fragmentShader, uniforms, more = {}) => new THREE.ShaderMaterial({ vertexShader: VERTEX, fragmentShader,
      depthTest: false, depthWrite: false,
      uniforms: Object.fromEntries(Object.entries(uniforms).map(([k, value]) => [k, { value }])), ...more }),

    quad(mat, order = 0) {
      const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), mat);
      mesh.frustumCulled = false;
      mesh.renderOrder = order;
      return mesh;
    },

    target: (size, options = {}) => new THREE.WebGLRenderTarget(...size, { depthBuffer: false, generateMipmaps: false,
      minFilter: THREE.NearestFilter, magFilter: THREE.NearestFilter, ...options }),

    draw(what, into) {
      const was = renderer.getRenderTarget(), clear = renderer.autoClear;
      renderer.setRenderTarget(into);
      renderer.autoClear = false;
      renderer.render(what, camera);
      renderer.setRenderTarget(was);
      renderer.autoClear = clear;
    },

    clear(target, alpha = 0) {
      const was = renderer.getRenderTarget(), color = renderer.getClearColor(new THREE.Color()), had = renderer.getClearAlpha();
      renderer.setRenderTarget(target);
      renderer.setClearColor(0, alpha);
      renderer.clear();
      renderer.setClearColor(color, had);
      renderer.setRenderTarget(was);
    },
  };
}
