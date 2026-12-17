import { Group, Mesh, PlaneGeometry, ShaderMaterial, Vector2 } from 'three';
import { damp } from './camera-rig.js';

/** Camera distance at which one world unit on z = 0 is one CSS pixel. */
export const fitDistance = (viewportHeight, fov) => viewportHeight / 2 / Math.tan((fov * Math.PI) / 360);

/** UV scale for CSS `object-fit: cover`. */
export function coverScale(width, height, imageWidth, imageHeight) {
  const ratio = width / height / (imageWidth / imageHeight);
  return [Math.min(1, ratio), Math.min(1, 1 / ratio)];
}

/**
 * One textured plane per DOM element, matched to its rect every frame, bending with scroll speed.
 * Takes over the camera (position, aspect, near, far); use a canvas fixed over the whole viewport.
 * `items`: [{ element, texture }], textures stay yours and may still be loading.
 */
export function createDomPlanes({ camera, items, maxBend = 80 }) {
  const geometry = new PlaneGeometry(1, 1, 1, 32);
  const object = new Group();
  const planes = items.map(({ element, texture }) => {
    const material = new ShaderMaterial({
      uniforms: {
        uMap: { value: texture },
        uScale: { value: new Vector2(1, 1) },
        uBend: { value: 0 },
      },
      vertexShader: /* glsl */ `
        uniform float uBend;
        varying vec2 vUv;
        void main() {
          vUv = uv;
          vec4 world = modelMatrix * vec4(position, 1.0);
          world.z -= uBend * sin(uv.y * 3.14159265);
          gl_Position = projectionMatrix * viewMatrix * world;
        }`,
      fragmentShader: /* glsl */ `
        uniform sampler2D uMap;
        uniform vec2 uScale;
        varying vec2 vUv;
        void main() {
          gl_FragColor = texture2D(uMap, (vUv - 0.5) * uScale + 0.5);
          #include <colorspace_fragment>
        }`,
    });
    const mesh = new Mesh(geometry, material);
    mesh.frustumCulled = false; // the bend leaves the flat bounding sphere
    object.add(mesh);
    return { element, texture, mesh, top: null, bend: 0 };
  });
  let width = 1;
  let height = 1;

  return {
    object,
    resize(w, h) {
      width = w;
      height = h;
      const distance = fitDistance(h, camera.fov);
      camera.aspect = w / h;
      camera.position.set(0, 0, distance);
      camera.near = distance / 10;
      camera.far = distance * 3;
      camera.updateProjectionMatrix();
      for (const plane of planes) plane.top = null; // a reflow is not scrolling
    },
    update(dt) {
      // all layout reads in one pass, no DOM writes in between
      const rects = planes.map(({ element }) => element.getBoundingClientRect());
      planes.forEach((plane, i) => {
        const rect = rects[i];
        const { mesh, texture } = plane;
        mesh.visible = rect.width > 0 && rect.height > 0 && rect.top < height && rect.top + rect.height > 0;
        const speed = plane.top === null || dt <= 0 ? 0 : (plane.top - rect.top) / dt;
        plane.top = rect.top;
        plane.bend = damp(plane.bend, Math.max(-maxBend, Math.min(maxBend, speed * 0.04)), 8, dt);
        mesh.material.uniforms.uBend.value = plane.bend;
        if (!mesh.visible) return;
        mesh.position.set(rect.left + rect.width / 2 - width / 2, height / 2 - rect.top - rect.height / 2, 0);
        mesh.scale.set(rect.width, rect.height, 1);
        const image = texture.image; // null while loading; a video's frame size is videoWidth/Height
        const iw = image?.videoWidth || image?.width;
        const ih = image?.videoHeight || image?.height;
        if (iw && ih) mesh.material.uniforms.uScale.value.set(...coverScale(rect.width, rect.height, iw, ih));
      });
    },
    dispose() {
      object.removeFromParent();
      object.clear();
      geometry.dispose();
      for (const { mesh } of planes) mesh.material.dispose();
    },
  };
}
