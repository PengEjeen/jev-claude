// Frontend area 2/3: document detail and review actions (5 pts)
import { describe, expect, it } from 'vitest'
import { norm, openAs, optionTexts, pick, screen, seed, seeText, user, waitFor, hasText } from './support'

const P = seed.projects.gamma
const N = seed.names
const url = (key: string) => `/projects/${P}/documents/${seed.docs[key]}`
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms))
const btn = (name: string) => screen.getByRole('button', { name }) as HTMLButtonElement
const status = () => norm(screen.getByTestId('doc-status').textContent)
async function loaded(label: string) {
  await waitFor(() => expect(status()).toBe(label), { timeout: 10000 })
  await sleep(600) // let the current user / reviewer list / history settle before asserting disabled buttons
}

// [user, document, Request review, Approve, Reject, expected status label]
const MATRIX: Array<[string, string, boolean, boolean, boolean, string]> = [
  ['alice', 'draft_b', true, false, false, 'Draft'],
  ['dave', 'draft_b', false, false, false, 'Draft'],
  ['bob', 'draft_b', false, false, false, 'Draft'],
  ['alice', 'inrev_view', false, false, false, 'In review'],
  ['bob', 'inrev_view', false, true, true, 'In review'],
  ['carol', 'inrev_view', false, false, false, 'In review'],
  ['alice', 'rejected_a', true, false, false, 'Rejected'],
  ['bob', 'rejected_a', false, false, false, 'Rejected'],
  ['alice', 'approved', false, false, false, 'Approved'],
  ['bob', 'approved', false, false, false, 'Approved'],
]

