import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// remember the real (node) fetch before tests replace it with the session wrapper
const g = globalThis as any
if (!g.__realFetch) g.__realFetch = globalThis.fetch.bind(globalThis)

window.scrollTo = (() => {}) as any
if (!window.matchMedia) {
  window.matchMedia = ((q: string) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false })) as any
}

afterEach(() => {
  cleanup()
  localStorage.clear()
  sessionStorage.clear()
})
