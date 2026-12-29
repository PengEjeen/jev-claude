import { expect } from 'vitest'
import fs from 'node:fs'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../src/App'

export const seed = JSON.parse(fs.readFileSync(process.env.HIDDEN_SEED_FILE as string, 'utf8')) as {
  users: Record<string, number>
  projects: Record<string, number>
  names: Record<string, string>
  docs: Record<string, number>
  errors: string[]
}
seed.names = {}
seed.docs = {}
seed.errors = []

/** seed facts of seed_pmis */
export const baseData = {
  password: 'pass1234',
  users: ['alice', 'bob', 'carol', 'dave', 'erin'],
  projects: {
    Apollo: { id: 1, manager: 'alice', members: ['bob', 'carol', 'dave'] },
    Borealis: { id: 2, manager: 'erin', members: ['carol', 'dave'] },
  },
}
export const BASE = process.env.HIDDEN_BASE_URL as string
const realFetch: typeof fetch = (globalThis as any).__realFetch
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))

function readBuf(b: Blob): Promise<Uint8Array> {
  return new Promise((res, rej) => {
    const r = new FileReader()
    r.onload = () => res(new Uint8Array(r.result as ArrayBuffer))
    r.onerror = () => rej(r.error)
    r.readAsArrayBuffer(b)
  })
}

/** jsdom FormData -> multipart bytes (undici cannot read jsdom's FormData/File) */
async function multipart(fd: FormData) {
  const boundary = '----pmishidden' + Math.random().toString(16).slice(2)
  const enc = new TextEncoder()
  const parts: Uint8Array[] = []
  const logged: Record<string, any> = {}
  for (const [k, v] of Array.from((fd as any).entries()) as [string, any][]) {
    const isFile = typeof v !== 'string'
    const fname = isFile ? ((v as File).name || 'blob').replace(/"/g, '') : ''
    parts.push(enc.encode(`--${boundary}\r\nContent-Disposition: form-data; name="${k.replace(/"/g, '')}"` + (isFile ? `; filename="${fname}"\r\nContent-Type: ${(v as File).type || 'application/octet-stream'}` : '') + '\r\n\r\n'))
    parts.push(isFile ? await readBuf(v as Blob) : enc.encode(v))
    parts.push(enc.encode('\r\n'))
    logged[k] = isFile ? { file: fname } : v
  }
  parts.push(enc.encode(`--${boundary}--\r\n`))
  const body = new Uint8Array(parts.reduce((n, p) => n + p.length, 0))
  let o = 0
  for (const p of parts) { body.set(p, o); o += p.length }
  return { body, type: 'multipart/form-data; boundary=' + boundary, logged }
}

export type Logged = { method: string; path: string; body: any }

/** One logged-in browser: own cookie jar, request log, and fault injection. */
export class Session {
  jar = new Map<string, string>()
  log: Logged[] = []
  failIf: RegExp | null = null // network error for matching paths
  delayMs = 0 // delay for non-login requests
  pending = 0 // requests in flight

  fetch = async (input: any, init: any = {}): Promise<Response> => {
    this.pending++
    try { return await this.send(input, init) } finally { this.pending-- }
  }

  private send = async (input: any, init: any): Promise<Response> => {
    let url: string = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
    let method: string = (init.method || (typeof input === 'object' && input.method) || 'GET').toUpperCase()
    let bodyText: any = init.body
    if (bodyText === undefined && typeof input === 'object' && input.clone) {
      try { bodyText = await input.clone().text() } catch { /* no body */ }
    }
    const u = new URL(url, 'http://localhost')
    const p = u.pathname + u.search
    let parsed: any = undefined
    let formType: string | null = null
    if (typeof FormData !== 'undefined' && bodyText instanceof FormData) {
      const m = await multipart(bodyText)
      bodyText = m.body
      formType = m.type
      parsed = m.logged
    } else {
      try { parsed = bodyText ? JSON.parse(bodyText) : undefined } catch { parsed = bodyText }
    }
    this.log.push({ method, path: p, body: parsed })
    if (this.failIf && this.failIf.test(p)) throw new TypeError('Failed to fetch')
    if (this.delayMs && !p.includes('/auth/login')) await sleep(this.delayMs)

    const headers = new Headers(init.headers || (typeof input === 'object' ? input.headers : undefined))
    if (formType) headers.set('Content-Type', formType)
    if (this.jar.size) headers.set('Cookie', [...this.jar].map(([k, v]) => `${k}=${v}`).join('; '))
    const { signal, credentials: _c, ...rest } = init
    const call = realFetch(BASE + p, { ...rest, method, headers, body: bodyText }).then((res) => {
      for (const sc of (res.headers as any).getSetCookie?.() ?? []) {
        const [pair, ...attrs] = sc.split(';')
        const i = pair.indexOf('=')
        const name = pair.slice(0, i).trim()
        const value = pair.slice(i + 1).trim()
        if (!value || attrs.some((a: string) => /max-age=0/i.test(a))) this.jar.delete(name)
        else this.jar.set(name, value)
      }
      return res
    })
    if (!signal) return call
    return new Promise<Response>((resolve, reject) => {
      const abort = () => reject(new DOMException('Aborted', 'AbortError'))
      if (signal.aborted) return abort()
      signal.addEventListener('abort', abort)
      call.then(resolve, reject)
    })
  }

  async login(username: string) {
    const r = await this.fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username, password: 'pass1234' }),
    })
    if (r.status !== 200) throw new Error('login failed for ' + username)
    return r.json()
  }

  /** direct API call as this user (not through the UI); body may be a plain object (JSON) or FormData */
  async api(method: string, path: string, body?: any) {
    const isForm = typeof FormData !== 'undefined' && body instanceof FormData
    const r = await this.fetch(path, {
      method,
      headers: isForm ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : isForm ? body : JSON.stringify(body),
    })
    const bytes = new Uint8Array(await r.arrayBuffer())
    const text = new TextDecoder().decode(bytes)
    let json: any = null
    try { json = JSON.parse(text) } catch { /* empty or not JSON */ }
    return { status: r.status, headers: r.headers, json, text, bytes }
  }

  calls(method: string, re: RegExp) {
    return this.log.filter((l) => l.method === method && re.test(l.path))
  }
}

