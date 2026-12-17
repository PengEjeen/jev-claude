import { HalfFloatType, NoToneMapping, Vector2 } from 'three';
import {
  BlendFunction, BloomEffect, ChromaticAberrationEffect, EffectComposer, EffectPass,
  NoiseEffect, RenderPass, ToneMappingEffect, ToneMappingMode, VignetteEffect,
} from 'postprocessing';

/**
 * Bloom, ACES tone mapping, vignette, grain and a touch of lens fringing.
 * Render through this instead of renderer.render().
 */
export function createPost({ renderer, scene, camera, bloom = 1.4, grain = true }) {
  const previous = { toneMapping: renderer.toneMapping, autoClear: renderer.autoClear };
  renderer.toneMapping = NoToneMapping; // tone map once, at the end of the chain

  const composer = new EffectComposer(renderer, { frameBufferType: HalfFloatType, multisampling: 4 });
  composer.addPass(new RenderPass(scene, camera));
  const noise = new NoiseEffect({ blendFunction: BlendFunction.OVERLAY });
  noise.blendMode.opacity.value = grain ? 0.18 : 0;
  composer.addPass(new EffectPass(
    camera,
    new BloomEffect({ mipmapBlur: true, intensity: bloom, luminanceThreshold: 0.8, radius: 0.75 }),
    new ToneMappingEffect({ mode: ToneMappingMode.ACES_FILMIC }),
    new VignetteEffect({ darkness: 0.6, offset: 0.25 }),
    noise,
  ));
  // A second pass: convolution effects cannot share one with others that resample.
  composer.addPass(new EffectPass(camera, new ChromaticAberrationEffect({
    offset: new Vector2(0.0012, 0.0006), radialModulation: true, modulationOffset: 0.3,
  })));

  return {
    pass: composer,
    update() {},
    render: (dt) => composer.render(dt),
    /** Call after renderer.setSize(); takes CSS pixels. */
    resize(w, h) { composer.setSize(w, h); },
    dispose() {
      composer.dispose();
      Object.assign(renderer, previous);
    },
  };
}
