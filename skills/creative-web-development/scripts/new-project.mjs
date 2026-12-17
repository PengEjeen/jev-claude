#!/usr/bin/env node
// Copy the Vite kit into a new or empty directory.
import { cpSync, existsSync, readdirSync, statSync } from 'node:fs';
import { basename, join, resolve } from 'node:path';

const fail = (message) => {
  console.error(message);
  process.exit(1);
};

const target = process.argv[2];
if (!target) fail('usage: new-project.mjs <dir>');
const dest = resolve(target);
if (existsSync(dest) && (!statSync(dest).isDirectory() || readdirSync(dest).length)) {
  fail(`${dest} exists and is not empty; choose a new or empty directory`);
}

const skip = new Set(['node_modules', 'dist', 'shots']);
const kit = join(import.meta.dirname, '..', 'kit');
cpSync(kit, dest, { recursive: true, filter: (src) => src === kit || !skip.has(basename(src)) });
console.log(`Created ${dest}\nNext: cd ${target} && npm install && npm run dev`);
