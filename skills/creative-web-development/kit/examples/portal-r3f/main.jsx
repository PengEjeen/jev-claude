import { Component, useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import { Canvas, useFrame, useThree } from '@react-three/fiber';
import { MeshPortalMaterial } from '@react-three/drei';
import { Shape } from 'three';
import { createPortalTransition } from '../../src/modules/portal-transition.js';
import { createProcedural } from '../../src/modules/procedural.js';
import { pixelRatio, ready, reducedMotion } from '../../src/modules/ready.js';

function archShape(width, height) {
  const r = width / 2;
  const shape = new Shape();
  shape.moveTo(-r, -height / 2);
  shape.lineTo(r, -height / 2);
  shape.lineTo(r, height / 2 - r);
  shape.absarc(0, height / 2 - r, r, 0, Math.PI, false);
  shape.lineTo(-r, -height / 2);
  return shape;
}
const door = archShape(2, 3.2);
const frame = archShape(2.12, 3.32);

function Garden() {
  const sculpture = useMemo(() => createProcedural({ seed: 11, detail: 96, shards: 110 }), []);
  useEffect(() => () => sculpture.dispose(), [sculpture]);
  useFrame(({ clock }) => sculpture.update(0, reducedMotion() ? 0 : clock.elapsedTime));
  return (
    <>
      <color attach="background" args={['#2a1638']} />
      <hemisphereLight args={['#ffc7a1', '#1c0f30', 1.2]} />
      <directionalLight position={[3, 4, 4]} intensity={2.2} color="#ffe0c0" />
      <directionalLight position={[-4, 0, -2]} intensity={3} color="#4f7dff" />
      <primitive object={sculpture.object} position={[0, 0, -3.2]} scale={0.75} />
    </>
  );
}

function Scene({ open, onOpen }) {
  const camera = useThree((s) => s.camera);
  const aspect = useThree((s) => s.size.width / s.size.height);
  const material = useRef();
  const frames = useRef(0);
  // One transition for the camera's lifetime; a resize only moves the poses, so it never replays.
  const poses = useMemo(() => ({
    outside: { position: [0, 0, 6.5], target: [0, 0, 0] },
    inside: { position: [0, 0, 1.2], target: [0, 0, -3.2] },
  }), []);
  const fit = 1 / Math.min(aspect, 1) ** 0.8;
  poses.outside.position[2] = 6.5 * Math.max(fit * 0.85, 1);
  poses.inside.position[2] = 1.2 * fit * fit;
  const transition = useMemo(
    () => createPortalTransition({ camera, ...poses, instant: reducedMotion() }),
    [camera, poses],
  );
  useEffect(() => transition.open(open), [transition, open]);

  useFrame(({ gl }, dt) => {
    transition.update(Math.min(dt, 1 / 20));
    material.current.blend = transition.blend;
    if (++frames.current === 10) ready({ renderer: gl });
  });

  return (
    <>
      <color attach="background" args={['#07070d']} />
      <mesh position={[0, 0, -0.02]}>
        <shapeGeometry args={[frame, 48]} />
        <meshBasicMaterial color="#e9b98f" />
      </mesh>
      <mesh onClick={() => onOpen(true)}>
        <shapeGeometry args={[door, 48]} />
        <MeshPortalMaterial ref={material}>
          <Garden />
        </MeshPortalMaterial>
      </mesh>
    </>
  );
}

function App() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const onKey = (event) => event.key === 'Escape' && setOpen(false);
    addEventListener('keydown', onKey);
    return () => removeEventListener('keydown', onKey);
  }, []);
  return (
    <>
      <div style={{ position: 'fixed', inset: 0 }}>
        {/* flat: tone mapping would make the background jump when the crossfade ends */}
        <Canvas flat dpr={pixelRatio()} camera={{ fov: 45, position: [0, 0, 6.5] }}>
          <Scene open={open} onOpen={setOpen} />
        </Canvas>
      </div>
      <div className="hud">
        <h1>Doorway</h1>
        <p>{open ? 'Inside the portal. Press Escape to leave.' : 'Another world behind one surface.'}</p>
        <button type="button" onClick={() => setOpen(!open)}>{open ? 'Step back out' : 'Step through'}</button>
      </div>
    </>
  );
}

class Fallback extends Component {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <p className="hud" role="alert">This demo needs WebGL2, which is not available in this browser.</p>
      : this.props.children;
  }
}

createRoot(document.querySelector('#root')).render(<Fallback><App /></Fallback>);
