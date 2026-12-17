# React Three Fiber and drei

Pinned: React 19.3.1, fiber 9.8.2, drei 10.7.9 (`kit/package.json`). Vite handles JSX through `kit/vite.config.js`, no React plugin.

## Runnable example
`kit/examples/portal-r3f/main.jsx`: `Canvas`, `useFrame`, wrapping plain modules in `useMemo` + `useEffect` disposal, `<primitive>`, a WebGL error boundary.

```jsx
const sculpture = useMemo(() => createProcedural({ seed: 11 }), []);
useEffect(() => () => sculpture.dispose(), [sculpture]);
useFrame(({ clock }) => sculpture.update(0, clock.elapsedTime));
return <primitive object={sculpture.object} />;
```

## Rules
- Mutate refs in `useFrame`; never set React state every frame.
- R3F disposes declared elements on unmount. Objects you create imperatively or pass through `<primitive>` are yours to dispose.
- `dispose={null}` for cached or shared glTF subtrees.
- R3F 9.8.2 logs a `THREE.Clock` deprecation warning with this three version.

## drei notes (read from source, only MeshPortalMaterial is run in this kit)
| Helper | Watch out |
|---|---|
| `MeshPortalMaterial` | see `portals-transitions.md` |
| `ScrollControls` | creates its own scroll container; the page does not scroll. Do not combine with document-scroll libraries. |
| `CameraControls` | wraps `camera-controls`; `setLookAt(..., true)` for animated moves |
| `useGLTF` | Draco decoder from a Google CDN by default; `useGLTF.setDecoderPath('/draco/')` with files you host |
| `useKTX2` | transcoder from jsDelivr by default; pass a local path |
| `useEnvironment` presets | HDRIs from raw.githack; ship your own file and check its licence |
| `PerformanceMonitor` | set `flipflops` so `onFallback` can settle on a low tier |

Sources: `drei:src/core/MeshPortalMaterial.tsx`, `drei:src/web/ScrollControls.tsx`, `drei:src/core/Gltf.tsx`, `drei:src/core/Ktx2.tsx`, `drei:src/core/useEnvironment.tsx`, `drei:src/core/PerformanceMonitor.tsx`.
