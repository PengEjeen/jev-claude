// Standalone vitest config for the hidden frontend tests. score.py copies this folder to frontend/__hidden_fe__/.
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'

const here = path.dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  root: path.resolve(here, '..'),
  esbuild: { jsx: 'automatic' },
  test: {
    environment: 'jsdom',
    include: ['__hidden_fe__/*.test.tsx'],
    globalSetup: [path.join(here, 'globalSetup.ts')],
    setupFiles: [path.join(here, 'setup.ts')],
    testTimeout: 30000,
    hookTimeout: 90000,
    css: false,
  },
})
