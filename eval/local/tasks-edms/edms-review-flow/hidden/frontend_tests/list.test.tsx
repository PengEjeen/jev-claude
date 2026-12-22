// Frontend area 1/3: document list (5 pts)
import { describe, expect, it } from 'vitest'
import { hasText, norm, openAs, optionValues, pick, rows, screen, seed, seeText, user, waitRows, waitFor, within } from './support'

const P = seed.projects.alpha
const LIST = `/projects/${P}`
const N = seed.names

describe('document list', () => {
  it('shows the columns and one row per document with number, linked title, status, author, reviewer', async () => {
    await openAs('alice', LIST)
    await waitRows(10)
    const heads = screen.getAllByRole('columnheader').map((h) => norm(h.textContent))
    for (const h of ['Number', 'Title', 'Status', 'Author', 'Reviewer']) expect(heads).toContain(h)
    await seeText('25 documents')
    const first = rows()[0]
    const text = norm(first.textContent)
    expect(text).toContain('DOC-0025')
    expect(text).toContain('Spec 25')
    expect(text).toContain('Approved')
    expect(text).toContain(N.alice)
    expect(text).toContain(N.bob)
    const link = within(first).getByRole('link', { name: 'Spec 25' })
    expect(link.getAttribute('href')).toMatch(new RegExp(`/projects/${P}/documents/${seed.docs.alpha_25}$`))
    // newest first; a draft row (Spec 21) has no reviewer and shows the dash
    const draft = rows().find((r) => norm(r.textContent).includes('DOC-0021'))!
    expect(norm(draft.textContent)).toContain('Draft')
    expect(norm(draft.textContent)).toContain('—')
    expect(norm(draft.textContent)).not.toContain(N.bob)
    expect(screen.getByRole('link', { name: 'Dashboard' }).getAttribute('href')).toMatch(new RegExp(`/projects/${P}/dashboard$`))
  })

  it('requests page_size=10 and paginates with Previous / Next', async () => {
    const s = await openAs('alice', LIST)
    await waitRows(10)
    await seeText('Page 1 of 3')
    expect(s.log.some((l) => l.method === 'GET' && /documents\?/.test(l.path) && /page_size=10(&|$)/.test(l.path))).toBe(true)
    const prev = screen.getByRole('button', { name: 'Previous' })
    const next = screen.getByRole('button', { name: 'Next' })
    expect(prev).toBeDisabled()
    expect(next).toBeEnabled()
    await user().click(next)
    await seeText('Page 2 of 3')
    await waitFor(() => expect(norm(rows()[0].textContent)).toContain('DOC-0015'))
    expect(rows()).toHaveLength(10)
    await user().click(screen.getByRole('button', { name: 'Next' }))
    await seeText('Page 3 of 3')
    await waitRows(5)
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeEnabled()
    await seeText('25 documents')
    await user().click(screen.getByRole('button', { name: 'Previous' }))
    await seeText('Page 2 of 3')
    await waitRows(10)
  })

  it('searches by title and clears the search again', async () => {
    const s = await openAs('alice', LIST)
    await waitRows(10)
    const box = screen.getByLabelText('Search')
    await user().type(box, 'budget')
    await seeText('2 documents')
    await waitRows(2)
    const t = rows().map((r) => norm(r.textContent).toLowerCase())
    expect(t.every((x) => x.includes('budget'))).toBe(true)
    expect(s.log.some((l) => /documents\?/.test(l.path) && /q=budget/.test(l.path))).toBe(true)
    await user().clear(box)
    await seeText('25 documents')
    await waitRows(10)
  })

  it('has a Status select (All + four statuses) that filters the list', async () => {
    await openAs('alice', LIST)
    await waitRows(10)
    const select = screen.getByLabelText('Status') as HTMLSelectElement
    expect(optionValues(select)).toEqual(['', 'draft', 'in_review', 'approved', 'rejected'])
    expect(norm(select.options[0].textContent)).toBe('All')
    await user().selectOptions(select, 'in_review')
    await seeText('10 documents')
    await waitRows(10)
    expect(rows().every((r) => norm(r.textContent).includes('In review'))).toBe(true)
    await user().selectOptions(select, 'rejected')
    await seeText('5 documents')
    await waitRows(5)
    expect(rows().every((r) => norm(r.textContent).includes('Rejected'))).toBe(true)
  })

  it('has a Reviewer select (All + reviewers) that filters the list', async () => {
    await openAs('alice', LIST)
    await waitRows(10)
    const select = screen.getByLabelText('Reviewer') as HTMLSelectElement
    expect(norm(select.options[0].textContent)).toBe('All')
    // the reviewer list may arrive after the first document page
    await waitFor(() => expect(Array.from(select.options).map((o) => norm(o.textContent)).join('|')).toContain(N.bob))
    const labels = Array.from(select.options).map((o) => norm(o.textContent)).join('|')
    expect(labels).toContain(N.bob)
    expect(labels).toContain(N.carol)
    expect(labels).not.toContain(N.dave)
    await pick(select, N.carol)
    await seeText('10 documents') // carol: 5 in review (i%5==3) + 5 rejected (i%5==4)
    await waitRows(10)
    expect(rows().every((r) => norm(r.textContent).includes(N.carol))).toBe(true)
  })

  it('"Assigned to me" shows only in-review documents of the current reviewer', async () => {
    await openAs('bob', LIST)
    await waitRows(10)
    await user().click(screen.getByLabelText('Assigned to me'))
    await seeText('5 documents')
    await waitRows(5)
    for (const r of rows()) {
      expect(norm(r.textContent)).toContain('In review')
      expect(norm(r.textContent)).toContain(N.bob)
    }
  })

  it('combines search and status filters', async () => {
    await openAs('alice', LIST)
    await waitRows(10)
    await user().selectOptions(screen.getByLabelText('Status'), 'approved')
    await seeText('5 documents')
    await user().type(screen.getByLabelText('Search'), 'spec 2')
    await seeText('2 documents')
    await waitRows(2)
    const t = rows().map((r) => norm(r.textContent))
    expect(t.some((x) => x.includes('DOC-0020'))).toBe(true)
    expect(t.some((x) => x.includes('DOC-0025'))).toBe(true)
  })

  it('shows "No documents found" for an empty result', async () => {
    await openAs('alice', LIST)
    await waitRows(10)
    await user().type(screen.getByLabelText('Search'), 'zzzqqq-nothing')
    await seeText('No documents found')
    expect(rows()).toHaveLength(0)
    await user().click(screen.getByLabelText('Assigned to me')) // still empty, still no crash
    await seeText('No documents found')
  })

  it('shows Loading… while loading, then an error with Retry that recovers', async () => {
    const s = await openAs('alice', LIST, (x) => { x.delayMs = 500 })
    await screen.findByText('Loading…')
    await waitRows(10)
    s.delayMs = 0
    // now break the documents endpoint and reload through a filter change
    s.failIf = /\/documents\?/
    await user().selectOptions(screen.getByLabelText('Status'), 'draft')
    await seeText('Failed to load documents')
    const retry = screen.getByRole('button', { name: 'Retry' })
    s.failIf = null
    await user().click(retry)
    await seeText('5 documents')
    await waitRows(5)
    expect(hasText('Failed to load documents')).toBe(false)
  })
})