/** Log in as `username`, make the app use that session for fetch, open `path` and render <App />. */
export async function openAs(username: string, path: string, tweak?: (s: Session) => void) {
  const s = new Session()
  await s.login(username)
  tweak?.(s)
  s.log.length = 0
  ;(globalThis as any).fetch = s.fetch
  window.history.pushState({}, '', path)
  render(<App />)
  return s
}

/** API client logged in as `username` (cookie jar, no UI). Methods: get/post/patch/put/delete(path, body | FormData). */
export async function apiAs(username: string) {
  const s = new Session()
  await s.login(username)
  return {
    session: s,
    get: (p: string) => s.api('GET', p),
    post: (p: string, b?: any) => s.api('POST', p, b),
    patch: (p: string, b?: any) => s.api('PATCH', p, b),
    put: (p: string, b?: any) => s.api('PUT', p, b),
    delete: (p: string, b?: any) => s.api('DELETE', p, b),
  }
}

/** Resolves once no request is in flight and none has started for `quiet` ms, so controls that change late (e.g. after
 * the current user loads, or on a short timer) have changed. Use before asserting that something stays disabled or absent. */
export async function settle(s: Session, quiet = 500) {
  let seen = -1
  let since = 0
  await waitFor(() => {
    if (s.pending || s.log.length !== seen) { seen = s.log.length; since = Date.now() }
    expect(Date.now() - since).toBeGreaterThanOrEqual(quiet)
  }, { timeout: 10000, interval: 50 })
}

export const user = () => userEvent.setup()
export const norm = (t: string | null | undefined) => (t ?? '').replace(/\s+/g, ' ').trim()
const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** true when some element's text contains `text` as a whole word sequence ("5 documents" does not match "25 documents").
 * Checked per element, because textContent of a container glues sibling elements together without spaces. */
export function hasText(text: string) {
  const re = new RegExp('(^|[^\\w])' + esc(text) + '($|[^\\w])')
  return Array.from(document.body.querySelectorAll('*')).some((el) => re.test(norm(el.textContent)))
}
export async function seeText(text: string, timeout = 10000) {
  await waitFor(() => expect(hasText(text), 'expected page to show: ' + text).toBe(true), { timeout })
}
export async function waitRows(n: number, timeout = 10000) {
  await waitFor(() => expect(screen.queryAllByTestId('document-row')).toHaveLength(n), { timeout })
}
export const rows = () => screen.queryAllByTestId('document-row')

export async function pick(select: HTMLElement, optionText: string) {
  const opt = within(select).getAllByRole('option').find((o) => norm(o.textContent).includes(optionText))
  if (!opt) throw new Error('no option ' + optionText)
  await user().selectOptions(select, opt)
}
export const optionTexts = (select: HTMLElement) => within(select).getAllByRole('option').map((o) => norm(o.textContent))
export const optionValues = (select: HTMLElement) => within(select).getAllByRole('option').map((o) => (o as HTMLOptionElement).value)
export { cleanup, screen, waitFor, within }
