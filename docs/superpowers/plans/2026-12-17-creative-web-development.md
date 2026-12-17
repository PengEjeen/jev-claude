# creative-web-development Skill Implementation Plan

**Goal:** an installable, runnable skill for immersive 3D websites (original work, not a portfolio clone).
**Execution:** jev-sonnet workers with disjoint files. No commits (user has not asked).
**Spec:** the user's request of 2026-12-17; research notes in the session scratchpad.

## Global Constraints
- three 0.187.0 (postprocessing needs <0.188). WebGL2 is the baseline; WebGPU/TSL is opt-in with fallback; never mix the two stacks in one renderer.
- No code copied from unlicensed repos (DGFX codrops-*). No external runtime assets or CDN decoders in examples; generate textures/splats procedurally.
- Module contract: `createX(options) -> { object? | pass? | material?, update(dt, elapsed), resize?(w, h), dispose() }`.
- Example contract: `kit/examples/<name>/{index.html,main.js|main.jsx}`; calls `ready({renderer})` from `src/modules/ready.js` after rendering; honours `prefers-reduced-motion`; DPR capped (1.5 mobile, 2 desktop).
- Browser launches use Playwright defaults only (no GPU override flags). Report the renderer string; say so when it is software.
- SKILL.md frontmatter `name` + `description` (<=500 chars, with Korean trigger words) so jev-harness-router discovers it.

## Review Focus
1. No WebGPU: examples still render or show a clear message.
2. Phone viewport / touch: no overflow, scroll works, capped DPR.
3. Unmount/remount: dispose frees GPU resources.
4. Re-running install.sh over a user-modified installed skill: preserved, not overwritten.
5. Screenshot tool on a page that throws or never calls ready(): non-zero exit.

## Tasks (files)
1. WebGL modules + examples: kit/src/modules/{noise,particles,camera-rig,scroll,transition,distortion,depth-relight,post}.js; examples {particles,distortion,relight,scroll-camera,transition,postfx}; kit/test/*.test.js
2. WebGPU/R3F/splat/procedural: modules {tsl-particles,splats,procedural}.js; examples {webgpu-tsl,portal-r3f,splats,procedural}
3. Tools: scripts/{new-project.mjs,screenshot.mjs,check-assets.mjs,blender/make_asset.py}; scripts/test/*.test.mjs
4. Installer: install.sh, jev-harness-router/test/install-skill.test.ts, jev-harness-router/README.md
5. Docs: SKILL.md, references/*.md (after 1-3)
Verify: `npm test && npm run build` in kit; `node scripts/screenshot.mjs` on each example; `npm run typecheck && npm test` in jev-harness-router. Then jev-reviewer, then Codex verify.
