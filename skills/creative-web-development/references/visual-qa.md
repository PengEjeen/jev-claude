# Screenshot analysis loop

## Run
From the project directory (Playwright is resolved from the current directory), with the server up:
```bash
node $SKILL/scripts/screenshot.mjs http://localhost:5173/examples/particles/ --out shots --wait 500
```
Writes `{desktop,phone}-{0,50,100}.png` (scroll positions) and `report.json`. Desktop 1440x900; phone 390x844, touch, DPR 3.

Exit 0: ready and no page errors. Exit 1: page errors or `window.__ready` not set within 15 s. Exit 2: tool or usage error. Console errors, failed requests and overflow do not change the exit code, so read them.

It launches default Chromium, so headless results may be software rendering: judge composition and correctness, not speed. WebGPU may be absent, which means you only saw the fallback.

## Iterate
1. Read every PNG.
2. Check, in order:
   - Renders at all: no black or blank frame, no missing texture.
   - Composition: clear focal point, subject not cropped on phone, breathing room for text.
   - Legibility: text contrast over the brightest part of the scene.
   - Light and colour: not washed out, not crushed; bloom does not erase shape; no banding.
   - Artefacts: aliasing, z-fighting, hard sprite edges, seams, popping.
   - Scroll: the three positions tell a progression.
3. Write one concrete defect per fix, change it, shoot again with the same seed and `--wait`.
4. For each effect, toggle it off once and compare; an effect with no visible difference is broken or unnecessary.
5. Stop when the checklist passes. After about three rounds without progress, report the remaining issue.

## Not covered by the tool
Hover, drag, click, keyboard, reduced motion (use a Playwright context with `reducedMotion: 'reduce'`), orientation change, real GPU and device behaviour. Write a short Playwright script for those you need, or say they were not checked.
