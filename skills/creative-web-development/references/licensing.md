# Licences for assets and open source

Check each item before using it; record assets in `ASSETS.json`.

## Rules
- A public repository without a licence file is all rights reserved. Read it for ideas; copy no code or assets. A README saying "MIT" with no licence file is not enough to rely on.
- A `package.json` `license` field is not a licence file either. For a fork, the upstream repository is the source: cite it and keep its notice.
- A code licence does not cover models, textures, HDRIs, fonts or splat captures inside or beside the repository.
- Sites you were shown as references are not licensed to you.
- Keep notices for MIT and Zlib code.

## Dependencies (checked 2026-12-17)
| Package | Licence |
|---|---|
| three, @react-three/fiber, @react-three/drei, react, @sparkjsdev/spark, vite | MIT |
| lenis (not installed by the kit) | MIT |
| postprocessing | Zlib |
| gsap (not installed by the kit) | GreenSock "standard no-charge" licence, not OSI open source: https://gsap.com/standard-license |

## Sources
| Source | Terms |
|---|---|
| Poly Haven | assets CC0 (site content is not; live API use has its own terms) https://polyhaven.com/license |
| ambientCG | CC0 https://docs.ambientcg.com/license/ |
| Kenney | CC0 https://kenney.nl/support |
| Codrops | demos MIT unless stated otherwise; articles not to be republished whole; freebies not redistributable https://tympanus.net/codrops/licensing/ |
| DGFX repos and forks | differs per repo, several have no licence file (ideas only): see the tables in `prior-art.md` |

Terms change; recheck at the source. For Gaussian splat captures no established CC0 library was found: require a per-file record.
