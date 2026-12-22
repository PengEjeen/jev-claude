// Starts the REAL Django backend (fresh SQLite, seeded) for the hidden frontend tests and kills it afterwards.
import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import fs from 'node:fs'
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url)) // <workspace>/frontend/__hidden_fe__
const ws = path.resolve(here, '..', '..')
const backend = path.join(ws, 'backend')
const support = process.env.PMIS_HIDDEN_DIR ? path.join(process.env.PMIS_HIDDEN_DIR, 'backend_support') : path.join(ws, 'backend_support')

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer()
    srv.listen(0, '127.0.0.1', () => {
      const port = (srv.address() as net.AddressInfo).port
      srv.close(() => resolve(port))
    })
    srv.on('error', reject)
  })
}

function run(env: NodeJS.ProcessEnv, args: string[], what: string) {
  const r = spawnSync('python3', args, { cwd: backend, env, encoding: 'utf8', timeout: 120000 })
  if (r.status !== 0) throw new Error(`${what} failed (${r.status}): ${r.stdout}\n${r.stderr}`)
}

export default async function setup() {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'pmis-fe-'))
  const seedFile = path.join(tmp, 'seed.json')
  const media = path.join(tmp, 'media')
  fs.mkdirSync(media)
  const env: NodeJS.ProcessEnv = {
    ...process.env,
    PYTHONPATH: `${support}:${backend}`,
    DJANGO_SETTINGS_MODULE: 'hidden_settings',
    HIDDEN_DB_PATH: path.join(tmp, 'db.sqlite3'),
    HIDDEN_MEDIA_ROOT: media,
    EDMS_MEDIA_ROOT: media,
    PYTHONUNBUFFERED: '1',
  }
  run(env, ['manage.py', 'migrate', '--noinput', '-v0'], 'migrate')
  run(env, ['manage.py', 'seed_pmis'], 'seed_pmis')
  run(env, [path.join(support, 'seed_facts.py'), seedFile], 'seed_facts')

  const port = await freePort()
  const child: ChildProcess = spawn('python3', ['manage.py', 'runserver', `127.0.0.1:${port}`, '--noreload'], {
    cwd: backend,
    env,
    stdio: ['ignore', 'pipe', 'pipe'],
    detached: true, // own process group: kill the whole group, not just a launcher
  })
  let tail = ''
  const keep = (b: Buffer) => { tail = (tail + b.toString()).slice(-4000) }
  child.stdout?.on('data', keep)
  child.stderr?.on('data', keep)
  let exited = false
  child.on('exit', () => { exited = true })

  const base = `http://127.0.0.1:${port}`
  const deadline = Date.now() + 60000
  for (;;) {
    if (exited) throw new Error('backend exited early:\n' + tail)
    try {
      await fetch(base + '/api/auth/me')
      break
    } catch {
      if (Date.now() > deadline) { try { process.kill(-(child.pid as number), 'SIGKILL') } catch { /* gone */ } throw new Error('backend did not start:\n' + tail) }
      await new Promise((r) => setTimeout(r, 250))
    }
  }
  process.env.HIDDEN_BASE_URL = base
  process.env.HIDDEN_SEED_FILE = seedFile

  return async () => {
    const killGroup = (sig: NodeJS.Signals) => { try { process.kill(-(child.pid as number), sig) } catch { /* already gone */ } }
    if (!exited) {
      killGroup('SIGTERM')
      await new Promise((r) => { child.once('exit', r); setTimeout(() => { killGroup('SIGKILL'); r(null) }, 5000) })
    }
    fs.rmSync(tmp, { recursive: true, force: true })
  }
}
