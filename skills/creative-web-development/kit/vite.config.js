import { existsSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { defineConfig } from 'vite';

const root = import.meta.dirname;
const input = Object.fromEntries(
  readdirSync(resolve(root, 'examples'))
    .map((name) => [name, resolve(root, 'examples', name, 'index.html')])
    .filter(([, html]) => existsSync(html)),
);

export default defineConfig({
  // JSX without a React plugin: the automatic runtime is all the examples need.
  oxc: { jsx: { runtime: 'automatic' } },
  build: { rollupOptions: { input } },
});