describe('document detail', () => {
  it.each(MATRIX)('%s on %s: request=%s approve=%s reject=%s', async (who, key, req, app, rej, label) => {
    await openAs(who, url(key))
    await loaded(label)
    for (const [name, on] of [['Request review', req], ['Approve', app], ['Reject', rej]] as const) {
      if (on) await waitFor(() => expect(btn(name)).toBeEnabled(), { timeout: 10000 })
      else expect(btn(name)).toBeDisabled()
    }
  })

  it('lists only other reviewers of the project in the Reviewer select', async () => {
    await openAs('alice', url('draft_b'))
    await loaded('Draft')
    const o = optionTexts(screen.getByLabelText('Reviewer')).join('|')
    expect(o).toContain(N.bob)
    expect(o).toContain(N.carol)
    expect(o.toLowerCase()).not.toContain('dave')
    expect(o.toLowerCase()).not.toContain('alice')
  })

  it('does not offer the current user as reviewer', async () => {
    await openAs('bob', url('draft_bob_author'))
    await loaded('Draft')
    await waitFor(() => expect(btn('Request review')).toBeEnabled(), { timeout: 10000 })
    const o = optionTexts(screen.getByLabelText('Reviewer')).join('|')
    expect(o).toContain(N.carol)
    expect(o.toLowerCase()).not.toContain('bob')
  })

  it('shows the review history with actor, from/to status and reason', async () => {
    await openAs('alice', url('history'))
    await loaded('In review')
    await waitFor(() => expect(screen.queryAllByTestId('history-item')).toHaveLength(3), { timeout: 10000 })
    const items = screen.getAllByTestId('history-item').map((i) => norm(i.textContent))
    const rejected = items.find((t) => t.includes('Needs more detail'))!
    expect(rejected).toBeTruthy()
    expect(rejected).toContain(N.bob)
    expect(rejected).toContain('In review')
    expect(rejected).toContain('Rejected')
    expect(items.filter((t) => t.includes(N.alice))).toHaveLength(2)
    expect(items.some((t) => t.includes('Draft') && t.includes('In review'))).toBe(true)
  })

  it('author requests a review with a chosen reviewer (real API call), status and history update', async () => {
    const s = await openAs('alice', url('draft_a'))
    await loaded('Draft')
    await pick(screen.getByLabelText('Reviewer'), N.bob)
    await user().click(btn('Request review'))
    await waitFor(() => expect(status()).toBe('In review'), { timeout: 10000 })
    await waitFor(() => expect(screen.queryAllByTestId('history-item')).toHaveLength(1), { timeout: 10000 })
    const call = s.calls('POST', /request-review$/)
    expect(call).toHaveLength(1)
    expect(call[0].body.reviewer_id).toBe(seed.users.bob)
    expect(call[0].path).toContain(`/documents/${seed.docs.draft_a}/`)
    const item = norm(screen.getByTestId('history-item').textContent)
    expect(item).toContain(N.alice)
    expect(item).toContain('Draft')
    expect(item).toContain('In review')
    await waitFor(() => expect(btn('Request review')).toBeDisabled())
    // the backend really changed
    const doc = await s.api('GET', `/api/projects/${P}/documents/${seed.docs.draft_a}`)
    expect(doc.json.status).toBe('in_review')
    expect(doc.json.reviewer.id).toBe(seed.users.bob)
  })

  it('Reject with an empty reason shows "Reason is required" and sends no request', async () => {
    const s = await openAs('bob', url('inrev_reject_empty'))
    await loaded('In review')
    await waitFor(() => expect(btn('Reject')).toBeEnabled(), { timeout: 10000 })
    const before = s.log.length
    await user().click(btn('Reject'))
    await seeText('Reason is required')
    await sleep(500)
    expect(s.log.slice(before).filter((l) => l.method !== 'GET')).toHaveLength(0)
    expect(status()).toBe('In review')
  })

  it('reviewer rejects with a reason: status and history are refreshed', async () => {
    const s = await openAs('bob', url('inrev_reject'))
    await loaded('In review')
    await user().type(screen.getByLabelText('Reason'), 'Section 2 is missing')
    await user().click(btn('Reject'))
    await waitFor(() => expect(status()).toBe('Rejected'), { timeout: 10000 })
    await waitFor(() => expect(screen.queryAllByTestId('history-item')).toHaveLength(1), { timeout: 10000 })
    const item = norm(screen.getByTestId('history-item').textContent)
    expect(item).toContain('Section 2 is missing')
    expect(item).toContain(N.bob)
    expect(item).toContain('Rejected')
    expect(s.calls('POST', /\/reject$/)[0].body.reason).toBe('Section 2 is missing')
    await waitFor(() => expect(btn('Reject')).toBeDisabled())
    expect(btn('Approve')).toBeDisabled()
  })

  it('reviewer approves with an optional comment', async () => {
    const s = await openAs('bob', url('inrev_approve'))
    await loaded('In review')
    await user().type(screen.getByLabelText('Reason'), 'LGTM')
    await user().click(btn('Approve'))
    await waitFor(() => expect(status()).toBe('Approved'), { timeout: 10000 })
    await waitFor(() => expect(screen.queryAllByTestId('history-item')).toHaveLength(1), { timeout: 10000 })
    expect(norm(screen.getByTestId('history-item').textContent)).toContain('LGTM')
    expect(s.calls('POST', /\/approve$/)).toHaveLength(1)
    await waitFor(() => expect(btn('Approve')).toBeDisabled())
    expect(btn('Reject')).toBeDisabled()
  })

  it('shows the server error message in an alert when the backend answers 409', async () => {
    const s = await openAs('bob', url('inrev_conflict'))
    await loaded('In review')
    await waitFor(() => expect(btn('Approve')).toBeEnabled(), { timeout: 10000 })
    // somebody else (same reviewer, other browser) decides first, so the open page is stale
    const other = new (s.constructor as any)()
    await other.login('bob')
    const first = await other.api('POST', `/api/projects/${P}/documents/${seed.docs.inrev_conflict}/approve`, {})
    expect(first.status).toBe(200)
    await user().click(btn('Approve'))
    const alert = await screen.findByRole('alert', {}, { timeout: 10000 })
    expect(norm(alert.textContent).length).toBeGreaterThan(0)
    const again = await other.api('POST', `/api/projects/${P}/documents/${seed.docs.inrev_conflict}/approve`, {})
    expect(again.status).toBe(409)
    expect(norm(alert.textContent)).toContain(again.json.detail)
    expect(hasText('Reason is required')).toBe(false)
  })
})
