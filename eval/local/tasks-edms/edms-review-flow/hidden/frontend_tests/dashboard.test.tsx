// Frontend area 3/3: project dashboard (5 pts)
import { describe, expect, it } from 'vitest'
import { cleanup, norm, openAs, screen, seed, seeText, waitFor } from './support'

const BETA = seed.projects.beta
const ALPHA = seed.projects.alpha
const KEYS = ['total', 'draft', 'in_review', 'approved', 'rejected', 'awaiting_my_review'] as const

async function counts() {
  await screen.findByTestId('count-total', {}, { timeout: 10000 })
  return Object.fromEntries(KEYS.map((k) => [k, norm(screen.getByTestId('count-' + k).textContent)]))
}

describe('project dashboard', () => {
  it('shows the heading and the status counts of that project only', async () => {
    await openAs('alice', `/projects/${BETA}/dashboard`)
    await screen.findByRole('heading', { name: 'Dashboard' }, { timeout: 10000 })
    expect(await counts()).toEqual({ total: '7', draft: '2', in_review: '3', approved: '1', rejected: '1', awaiting_my_review: '0' })
  })

  it('shows how many documents wait for the current reviewer', async () => {
    await openAs('bob', `/projects/${BETA}/dashboard`)
    expect((await counts()).awaiting_my_review).toBe('2')
  })

  it('awaiting count is per user', async () => {
    await openAs('carol', `/projects/${BETA}/dashboard`)
    const c = await counts()
    expect(c.awaiting_my_review).toBe('1')
    expect(c.in_review).toBe('3')
  })

  it('other projects have their own numbers', async () => {
    await openAs('bob', `/projects/${ALPHA}/dashboard`)
    expect(await counts()).toEqual({ total: '25', draft: '5', in_review: '10', approved: '5', rejected: '5', awaiting_my_review: '5' })
  })

  it('shows Loading… and then the numbers', async () => {
    await openAs('alice', `/projects/${BETA}/dashboard`, (s) => { s.delayMs = 600 })
    await screen.findByText('Loading…')
    expect((await counts()).total).toBe('7')
  })

  it('shows "Failed to load dashboard" when the request fails', async () => {
    await openAs('alice', `/projects/${BETA}/dashboard`, (s) => { s.failIf = /\/dashboard$/ })
    await seeText('Failed to load dashboard')
    expect(screen.queryByTestId('count-total')).toBeNull()
  })

  it('reflects changes made through the API (fresh load after a review decision)', async () => {
    const s = await openAs('bob', `/projects/${BETA}/dashboard`)
    expect((await counts()).in_review).toBe('3')
    const r = await s.api('POST', `/api/projects/${BETA}/documents/${seed.docs.beta_3}/approve`, { comment: 'ok' })
    expect(r.status).toBe(200)
    cleanup()
    await openAs('bob', `/projects/${BETA}/dashboard`)
    await waitFor(async () => {
      const c = await counts()
      expect(c).toMatchObject({ in_review: '2', approved: '2', awaiting_my_review: '1', total: '7' })
    }, { timeout: 10000 })
  })
})
